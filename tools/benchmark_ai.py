"""Balanced, offline BC/1.0 strategy tournament (NumPy only for acceleration).

Run from the repo root: python tools/benchmark_ai.py --output experiments/ai-v1
Game rules mirror the honest, no-disconnect path of bc.Server. This is a
strategy experiment, not a replacement for network/protocol interoperability.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import random
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import bc
from bcai import LABELS, NUMBERS, STRATEGIES, feedback_code, select_guess


class MatrixScores:
    def __init__(self, cache):
        cache = Path(cache)
        cache.parent.mkdir(parents=True, exist_ok=True)
        if cache.exists():
            self.matrix = np.load(cache, allow_pickle=False)
        else:
            digits = np.array([[int(c) for c in s] for s in NUMBERS], dtype=np.uint16)
            masks = np.bitwise_or.reduce(1 << digits, axis=1)
            counts = np.array([i.bit_count() for i in range(1024)], dtype=np.uint8)
            self.matrix = np.empty((len(NUMBERS), len(NUMBERS)), dtype=np.uint8)
            for start in range(0, len(NUMBERS), 256):
                stop = min(start + 256, len(NUMBERS))
                a = np.zeros((stop-start, len(NUMBERS)), dtype=np.uint8)
                for col in range(4):
                    a += digits[start:stop, col, None] == digits[None, :, col]
                common = counts[masks[start:stop, None] & masks[None, :]]
                self.matrix[start:stop] = 4*a + common
            np.save(cache, self.matrix, allow_pickle=False)
        assert self.matrix.shape == (5040, 5040) and self.matrix.dtype == np.uint8
        assert np.all(np.diag(self.matrix) == 20)
        assert np.array_equal(self.matrix, self.matrix.T)
        rng = random.Random(78901)
        for _ in range(5000):
            g, s = rng.randrange(5040), rng.randrange(5040)
            assert self.matrix[g, s] == feedback_code(NUMBERS[g], NUMBERS[s])
        assert set(map(int, np.unique(self.matrix))) == {5*a+b for a,b in bc.VALID_FEEDBACK}

    def histograms(self, pool, candidates):
        codes = self.matrix[np.ix_(pool, candidates)]
        shifted = codes.astype(np.int32) + np.arange(len(pool), dtype=np.int32)[:, None]*21
        counts = np.bincount(shifted.ravel(), minlength=len(pool)*21).reshape(-1, 21)
        return [{i: int(v) for i,v in enumerate(row) if v} for row in counts]


def play(lineup, seed, scores, max_turns=60, agent_seeds=None):
    """Only public candidate IDs enter select_guess; secrets stay in referee."""
    setup_rng = random.Random(seed)
    n = len(lineup)
    secrets = [setup_rng.randrange(5040) for _ in lineup]
    rngs = [random.Random(seed*1009 + seat*97 + 7) for seat in range(n)]
    if agent_seeds is not None:
        # Exact parity fixture: normal TCP AI consumes one RNG choice when
        # choosing its secret, then continues with that same RNG for guesses.
        rngs = [random.Random(value) for value in agent_seeds]
        secrets = [rng.randrange(5040) for rng in rngs]
    candidates = [np.arange(5040, dtype=np.int32) for _ in lineup]
    alive = list(range(n))
    out_turn = {}
    trace = []
    timings = defaultdict(list)
    previous = -1
    for turn in range(1, max_turns+1):
        if len(alive) <= 1:
            break
        seat = next(i % n for i in range(previous+1, previous+n+1) if i % n in alive)
        previous = seat
        public = [(p, candidates[p].tolist()) for p in alive if p != seat]
        started = time.perf_counter()
        guess = select_guess(lineup[seat], public, rngs[seat], scores.histograms)
        timings[lineup[seat]].append(time.perf_counter()-started)
        assert 0 <= guess < 5040
        results = []
        eliminated = []
        for other in alive:
            if other == seat:
                continue
            code = int(scores.matrix[guess, secrets[other]])
            c = candidates[other]
            candidates[other] = c[scores.matrix[guess, c] == code]
            assert secrets[other] in candidates[other]
            assert len(candidates[other]) > 0
            results.append([other, code//5, code%5])
            if code == 20:
                eliminated.append(other)
                out_turn[other] = turn
        alive = [p for p in alive if p not in eliminated]
        trace.append({'turn': turn, 'guesser': seat, 'guess': NUMBERS[guess], 'results': results,
                      'eliminated': eliminated})
    entries = [(p, 'SURVIVOR' if p in alive else 'GUESSED', out_turn.get(p)) for p in range(n)]
    ranking = bc.compute_ranking(entries)
    rows = {p: {'status': status, 'out_turn': t, 'rank': rank} for p,status,t,rank in ranking}
    winners = sum(row['rank'] == 1 for row in rows.values())
    for p,row in rows.items():
        row.update(strategy=lineup[p], seat=p, win_share=1/winners if row['rank'] == 1 else 0,
                   normalized_rank=(row['rank']-1)/(n-1))
    assert math.isclose(sum(row['win_share'] for row in rows.values()), 1)
    return {'seed': seed, 'lineup': list(lineup), 'secrets': [NUMBERS[s] for s in secrets],
            'turns': len(trace), 'reason': 'LAST_PLAYER' if len(alive) <= 1 else 'MAX_TURNS',
            'ranking': [rows[p] for p in range(n)], 'trace': trace,
            'timings': dict(timings)}


def schedule(seed, six_blocks, four_blocks, duel_blocks):
    rng = random.Random(seed)
    # A block uses identical seat secrets and order, with cyclic policy rotation.
    for block in range(six_blocks):
        base = list(STRATEGIES)
        rng.shuffle(base)
        game_seed = rng.randrange(2**48)
        for rotation in range(6):
            yield 'mixed6', f'six-{block}', game_seed, base[rotation:]+base[:rotation]
    for combo in itertools.combinations(STRATEGIES, 4):
        for block in range(four_blocks):
            base = list(combo)
            rng.shuffle(base)
            game_seed = rng.randrange(2**48)
            name = 'four-'+'-'.join(combo)+f'-{block}'
            for rotation in range(4):
                yield 'mixed4', name, game_seed, base[rotation:]+base[:rotation]
    for strategy in STRATEGIES[1:]:
        for block in range(duel_blocks):
            game_seed = rng.randrange(2**48)
            name = f'duel-{strategy}-{block}'
            yield 'duel', name, game_seed, ['baseline', strategy]
            yield 'duel', name, game_seed, [strategy, 'baseline']


def block_interval(block_values, rng):
    """95% percentile bootstrap, resampling whole matched blocks (2000 draws)."""
    blocks = list(block_values.values())
    if not blocks:
        return [None, None]
    draws = []
    for _ in range(2000):
        chosen = [blocks[rng.randrange(len(blocks))] for _ in blocks]
        draws.append(sum(sum(v) for v in chosen)/sum(len(v) for v in chosen))
    draws.sort()
    return [draws[49], draws[1949]]


def summarize(games):
    groups = defaultdict(list)
    for game in games:
        for row in game['ranking']:
            # Baseline appears once per match: no self-play is in the schedule.
            modes = [game['mode']]
            if game['mode'].startswith('mixed'):
                modes.append('mixed_all')
            for mode in modes:
                key = (mode, row['strategy'], game.get('challenger') if mode == 'duel' else None)
                groups[key].append((game,row))
    result = []
    rng = random.Random(446602)
    for (mode,strategy,challenger), rows in sorted(groups.items()):
        blocks = defaultdict(list)
        timings = []
        for game,row in rows:
            blocks[game['block']].append(row['win_share'])
            timings.extend(game['timings'].get(strategy, []))
        timings.sort()
        result.append({'mode': mode, 'strategy': strategy, 'challenger': challenger,
            'games': len(rows), 'blocks': len(blocks),
            'win_share': sum(row['win_share'] for _,row in rows),
            'win_rate': statistics.mean(row['win_share'] for _,row in rows),
            'win_rate_ci95': block_interval(blocks, rng),
            'first_place_count': sum(row['rank'] == 1 for _,row in rows),
            'shared_first_count': sum(0 < row['win_share'] < 1 for _,row in rows),
            'mean_rank': statistics.mean(row['rank'] for _,row in rows),
            'mean_normalized_rank': statistics.mean(row['normalized_rank'] for _,row in rows),
            'mean_game_turns': statistics.mean(game['turns'] for game,_ in rows),
            'decision_count': len(timings), 'decision_ms_mean': statistics.mean(timings)*1000,
            'decision_ms_p95': timings[min(len(timings)-1, math.ceil(len(timings)*.95)-1)]*1000,
            'decision_ms_max': max(timings)*1000,
            'simulated_failures': 0})
    return result


def markdown_report(meta, summaries):
    lines = ['# AI 策略混合對戰實驗', '',
        '此為本機誠實玩家模擬，並非老師參考 AI 成績或他組互通證據。', '',
        f"共 {meta['games']} 局；種子 {meta['seed']}；每局最多 60 回合。",
        '相同區塊固定座位的秘密數字與輪轉順序，再循環輪換策略；秘密數字可重複。',
        '每位 AI 只讀公開回報形成的候選集合；不讀對手答案。四人局涵蓋全部 15 種策略組合。',
        '勝率按並列第一平分一勝，95% 區間採整個配對區塊重抽樣 2,000 次，非逐局獨立假設。', '',
        '| 策略 | 四人勝率 | 六人勝率 | 混合總勝率（95% 區間） | 混合平均名次 |',
        '| --- | ---: | ---: | ---: | ---: |']
    indexed = {(r['mode'],r['strategy']):r for r in summaries if r['mode'] != 'duel'}
    for strategy in sorted(STRATEGIES, key=lambda s: -indexed['mixed_all',s]['win_rate']):
        r = indexed['mixed_all',strategy]
        lo,hi = r['win_rate_ci95']
        lines.append(f"| {LABELS[strategy]} (`{strategy}`) | {indexed['mixed4',strategy]['win_rate']:.1%} | "
                     f"{indexed['mixed6',strategy]['win_rate']:.1%} | {r['win_rate']:.1%} ({lo:.1%}–{hi:.1%}) | {r['mean_rank']:.3f} |")
    lines += ['', '## 與原版基準的雙人對戰', '', '| 挑戰策略 | 局數 | 勝率（95% 區間） |', '| --- | ---: | ---: |']
    for r in summaries:
        if r['mode'] == 'duel' and r['strategy'] != 'baseline':
            lo,hi=r['win_rate_ci95']
            lines.append(f"| {LABELS[r['strategy']]} | {r['games']} | {r['win_rate']:.1%} ({lo:.1%}–{hi:.1%}) |")
    lines += ['', '## 條件與限制', '',
        '- 所有新策略最多評估 150 個喊數、每位對手最多抽樣 500 個候選；同分保留第一個。',
        '- 原版保留候選超過 2,000 時隨機猜測的捷徑；新策略開局就計算資訊，因此不是單一因素消融實驗。',
        '- 單目標策略鎖定候選最少的對手；多人策略從各對手候選聯集選數，已知唯一答案優先淘汰。',
        '- hybrid 的淘汰權重 2.5 在執行前固定；未依本次結果調參。沒有使用外部探測數字。',
        '- 矩陣加速僅取代 A/B 統計運算，選數決策與標準函式庫版本相同；其時間不能當正式 TCP AI 耗時。',
        '- 模擬不包含網路、逾時、惡意回報或協定失誤；另以實際 TCP 對局確認整合。',
        '- 混合總勝率依本次四人／六人出場數加權；四人與六人隨機勝率分別為 25%／16.67%。',
        '- 同一玩家在多人局取得的資訊也可能幫助下一位玩家，單挑強不保證多人局最強。',
        '- 不因本次排名自動更改正式預設策略，也不重啟線上服務。', '',
        '完整逐局紀錄見 `games.jsonl`，機器可讀統計與執行環境見 `summary.json`。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'experiments/ai-v1')
    parser.add_argument('--cache', type=Path, default=ROOT/'test-results/ai/score-matrix.npy')
    parser.add_argument('--seed', type=int, default=20261110)
    parser.add_argument('--six-blocks', type=int, default=50)
    parser.add_argument('--four-blocks', type=int, default=5)
    parser.add_argument('--duel-blocks', type=int, default=50)
    args = parser.parse_args()
    assert min(args.six_blocks,args.four_blocks,args.duel_blocks)>0
    args.output.mkdir(parents=True,exist_ok=True)
    scores = MatrixScores(args.cache)
    jobs = list(schedule(args.seed,args.six_blocks,args.four_blocks,args.duel_blocks))
    games = []
    started = time.perf_counter()
    with (args.output/'games.jsonl').open('w',encoding='utf-8') as f:
        for i,(mode,block,seed,lineup) in enumerate(jobs,1):
            game = play(lineup,seed,scores)
            game.update(mode=mode,block=block,index=i)
            if mode == 'duel':
                game['challenger'] = next(s for s in lineup if s!='baseline')
            f.write(json.dumps(game,ensure_ascii=False,separators=(',',':'))+'\n')
            f.flush()
            games.append(game)
            if i%50 == 0 or i==len(jobs):
                print(f'{i}/{len(jobs)} games, {time.perf_counter()-started:.1f}s',flush=True)
    meta = {'seed':args.seed,'games':len(games), 'six_blocks':args.six_blocks,
        'four_blocks_per_combination':args.four_blocks,'duel_blocks_per_challenger':args.duel_blocks,
        'seconds':time.perf_counter()-started,'python':sys.version,'platform':platform.platform(),
        'numpy':np.__version__,'max_turns':60,'strategy_order':STRATEGIES,
        'source_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                         for name in ['bc.py','bcai.py','tools/benchmark_ai.py']},
        'outcomes':dict(Counter(g['reason'] for g in games))}
    summaries = summarize(games)
    (args.output/'summary.json').write_text(json.dumps({'meta':meta,'results':summaries},ensure_ascii=False,indent=2),encoding='utf-8')
    (args.output/'REPORT.md').write_text(markdown_report(meta,summaries),encoding='utf-8')
    print(json.dumps(meta,ensure_ascii=False,indent=2),flush=True)


if __name__ == '__main__':
    main()
