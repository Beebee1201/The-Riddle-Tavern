"""Enumerate all 5,040 secrets against policy trees; train and hold out RNG seeds.

A tree shares the same policy RNG state until observations diverge, equivalent
to replaying the single-target solver separately for every possible secret.
No finite sample proves an absolute worst case over all random streams.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
from bcai import STRATEGIES, NUMBERS, NUMBER_ID, select_guess
from tools.benchmark_ai import MatrixScores


def solve_tree(strategy,seed,scores):
    depths=np.zeros(5040,dtype=np.uint8)
    initial=random.Random(seed).getstate()
    stack=[(list(range(5040)),initial,1)]
    while stack:
        candidates,state,depth=stack.pop()
        assert depth<=60
        rng=random.Random()
        rng.setstate(state)
        g=select_guess(strategy,[(0,candidates)],rng,scores.histograms)
        next_state=rng.getstate()
        c=np.asarray(candidates,dtype=np.int32)
        codes=scores.matrix[g,c]
        for code in np.unique(codes):
            child=c[codes==code]
            if code==20:
                depths[child]=depth
            else:
                assert len(child)<len(c)
                stack.append((child.tolist(),next_state,depth+1))
    assert np.all(depths>0)
    return depths


def interval(values):
    # Independent random-stream means; approximate 95% interval for paired gain.
    a=np.asarray(values,dtype=float)
    margin=1.96*float(a.std(ddof=1))/len(a)**.5 if len(a)>1 else 0
    return [float(a.mean()-margin),float(a.mean()+margin)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train-seeds',type=int,default=24)
    parser.add_argument('--test-seeds',type=int,default=24)
    parser.add_argument('--output',type=Path,default=ROOT/'experiments/secret-model')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    scores=MatrixScores(ROOT/'test-results/ai/score-matrix.npy')
    started=time.perf_counter()
    arrays={}
    for stage,count,base in [('train',args.train_seeds,391000),('test',args.test_seeds,792000)]:
        values=[]
        for i,strategy in enumerate(STRATEGIES):
            rows=[]
            for k in range(count):
                rows.append(solve_tree(strategy,base+i*10000+k,scores))
            values.append(rows)
            print(f'{stage} {strategy}: {count} complete 5040-secret trees, {time.perf_counter()-started:.1f}s',flush=True)
        arrays[stage]=np.asarray(values,dtype=np.uint8)
    means=arrays['train'].mean(axis=1)
    # Fixed before evaluation: prefer secrets difficult even for the best family,
    # then use the ensemble mean as a secondary, low-weight consideration.
    robust=means.min(axis=0)+.15*means.mean(axis=0)
    pool=sorted(range(5040),key=lambda s:(-float(robust[s]),s))[:1008]
    weights=np.full(5040,.5/5040)
    weights[pool]+=.5/len(pool)
    profile={'version':1,'uniform_fraction':.5,'pool':pool,
        'training':{'seeds_per_family':args.train_seeds,'seed_base':391000,
                    'families':STRATEGIES,'criterion':'min family mean + 0.15 * ensemble mean',
                    'pool_size':1008},
        'note':'Experimental prior: fixed-policy biases only, not intrinsically hard digits.'}
    report=[]
    for i,strategy in enumerate(STRATEGIES):
        held=arrays['test'][i].astype(float)
        uniform=held.mean(axis=1)
        selected=held@weights
        # Control: a solver that privately renames digit labels. Its feedback
        # is unchanged, but lexical tie-breaking no longer has fixed bias.
        sym=[]
        for k,row in enumerate(held):
            mapping=list('0123456789')
            random.Random(880000+i*10000+k).shuffle(mapping)
            ids=[NUMBER_ID[''.join(mapping[int(c)] for c in s)] for s in NUMBERS]
            sym.append(float(row[np.asarray(ids)]@weights))
        gain=selected-uniform
        top=np.argsort(-means[i],kind='stable')[:10]
        report.append({'strategy':strategy,'uniform_guesses_mean':float(uniform.mean()),
            'robust_guesses_mean':float(selected.mean()),'gain_mean':float(gain.mean()),
            'gain_ci95_approx':interval(gain),'renamed_solver_guesses_mean':float(np.mean(sym)),
            'renamed_gain_mean':float(np.mean(sym-uniform)),
            'renamed_gain_ci95_approx':interval(sym-uniform),
            'worst_observed_guesses':int(held.max()),
            'training_hard_examples':[{'secret':NUMBERS[int(s)],'training_mean':float(means[i,s])} for s in top]})
    data_dir=ROOT/'ai-data'
    data_dir.mkdir(exist_ok=True)
    (data_dir/'secret-profile.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2),encoding='utf-8')
    np.savez_compressed(args.output/'depths.npz',**arrays)
    result={'train_seeds_per_family':args.train_seeds,'test_seeds_per_family':args.test_seeds,
        'secrets_per_tree':5040,'solver_runs_equivalent':5040*len(STRATEGIES)*(args.train_seeds+args.test_seeds),
        'seconds':time.perf_counter()-started,'results':report,
        'source_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
            for name in ['bcai.py','tools/train_secret_policy.py']},
        'profile_sha256':hashlib.sha256((data_dir/'secret-profile.json').read_bytes()).hexdigest()}
    (args.output/'secret-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'seconds':result['seconds'],'results':report},ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':
    main()
