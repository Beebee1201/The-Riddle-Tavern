"""Independently recalculate experiment feedback, turn order, ranks and seat counts."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bc
from bcai import STRATEGIES


def audit(folder):
    summary=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
    for name,digest in summary['meta']['source_sha256'].items():
        source=folder/'source'/name
        if not source.exists():
            source=ROOT/name
        assert hashlib.sha256(source.read_bytes()).hexdigest()==digest,('Source changed',name)
    games=0
    feedbacks=0
    exposure=Counter()
    seats=Counter()
    wins=Counter()
    for line in (folder/'games.jsonl').read_text(encoding='utf-8').splitlines():
        game=json.loads(line)
        n=len(game['lineup'])
        assert len(set(game['lineup']))==n
        assert all(bc.valid_number(secret) for secret in game['secrets'])
        alive=list(range(n))
        previous=-1
        out={}
        for turn,record in enumerate(game['trace'],1):
            assert len(alive)>1
            guesser=next(i%n for i in range(previous+1,previous+n+1) if i%n in alive)
            assert record['turn']==turn and record['guesser']==guesser
            assert bc.valid_number(record['guess'])
            previous=guesser
            expected_results=[[p,*bc.score(record['guess'],game['secrets'][p])]
                              for p in alive if p!=guesser]
            assert record['results']==expected_results
            eliminated=[p for p,a,b in expected_results if (a,b)==(4,0)]
            assert record['eliminated']==eliminated
            out.update({p:turn for p in eliminated})
            alive=[p for p in alive if p not in eliminated]
            feedbacks+=len(expected_results)
        assert len(game['trace'])==game['turns']<=60
        assert game['reason']==('LAST_PLAYER' if len(alive)==1 else 'MAX_TURNS')
        first=sum(row['rank']==1 for row in game['ranking'])
        assert abs(sum(row['win_share'] for row in game['ranking'])-1)<1e-12
        for row in game['ranking']:
            p=row['seat']
            assert row['strategy']==game['lineup'][p]
            # Independent standard competition ranking (ties skip positions).
            rank=1 if p in alive else 1+len(alive)+sum(t>out[p] for t in out.values())
            assert row['rank']==rank
            assert row['out_turn']==out.get(p)
            assert row['status']==('SURVIVOR' if p in alive else 'GUESSED')
            assert row['win_share']==(1/first if rank==1 else 0)
            for mode in [game['mode']]+(['mixed_all'] if game['mode'].startswith('mixed') else []):
                opponent=game.get('challenger') if mode=='duel' else None
                key=(mode,row['strategy'],opponent)
                exposure[key]+=1
                wins[key]+=row['win_share']
            seats[game['mode'],row['strategy'],p]+=1
        games+=1
    assert games==summary['meta']['games']
    for row in summary['results']:
        key=(row['mode'],row['strategy'],row['challenger'])
        assert exposure[key]==row['games'] and wins[key]==row['win_share']
        assert abs(wins[key]/exposure[key]-row['win_rate'])<1e-12
    for mode,n in [('mixed4',4),('mixed6',6)]:
        for strategy in STRATEGIES:
            counts=[seats[mode,strategy,p] for p in range(n)]
            assert len(set(counts))==1,(mode,strategy,counts)
    result={'games_replayed':games,'feedbacks_recalculated':feedbacks,
            'all_scores_ranks_turn_order_and_summary_match':True,
            'mixed_seats_balanced':True,'source_hashes_match':True,
            'games_sha256':hashlib.sha256((folder/'games.jsonl').read_bytes()).hexdigest()}
    (folder/'audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',nargs='?',type=Path,default=ROOT/'experiments/ai-validation')
    print(json.dumps(audit(parser.parse_args().folder),indent=2))
