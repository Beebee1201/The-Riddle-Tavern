"""Experimental secret selection and public-observation opponent modelling.

Only our own secret and public feedback enter this module. Opponent strategy
names, seeds, private answers, commitments and software strings are never input.
"""
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import random
import time

from bcai import (NUMBERS, STRATEGIES, entropy, feedback_code,
                  python_histograms, select_guess)


@lru_cache(maxsize=1)
def secret_profile():
    value=json.loads((Path(__file__).resolve().parent/'ai-data/secret-profile.json').read_text(encoding='utf-8'))
    pool=value['pool']
    assert value['version']==1 and 0<=value['uniform_fraction']<=1
    assert pool and len(set(pool))==len(pool) and all(type(i) is int and 0<=i<5040 for i in pool)
    return value


def select_secret(policy,rng):
    if policy=='random':
        return rng.randrange(5040)
    if policy!='robust':
        raise ValueError('Unknown secret policy')
    profile=secret_profile()
    # robust 混合全部號碼的均勻抽樣與設定檔中的候選池，混合比例由設定檔決定。
    if rng.random()<profile['uniform_fraction']:
        return rng.randrange(5040)
    return rng.choice(profile['pool'])


def python_code(g,s):
    return feedback_code(NUMBERS[g],NUMBERS[s])


