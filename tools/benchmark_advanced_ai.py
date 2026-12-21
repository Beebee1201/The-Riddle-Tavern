"""Paired ablation: secret policy vs opponent-model tie breaking, no hidden inputs."""
import argparse
from collections import Counter,defaultdict
import hashlib
import itertools
import json
from pathlib import Path
import random
import statistics
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bc
from bcai import STRATEGIES, NUMBERS, NUMBER_ID, select_guess
from bcadvanced import OpponentModel,select_secret
from tools.benchmark_ai import MatrixScores,block_interval

VARIANTS={'control':('multi_entropy','random',False),
          'secret_only':('multi_entropy','robust',False),
          'rollout_uniform':('lookahead','random',False),
          'model_only':('lookahead','random',True),
          'combined':('lookahead','robust',True)}


def play_variant(opponents,focal,seed,variant,scores,*,normal_rng=False):
    n=len(opponents)+1
    guess_policy,secret_policy,learn=VARIANTS[variant]
    lineup=list(opponents)
    lineup.insert(focal,'FOCAL')
    rngs=[random.Random(seed*1009+p*97+7) for p in range(n)]
    # Independent private setup stream avoids changing opponents' answers when
    # the focal policy changes. TCP parity can use the normal shared stream.
    if normal_rng:
        secrets=[select_secret(secret_policy if p==focal else 'random',rngs[p]) for p in range(n)]
    else:
        secrets=[select_secret(secret_policy if p==focal else 'random',random.Random(seed*3109+p*293+71)) for p in range(n)]
    matrix=scores.matrix
    code=lambda g,s:int(matrix[g,s])
    model=OpponentModel(focal,range(n),secrets[focal],rngs[focal],
        histograms=scores.histograms,code=code,learn=learn,budget_seconds=None) if guess_policy=='lookahead' else None
    public=[list(range(5040)) for _ in range(n)]
    alive=list(range(n));out={};trace=[];last=-1
    correct=0;observed=0;times=[]
    for turn in range(1,61):
        if len(alive)<=1:break
        actor=next(p%n for p in range(last+1,last+n+1) if p%n in alive)
        last=actor
        begin=time.perf_counter()
        if actor==focal and model:
            model.alive=list(alive)
            guess=model.choose()
        else:
            guess=select_guess(guess_policy if actor==focal else lineup[actor],
                [(p,public[p]) for p in alive if p!=actor],rngs[actor],scores.histograms)
        if actor==focal:times.append(time.perf_counter()-begin)
        results=[];removed=[]
        for p in alive:
            if p==actor:continue
            value=code(guess,secrets[p])
            results.append([p,value//5,value%5])
            c=public[p]
            values=matrix[guess,c]
            public[p]=[s for s,v in zip(c,values) if v==value]
            assert secrets[p] in public[p]
            if value==20:
                removed.append(p);out[p]=turn
        if model:
            model.observe(actor,guess,results,removed)
            # Ground-truth labels are used ONLY here, outside model code, for
            # evaluation. They are not passed into choose/observe or priors.
            if actor!=focal and learn:
                best=max(range(len(model.hypotheses)),key=model.weights[actor].__getitem__)
                correct+=model.hypotheses[best]==lineup[actor]
                observed+=1
        alive=[p for p in alive if p not in removed]
        trace.append({'turn':turn,'guesser':actor,'guess':NUMBERS[guess],
                      'results':results,'eliminated':removed})
    ranking=bc.compute_ranking([(p,'SURVIVOR' if p in alive else 'GUESSED',out.get(p)) for p in range(n)])
    row=next(r for r in ranking if r[0]==focal)
    rank=row[3];first=sum(r[3]==1 for r in ranking)
    return {'variant':variant,'players':n,'seed':seed,'focal':focal,'opponents':list(opponents),
        'secrets':[NUMBERS[s] for s in secrets],'trace':trace,'rank':rank,
        'win_share':1/first if rank==1 else 0,'turns':len(trace),
        'reason':'LAST_PLAYER' if len(alive)==1 else 'MAX_TURNS',
        'normalized_rank':(rank-1)/(n-1),'decision_seconds':times,
        'model_correct':correct,'model_observations':observed,
        'rollout_choices':model.rollout_choices if model else 0,
        'rollout_worlds':model.rollout_worlds if model else 0}


def schedule(seed,duel,four,six):
    rng=random.Random(seed)
    for n,repeats in [(2,duel),(4,four),(6,six)]:
        for opponents in itertools.combinations(STRATEGIES,n-1):
            for k in range(repeats):
                values=list(opponents);rng.shuffle(values)
                setup=rng.randrange(2**40)
                block=f'{n}-'+','.join(opponents)+f'-{k}'
                for focal in range(n):
                    yield block,values,focal,setup


def summary(games):
    groups=defaultdict(list)
    for game in games:groups[game['players'],game['variant']].append(game)
    rows=[];rng=random.Random(800132)
    for (n,variant),values in sorted(groups.items()):
        blocks=defaultdict(list)
        diffs=defaultdict(list)
        controls={(g['block'],g['focal']):g['win_share'] for g in groups[n,'control']}
        for g in values:
            blocks[g['block']].append(g['win_share'])
            diffs[g['block']].append(g['win_share']-controls[g['block'],g['focal']])
        rows.append({'players':n,'variant':variant,'games':len(values),
            'win_rate':statistics.mean(g['win_share'] for g in values),
            'win_rate_ci95':block_interval(blocks,rng),
            'paired_gain_vs_control':statistics.mean(v for group in diffs.values() for v in group),
            'paired_gain_ci95':block_interval(diffs,rng),
            'mean_rank':statistics.mean(g['rank'] for g in values),
            'model_observations':sum(g['model_observations'] for g in values),
            'model_correct':sum(g['model_correct'] for g in values),
            'rollout_choices':sum(g['rollout_choices'] for g in values),
            'decision_ms_max':max(t for g in values for t in g['decision_seconds'])*1000})
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'experiments/secret-model/ablation')
    parser.add_argument('--seed',type=int,default=603012)
    parser.add_argument('--duel-blocks',type=int,default=25)
    parser.add_argument('--four-blocks',type=int,default=5)
    parser.add_argument('--six-blocks',type=int,default=10)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    scores=MatrixScores(ROOT/'test-results/ai/score-matrix.npy')
    jobs=list(schedule(args.seed,args.duel_blocks,args.four_blocks,args.six_blocks))
    games=[];started=time.perf_counter()
    with (args.output/'games.jsonl').open('w',encoding='utf-8') as f:
        for block,opponents,focal,seed in jobs:
            for variant in VARIANTS:
                game=play_variant(opponents,focal,seed,variant,scores)
                game['block']=block
                f.write(json.dumps(game,separators=(',',':'))+'\n');f.flush();games.append(game)
            if len(games)%250==0 or len(games)==len(jobs)*len(VARIANTS):
                print(f'{len(games)}/{len(jobs)*len(VARIANTS)} games, {time.perf_counter()-started:.1f}s',flush=True)
    meta={'seed':args.seed,'games':len(games),'seconds':time.perf_counter()-started,
        'blocks':{'duel':args.duel_blocks,'four':args.four_blocks,'six':args.six_blocks},
        'variants':VARIANTS,'rollouts':{'max_actions':4,'worlds':6,'max_each_candidates':32,'max_total_candidates':96},
        'source_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
            ['bc.py','bcai.py','bcadvanced.py','tools/benchmark_advanced_ai.py','ai-data/secret-profile.json']}}
    result={'meta':meta,'results':summary(games)}
    (args.output/'summary.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,indent=2,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
