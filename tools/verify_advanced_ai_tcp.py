"""Verify new secret and opponent policies over real TCP against matched simulation."""
import argparse
import asyncio
from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bc
from tools.verify_ai_tcp import ProbeAI
from tools.benchmark_ai import MatrixScores
from tools.benchmark_advanced_ai import VARIANTS,play_variant


async def run_game(opponents,focal,seed,variant,folder,scores):
    n=len(opponents)+1
    guess_policy,secret_policy,_=VARIANTS[variant]
    lineup=list(opponents);lineup.insert(focal,guess_policy)
    args=SimpleNamespace(host='127.0.0.1',port=0,players=n,bots=0,bot_cmd=None,
        guess_timeout=10,feedback_timeout=10,commit_timeout=10,reveal_timeout=5,
        max_turns=60,max_skips=3,games=1,log_dir=str(folder/'logs'))
    referee=bc.Server(args);referee.say=lambda text:None
    listener=await asyncio.start_server(referee.handle_conn,'127.0.0.1',0,limit=bc.MAX_LINE)
    args.port=listener.sockets[0].getsockname()[1]
    clients=[];tasks=[]
    try:
        with patch.object(bc.random,'shuffle',lambda order:None):
            server_task=asyncio.create_task(referee.run_game())
            await asyncio.sleep(0)
            for p,strategy in enumerate(lineup):
                c=ProbeAI(SimpleNamespace(host='127.0.0.1',port=args.port,name=f'QA{p}',
                    team='QA',strategy=strategy,secret_strategy=secret_policy if p==focal else 'random',
                    seed=seed*1009+p*97+7,quiet=True))
                clients.append(c);tasks.append(asyncio.create_task(c.run()))
                await asyncio.wait_for(c.ready.wait(),5)
            await asyncio.wait_for(asyncio.gather(server_task,*tasks),60)
        expected=play_variant(opponents,focal,seed,variant,scores,normal_rng=True)
        messages=clients[0].messages
        errors=[m for c in clients for m in c.messages if m['type']=='ERROR']
        assert not errors,errors
        reveals=[m for m in messages if m['type']=='REVEALED']
        assert len(reveals)==n and all(m['verdict']=='OK' for m in reveals)
        live=[]
        for m in messages:
            if m['type']=='TURN_RESULT':
                assert not m['skipped']
                live.append({'turn':m['turn_id'],'guesser':int(m['guesser'][1:])-1,'guess':m['guess'],
                    'results':[[int(r['player'][1:])-1,r['a'],r['b']] for r in m['results']],
                    'eliminated':[int(p[1:])-1 for p in m['eliminated']]})
        assert live==expected['trace'],('TCP mismatch',variant,seed)
        end=next(m for m in messages if m['type']=='GAME_OVER')
        assert end['reason']=='LAST_PLAYER'
        actual=next(r for r in end['ranking'] if r['player']==clients[focal].me)
        assert actual['rank']==expected['rank']
        return {'variant':variant,'players':n,'seed':seed,'game_id':end['game_id'],
            'turns':end['turns'],'trace_exact_match':True,'errors':0,'reveals_ok':n,
            'focal_rank':actual['rank'],'focal_decisions_seconds':clients[focal].decision_seconds,
            'rollout_choices':getattr(clients[focal],'opponent_model',None).rollout_choices
                              if getattr(clients[focal],'opponent_model',None) else 0}
    finally:
        listener.close();await listener.wait_closed()
        for task in [*tasks,locals().get('server_task')]:
            if task and not task.done():task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        for c in list(referee.conns):c.close()
        if referee.logf:referee.logf.close()


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'experiments/secret-model/tcp')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    scores=MatrixScores(ROOT/'test-results/ai/score-matrix.npy')
    rows=[]
    for i,opponents in enumerate([('baseline',),('entropy','expected','minimax'),
            ('baseline','entropy','expected','minimax','hybrid')]):
        for j,variant in enumerate(['secret_only','model_only','combined']):
            row=await run_game(opponents,i,607001+i*100+j,variant,args.output,scores)
            rows.append(row)
            print(f"TCP {len(rows)}/9: {variant}, {len(opponents)+1} players, exact match, 0 errors",flush=True)
    timing={}
    for variant in ['secret_only','model_only','combined']:
        values=sorted(t for row in rows if row['variant']==variant for t in row['focal_decisions_seconds'])
        timing[variant]={'decisions':len(values),'mean_ms':statistics.mean(values)*1000,'max_ms':max(values)*1000}
    result={'games':rows,'runtime_timing':timing,'all_match':True,'errors':0}
    (args.output/'results.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(timing,indent=2),flush=True)


if __name__=='__main__':asyncio.run(main())