class OpponentModel:
    """Soft policy-family weights and bounded late-game rollouts.

    Weights are heuristic scores, NOT calibrated posterior probabilities. Early
    guesses and similar entropy/expected policies are often indistinguishable.
    An unknown/random hypothesis and probability floor avoid false certainty.
    """
    hypotheses=STRATEGIES+('unknown',)

    def __init__(self,me,order,own_secret,rng,*,histograms=python_histograms,
                 code=python_code,learn=True,budget_seconds=1.0):
        self.me=me
        self.order=list(order)
        self.own_secret=own_secret
        self.rng=rng
        model_seed=rng.getrandbits(64)
        # 策略估計和前瞻模擬分開取樣，模擬次數變動時不會推進估計用的亂數序列。
        self.model_rng=random.Random(model_seed)
        self.rollout_rng=random.Random(model_seed ^ 0xABDCA501)
        self.histograms=histograms
        self.code=code
        self.learn=learn
        self.budget_seconds=budget_seconds
        # 模型也替自己的座位保留公開候選，才能估計其他玩家當時怎麼看這一桌。
        self.public={p:list(range(5040)) for p in order}
        self.alive=list(order)
        self.weights={p:[1/len(self.hypotheses)]*len(self.hypotheses) for p in order if p!=me}
        self.observations=Counter()
        self.rollout_choices=0
        self.rollout_worlds=0

    def observe(self,guesser,guess,results,removed=(),skipped=False):
        # 先用回合開始時的公開候選評估對手的猜測，再套用這一輪的回報。
        # 這能避免用對手出手後才知道的資訊解釋他的選擇。
        if not skipped and guess is not None:
            if self.learn and guesser!=self.me and guesser in self.weights:
                self._learn(guesser,guess)
            for p,a,b in results:
                code=5*a+b
                self.public[p]=[s for s in self.public[p] if self.code(guess,s)==code]
        self.alive=[p for p in self.alive if p not in removed]

    def _learn(self,actor,observed):
        opponents=[(p,self.public[p]) for p in self.alive if p!=actor and self.public[p]]
        if not opponents:
            return
        target,c=min(opponents,key=lambda row:len(row[1]))
        union=list(dict.fromkeys(s for _,values in opponents for s in values))
        # 把對手實際猜的數字放在第 0 項，後面抽樣作為比較基準。
        alternatives=union if len(union)<=32 else self.model_rng.sample(union,32)
        pool=[observed]+[g for g in alternatives if g!=observed]
        rows={}
        for p,values in opponents:
            # 對同一位回報者，各猜測方案使用同一批候選樣本來算分組。
            sample=values if len(values)<=128 else self.model_rng.sample(values,128)
            rows[p]=self.histograms(pool,sample)
        membership={p:set(values) for p,values in opponents}
        known=Counter(values[0] for _,values in opponents if len(values)==1)
        features={name:[] for name in STRATEGIES}
        for i,g in enumerate(pool):
            h=rows[target][i]
            allowed=g in membership[target]
            features['baseline'].append((len(h) if 2<len(c)<=2000 else 0) if allowed else -math.inf)
            features['entropy'].append(entropy(h) if allowed else -math.inf)
            features['expected'].append(-sum(v*v for v in h.values())/sum(h.values()) if allowed else -math.inf)
            features['minimax'].append(-max(h.values()) if allowed else -math.inf)
            total=sum(entropy(rows[p][i]) for p,_ in opponents)
            kills=sum(1/len(values) for p,values in opponents if g in membership[p])
            info=sum(entropy(rows[p][i])/math.log2(len(values)) if len(values)>1 else 0
                     for p,values in opponents)/len(opponents)
            features['multi_entropy'].append(known[g] if known else total)
            features['hybrid'].append(known[g] if known else 2.5*kills+info)
        likelihood=[]
        for name in STRATEGIES:
            feature=features[name]
            value=feature[0]
            if value==-math.inf:
                likelihood.append(.05)
            elif len(feature)==1:
                likelihood.append((math.exp(3)-1)/3)
            else:
                # 把實際猜測的分數和抽樣備選比較。分數相同時，各算一半。
                rank=(sum(x<value for x in feature[1:])+.5*sum(x==value for x in feature[1:]))/(len(feature)-1)
                likelihood.append(math.exp(3*rank))
        likelihood.append((math.exp(3)-1)/3)
        raw=[w*l for w,l in zip(self.weights[actor],likelihood)]
        total=sum(raw)
        # 保留少量均勻權重，讓目前評分較低的策略還能被之後的觀察重新支持。
        self.weights[actor]=[.98*v/total+.02/len(raw) for v in raw]
        self.observations[actor]+=1

    def _family(self,p,rng):
        weights=self.weights.get(p,[1/len(self.hypotheses)]*len(self.hypotheses))
        return rng.choices(self.hypotheses,weights=weights,k=1)[0]

    def _rollout(self,action,seed):
        rng=random.Random(seed)
        # 這局模擬從公開候選抽出假設答案，並在獨立副本更新候選。
        public={p:list(self.public[p]) for p in self.alive}
        secrets={p:(self.own_secret if p==self.me else rng.choice(public[p])) for p in self.alive}
        alive=list(self.alive)
        initial=len(alive)
        actor=self.me
        guess=action
        while True:
            removed=[]
            # 模擬回合和正式對局一樣，一次猜測會更新其他存活玩家的公開候選。
            for p in alive:
                if p==actor:
                    continue
                result=self.code(guess,secrets[p])
                public[p]=[s for s in public[p] if self.code(guess,s)==result]
                if result==20:
                    removed.append(p)
            alive=[p for p in alive if p not in removed]
            if self.me not in alive:
                return 0.0
            if len(alive)==1:
                return 1.0
            pos=self.order.index(actor)
            actor=next(self.order[(pos+i)%len(self.order)] for i in range(1,len(self.order)+1)
                       if self.order[(pos+i)%len(self.order)] in alive)
            if actor==self.me:
                # 前瞻只走到自己下一次出手，以這段期間的存活與淘汰情況評分。
                return .5+.2*(initial-len(alive))/(initial-1)
            family=self._family(actor,rng)
            opponents=[(p,public[p]) for p in alive if p!=actor]
            if family=='unknown':
                guess=rng.choice(min(opponents,key=lambda row:len(row[1]))[1])
            else:
                guess=select_guess(family,opponents,rng,self.histograms)

    def choose(self):
        opponents=[(p,self.public[p]) for p in self.alive if p!=self.me and self.public[p]]
        if not opponents:
            return self.rng.randrange(5040)
        known=Counter(c[0] for _,c in opponents if len(c)==1)
        if known:
            return max(known,key=known.get)
        # Large search spaces: retain the tested multi-entropy policy. Rollouts
        # are limited to late-game uncertainty so pure Python stays responsive.
        if max(len(self.public[p]) for p in self.alive)>32 or sum(len(self.public[p]) for p in self.alive)>96:
            return select_guess('multi_entropy',opponents,self.rng,self.histograms)
        pool=list(dict.fromkeys(s for _,c in opponents for s in c))
        if len(pool)>150:
            pool=self.rng.sample(pool,150)
        information=[0.0]*len(pool)
        kills=[0.0]*len(pool)
        for _,c in opponents:
            membership=set(c)
            for i,h in enumerate(self.histograms(pool,c)):
                information[i]+=entropy(h)
                kills[i]+=1/len(c) if pool[i] in membership else 0
        best=max(information)
        # Only resolve exact/numerical ties in information; do not sacrifice
        # the primary information objective merely to fit our opponent model.
        choices=[i for i in range(len(pool)) if best-information[i]<1e-10]
        best_kill=max(kills[i] for i in choices)
        choices=[i for i in choices if abs(kills[i]-best_kill)<1e-12]
        if len(choices)<=1:
            return pool[choices[0]]
        if len(choices)>4:
            choices=self.rng.sample(choices,4)
        actions=[pool[i] for i in choices]
        totals=[0.0]*len(actions)
        started=time.perf_counter()
        complete=0
        for _ in range(6):
            # 以一整輪為單位檢查時間。每個動作都評完同一批種子，累積分數才能直接比較。
            if complete and self.budget_seconds is not None and time.perf_counter()-started>self.budget_seconds:
                break
            seed=self.rollout_rng.getrandbits(64)
            # 同一輪讓各選數方案面對同一組抽樣條件，方便比較動作本身的差異。
            for i,action in enumerate(actions):
                totals[i]+=self._rollout(action,seed)
            complete+=1
        self.rollout_choices+=1
        self.rollout_worlds+=complete
        return actions[max(range(len(actions)),key=lambda i:totals[i])]
