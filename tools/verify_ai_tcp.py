"""Actual loopback TCP games, standard-library decision timing, and simulator parity.

The server only fixes the random starting order for a reproducible test. Clients
use the production AIClient, its normal COMMIT/REVEAL flow and private RNG.
"""
import argparse
import asyncio
from collections import defaultdict
import json
from pathlib import Path
import random
import statistics
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bc
from bcai import STRATEGIES
from tools.benchmark_ai import MatrixScores, play


class ProbeAI(bc.AIClient):
    def __init__(self,args):
        super().__init__(args)
        self.ready=asyncio.Event()
        self.messages=[]
        self.decision_seconds=[]

    async def handle(self,message):
        self.messages.append(message)
        await super().handle(message)
        if message['type']=='WELCOME':
            self.ready.set()

    def choose_guess(self):
        start=time.perf_counter()
        value=super().choose_guess()
        self.decision_seconds.append(time.perf_counter()-start)
        return value


async def game(lineup,seed,folder,scores):
    args=SimpleNamespace(host='127.0.0.1',port=0,players=len(lineup),bots=0,
        bot_cmd=None,guess_timeout=10,feedback_timeout=10,commit_timeout=10,
        reveal_timeout=5,max_turns=60,max_skips=3,games=1,log_dir=str(folder))
    referee=bc.Server(args)
    referee.say=lambda text:None
    listener=await asyncio.start_server(referee.handle_conn,'127.0.0.1',0,limit=bc.MAX_LINE)
    args.port=listener.sockets[0].getsockname()[1]
    clients=[]
    tasks=[]
    agent_seeds=[seed*1009+i*97+7 for i in range(len(lineup))]
    try:
        # Public order is seat order; compare the same order in the simulator.
        with patch.object(bc.random,'shuffle',lambda order:None):
            server_task=asyncio.create_task(referee.run_game())
            await asyncio.sleep(0)
            for seat,strategy in enumerate(lineup):
                client=ProbeAI(SimpleNamespace(host='127.0.0.1',port=args.port,
                    name=f'TEST-{seat}-{strategy}'[:20],team='QA',quiet=True,
                    strategy=strategy,seed=agent_seeds[seat]))
                clients.append(client)
                tasks.append(asyncio.create_task(client.run()))
                await asyncio.wait_for(client.ready.wait(),5)
            await asyncio.wait_for(asyncio.gather(server_task,*tasks),60)
        errors=[m for c in clients for m in c.messages if m['type']=='ERROR']
        assert not errors,errors
        reference=clients[0].messages
        revealed=[m for m in reference if m['type']=='REVEALED']
        assert len(revealed)==len(lineup)
        assert all(m['verdict']=='OK' for m in revealed)
        ending=next(m for m in reference if m['type']=='GAME_OVER')
        assert ending['reason']=='LAST_PLAYER',ending
        assert all(r['status'] in ('SURVIVOR','GUESSED') for r in ending['ranking'])
        expected=play(lineup,seed,scores,agent_seeds=agent_seeds)
        live_trace=[]
        for message in reference:
            if message['type']=='TURN_RESULT':
                assert not message['skipped']
                live_trace.append({'turn':message['turn_id'],
                    'guesser':int(message['guesser'][1:])-1,'guess':message['guess'],
                    'results':[[int(r['player'][1:])-1,r['a'],r['b']] for r in message['results']],
                    'eliminated':[int(p[1:])-1 for p in message['eliminated']]})
        assert live_trace==expected['trace'],('Simulator/TCP mismatch',live_trace,expected['trace'])
        actual_ranks={int(r['player'][1:])-1:r['rank'] for r in ending['ranking']}
        assert actual_ranks=={r['seat']:r['rank'] for r in expected['ranking']}
        return {'seed':seed,'lineup':list(lineup),'game_id':ending['game_id'],
                'turns':ending['turns'],'reason':ending['reason'],'errors':len(errors),
                'reveals_ok':len(revealed),'simulator_trace_exact_match':True,
                'timings':{c.a.strategy:c.decision_seconds for c in clients},
                'ranking':ending['ranking']}
    finally:
        listener.close()
        await listener.wait_closed()
        for task in [*tasks,locals().get('server_task')]:
            if task and not task.done():
                task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        for conn in list(referee.conns):
            conn.close()
        if referee.logf:
            referee.logf.close()


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'experiments/ai-validation/tcp')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    scores=MatrixScores(ROOT/'test-results/ai/score-matrix.npy')
    schedule=[STRATEGIES,STRATEGIES[1:]+STRATEGIES[:1],
              ('baseline','entropy','expected','minimax'),
              ('baseline','expected','multi_entropy','hybrid')]
    schedule += [('baseline',strategy) for strategy in STRATEGIES[1:]]
    results=[]
    for i,lineup in enumerate(schedule):
        result=await game(lineup,90000+i,args.output/'logs',scores)
        results.append(result)
        print(f"TCP {i+1}/{len(schedule)}: {len(lineup)} players, {result['turns']} turns, exact parity, 0 errors",flush=True)
    times=defaultdict(list)
    for result in results:
        for strategy,values in result['timings'].items():
            times[strategy].extend(values)
    timing_rows={}
    for strategy,values in times.items():
        values.sort()
        timing_rows[strategy]={'decisions':len(values),'mean_ms':statistics.mean(values)*1000,
            'p95_ms':values[min(len(values)-1,int(len(values)*.95))]*1000,'max_ms':max(values)*1000}
    out={'games':results,'standard_library_runtime_timing':timing_rows,
         'all_traces_match':True,'total_errors':0,
         'limits_seconds':{'guess':10,'feedback':10,'commit':10,'reveal':5},
         'note':'Local TCP integration evidence; not a reference-server or cross-group result.'}
    (args.output/'results.json').write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(timing_rows,indent=2),flush=True)


if __name__=='__main__':
    asyncio.run(main())
