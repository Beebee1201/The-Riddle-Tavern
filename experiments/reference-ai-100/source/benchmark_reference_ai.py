"""Play real TCP duels against an unchanged copy of the course reference AI.

Each pair repeats both agents' RNG seeds and reverses registration order. The
referee uses the same shuffle seed in both games, so each agent starts once.
Only ordinary BC/1.0 messages cross the sockets; neither AI reads referee state.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import shutil
import statistics
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bc
from tools.verify_logs import verify

NAMES = {'ours': 'TAVERN-AI', 'reference': 'REF-AI'}
REFERENCE_BOOTSTRAP = (
    'import random,runpy,sys;'
    'seed=int(sys.argv[1]);sys.argv=sys.argv[2:];'
    'random.seed(seed);runpy.run_path(sys.argv[0],run_name="__main__")'
)


def schedule(games, seed):
    if games < 2 or games % 2:
        raise ValueError('Use a positive even number of games')
    rng = random.Random(seed)
    result = []
    for pair in range(games // 2):
        seeds = {key: rng.randrange(2**48) for key in ('server', 'ours', 'reference')}
        for order in (['ours', 'reference'], ['reference', 'ours']):
            result.append({'game_number': len(result) + 1, 'pair': pair + 1,
                           'registration_order': order, 'seeds': seeds.copy()})
    return result


def win_score(rank, error_count, status, joined=True):
    # Follow the course rule: an ERROR or forfeiture makes our win score zero,
    # even if a faulty client happened to appear first in the final ranking.
    if not joined or error_count or status not in ('SURVIVOR', 'GUESSED'):
        return 0.0, True
    if rank is None:
        return 0.0, True
    return (1.0 if rank == 1 else 0.0), False


def summarize(rows):
    scores = [r['ours']['win_share'] for r in rows]
    blocks = {}
    for row in rows:
        blocks.setdefault(row['pair'], []).append(row['ours']['win_share'])
    block_means = [statistics.mean(v) for v in blocks.values()]
    rng = random.Random(831570)
    draws = sorted(statistics.mean(rng.choice(block_means) for _ in block_means)
                   for _ in range(2000))
    complete = [r for r in rows if r['completed']]
    ranks = [r['ours']['rank'] for r in rows if r['ours']['rank'] is not None]
    latencies = sorted(v for r in rows for v in r['ours']['guess_response_ms'])
    return {
        'games': len(rows), 'paired_blocks': len(block_means),
        'completed_games': len(complete),
        'wins': sum(v == 1 for v in scores), 'draws': sum(v == .5 for v in scores),
        'losses': sum(v == 0 for v in scores),
        'win_rate': statistics.mean(scores),
        'win_rate_standard_error': (statistics.stdev(block_means) / math.sqrt(len(block_means))
                                    if len(block_means) > 1 else None),
        'win_rate_ci95_paired_bootstrap': [draws[49], draws[1949]],
        'mean_rank': statistics.mean(ranks) if ranks else None,
        'mean_rank_games': len(ranks),
        'mean_game_turns': statistics.mean(r['turns'] for r in complete) if complete else None,
        'mean_game_turns_games': len(complete),
        'ours_first_games': sum(r['first'] == 'ours' for r in rows),
        'reference_first_games': sum(r['first'] == 'reference' for r in rows),
        'ours_failure_games': sum(r['ours']['failure'] for r in rows),
        'reference_failure_games': sum(r['reference']['failure'] for r in rows),
        'ours_error_messages': sum(r['ours']['errors'] for r in rows),
        'reference_error_messages': sum(r['reference']['errors'] for r in rows),
        'server_logs_verified': sum(r['log_verified'] for r in rows),
        'all_reveals_ok_games': sum(r['reveals_ok'] == 2 for r in rows),
        'guess_response_ms_mean': statistics.mean(latencies) if latencies else None,
        'guess_response_ms_p95': latencies[min(len(latencies)-1, math.ceil(len(latencies)*.95)-1)] if latencies else None,
        'guess_response_ms_max': max(latencies) if latencies else None,
        'guess_responses_over_2s': sum(v > 2000 for v in latencies),
    }


async def run_game(config, output):
    number = config['game_number']
    server_logs = output / 'server-logs'
    server_logs.mkdir(exist_ok=True)
    args = SimpleNamespace(host='127.0.0.1', port=0, players=2, bots=0, bot_cmd=None,
                           guess_timeout=10, feedback_timeout=10, commit_timeout=10,
                           reveal_timeout=5, max_turns=60, max_skips=3, games=1,
                           log_dir=str(server_logs))
    referee = bc.Server(args)
    referee.say = lambda text: None
    listener = await asyncio.start_server(referee.handle_conn, args.host, 0, limit=bc.MAX_LINE)
    args.port = listener.sockets[0].getsockname()[1]
    processes, files, game_task = {}, [], None
    error = None
    started = time.perf_counter()
    env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8',
           'PYTHONDONTWRITEBYTECODE': '1'}
    try:
        with patch.object(bc.random, 'shuffle', random.Random(config['seeds']['server']).shuffle):
            game_task = asyncio.create_task(referee.run_game())
            await asyncio.sleep(0)
            for agent in config['registration_order']:
                common = ['ai', '--host', args.host, '--port', str(args.port),
                          '--name', NAMES[agent], '--team', 'TEST', '--quiet']
                if agent == 'ours':
                    command = [sys.executable, '-B', str(output / 'source/bc.py'), *common,
                               '--strategy', 'strongest', '--secret-strategy', 'random',
                               '--seed', str(config['seeds'][agent]), '--client-log-dir',
                               str(output / 'player-logs' / f'game-{number:03d}')]
                else:
                    command = [sys.executable, '-B', '-c', REFERENCE_BOOTSTRAP,
                               str(config['seeds'][agent]), str(output / 'source/reference_bc.py'), *common]
                log = (output / 'process-output' / f'game-{number:03d}-{agent}.txt').open('wb')
                files.append(log)
                processes[agent] = await asyncio.create_subprocess_exec(
                    *command, stdin=asyncio.subprocess.DEVNULL, stdout=log,
                    stderr=asyncio.subprocess.STDOUT, env=env)

                async def joined():
                    while not any(p.name == NAMES[agent] for p in referee.players.values()):
                        if processes[agent].returncode is not None:
                            raise RuntimeError(agent + ' exited before joining')
                        await asyncio.sleep(.01)
                await asyncio.wait_for(joined(), 60)
            # All protocol deadlines remain active; this is only a batch guard.
            await asyncio.wait_for(game_task, 1500)
            await asyncio.wait_for(asyncio.gather(*(p.wait() for p in processes.values())), 10)
    except Exception as exc:
        # Keep failed attempts in the denominator instead of re-running them.
        error = f'{type(exc).__name__}: {exc}'
    finally:
        listener.close()
        if game_task and not game_task.done():
            game_task.cancel()
        if game_task:
            await asyncio.gather(game_task, return_exceptions=True)
        connections = list(referee.conns)
        for connection in connections:
            connection.close()
        await asyncio.gather(*(c.writer_task for c in connections), return_exceptions=True)
        await listener.wait_closed()
        for process in processes.values():
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 3)
                except asyncio.TimeoutError:
                    process.kill()
                    await process.wait()
        for file in files:
            file.close()
        if referee.logf:
            referee.logf.close()
    path = next(server_logs.glob('*' + referee.game_id + '.jsonl'))
    logs = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    starts = [r['msg'] for r in logs if r['dir'] == 'send' and r['msg'].get('type') == 'GAME_START']
    endings = [r['msg'] for r in logs if r['dir'] == 'send' and r['msg'].get('type') == 'GAME_OVER']
    start, end = (starts[0] if starts else {}), (endings[0] if endings else {})
    ids = {agent: next((p['id'] for p in start.get('players', []) if p['name'] == name), None)
           for agent, name in NAMES.items()}
    ranking = {r['player']: r for r in end.get('ranking', [])}
    winner_count = sum(r['rank'] == 1 for r in ranking.values())
    result = {**config, 'game_id': referee.game_id, 'server_log': path.relative_to(output).as_posix(),
              'seconds': time.perf_counter() - started, 'runner_error': error,
              'completed': bool(end) and end['reason'] in ('LAST_PLAYER', 'MAX_TURNS'),
              'reason': end.get('reason'), 'turns': end.get('turns'), 'first': None,
              'log_verified': False, 'reveals_ok': 0}
    if start:
        result['first'] = next(agent for agent, pid in ids.items() if pid == start['order'][0])
    revealed = {r['msg']['player']: r['msg']['verdict'] for r in logs
                if r['dir'] == 'send' and r['msg'].get('type') == 'REVEALED'}
    result['reveals_ok'] = sum(v == 'OK' for v in revealed.values())
    for agent, pid in ids.items():
        rank = ranking.get(pid, {})
        errors = sum(r['dir'] == 'send' and r['peer'] == pid
                     and r['msg'].get('type') == 'ERROR' for r in logs)
        share, failure = win_score(rank.get('rank'), errors, rank.get('status'), pid is not None)
        if share:
            share /= winner_count
        if error or processes.get(agent) is None or processes[agent].returncode != 0:
            share, failure = 0.0, True
        turns = {r['msg']['turn_id']: r['ts'] for r in logs if r['dir'] == 'send'
                 and r['peer'] == pid and r['msg'].get('type') == 'TURN' and r['msg']['guesser'] == pid}
        timings = [(r['ts'] - turns[r['msg']['turn_id']]) * 1000 for r in logs
                   if r['dir'] == 'recv' and r['peer'] == pid and r['msg'].get('type') == 'GUESS'
                   and r['msg']['turn_id'] in turns]
        result[agent] = {'player_id': pid, 'rank': rank.get('rank'), 'status': rank.get('status'),
                         'win_share': share, 'failure': failure, 'errors': errors,
                         'exit_code': processes[agent].returncode if agent in processes else None,
                         'guess_response_ms': timings}
    try:
        result['log_check'] = verify(path)
        result['log_verified'] = True
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        result['log_check'] = str(exc)
    return result


def report(meta, stats):
    lo, hi = stats['win_rate_ci95_paired_bootstrap']
    percent = lambda x: f'{100*x:.1f}%'
    number = lambda x, digits=2: f'{x:.{digits}f}' if x is not None else '無有效樣本'
    standard_error = stats['win_rate_standard_error']
    se_text = (f'{100*standard_error:.2f} 個百分點' if standard_error is not None
               else '配對樣本不足，無法估計')
    return f'''# 最強模式 AI 對課程參考 AI：{stats['games']} 局實際 TCP 實驗

## 實驗目的與結論

本實驗以本專案的最強模式 `strongest`（多人總資訊熵 `multi_entropy`），對打課程提供的原版 `BC-ref/0.9` AI，評估雙人局表現與協定正確性。

本組 AI 在 {stats['games']} 局中取得 **{stats['wins']} 勝、{stats['draws']} 和、{stats['losses']} 負，勝率 {percent(stats['win_rate'])}**；平均名次 **{number(stats['mean_rank'])}**，平均每局 **{number(stats['mean_game_turns'])} 回合**。本組失誤局 {stats['ours_failure_games']} 局。

這份結果呈現最強模式與參考 AI 的雙人對戰表現；最強模式的選擇依據，仍是六種策略的四人／六人混合比較，見 [多人策略驗證報告](../ai-validation/REPORT.md)。

## 測試設定

| 項目 | 設定 |
| --- | --- |
| 本組 AI | `--strategy strongest --secret-strategy random` |
| 參考 AI | 使用者提供的課程原版 `bc.py`，`SOFTWARE = BC-ref/0.9`，原始檔案未修改 |
| 遊戲方式 | 兩個獨立 AI 程序，透過 `127.0.0.1` 的真實 TCP 連線加入本組伺服器；使用正式承諾、回報、揭示與結算流程 |
| 局數 | {stats['games']} 局，{stats['paired_blocks']} 組配對，每組交換先手 |
| 秘密數字 | 兩邊各自均勻隨機產生；同一配對重用各自 RNG 種子，兩邊可選到相同秘密 |
| 時限 | 猜測、回報、承諾各 10 秒；揭示 5 秒；最多 60 回合；加入上限 60 秒 |
| 先手次數 | 本組 {stats['ours_first_games']} 局；參考 AI {stats['reference_first_games']} 局 |
| 批次種子 | `{meta['seed']}`；所有逐局種子列於 `games.jsonl` 與 `metadata.json` |
| 執行環境 | {meta['platform']}；Python {meta['python']}；正式 AI 不使用 NumPy 加速 |
| 原始版本 | 本組與參考 AI 的完整來源快照及 SHA-256 列於 `source/` 與 `metadata.json` |

參考程式透過啟動包裝設定標準 `random` 種子後，以原始檔案進入 `ai` 命令；未修改策略、候選清單或通訊邏輯。承諾鹽值仍由 `secrets` 產生。伺服器洗牌重用同一配對的種子並反轉報到順序，因此每個 AI 各先手一次。AI 僅由協定取得公開資訊，不直接存取裁判內部資料。

## 統計與正確性

| 指標 | 結果 |
| --- | ---: |
| 本組勝率 | {percent(stats['win_rate'])} |
| 勝率標準誤（依配對區塊計算） | {se_text} |
| 勝率 95% 信賴區間 | {percent(lo)}–{percent(hi)} |
| 本組平均名次 | {number(stats['mean_rank'])}（{stats['mean_rank_games']} 局） |
| 平均回合數 | {number(stats['mean_game_turns'])}（{stats['mean_game_turns_games']} 局） |
| 正常結束 | {stats['completed_games']}／{stats['games']} |
| 本組／參考 AI 失誤局 | {stats['ours_failure_games']}／{stats['reference_failure_games']} |
| 本組／參考 AI 收到 ERROR | {stats['ours_error_messages']}／{stats['reference_error_messages']} |
| 雙方揭示均通過 | {stats['all_reveals_ok_games']}／{stats['games']} |
| 伺服器日誌重算通過 | {stats['server_logs_verified']}／{stats['games']} |
| 本組猜測回應平均／P95／最大時間 | {number(stats['guess_response_ms_mean'], 1)}／{number(stats['guess_response_ms_p95'], 1)}／{number(stats['guess_response_ms_max'], 1)} ms |
| 本組猜測回應超過 2 秒 | {stats['guess_responses_over_2s']} 次 |

第一名計一勝，並列第一平分；本組若未加入、收到 ERROR、棄權、失格或程序失敗，該局勝分為零，保留在總局數。平均名次以有正式名次的局數計算，平均回合數以正常結束的局數計算，樣本數如上表。

同一配對共用秘密與種子，兩局並非獨立樣本，因此標準誤以配對平均值計算，95% 區間以完整配對重抽樣 2,000 次。猜測回應時間從伺服器發送該玩家的 TURN，到接收 GUESS 計算，包含通訊及排程時間。

## 證據與重跑方式

- `results.csv`：逐局先手、結果、名次、勝分、錯誤數與日誌路徑。
- `games.jsonl`、`summary.json`：完整逐局資料與統計摘要。
- `server-logs/`：每局一份原始伺服器 JSONL 日誌。
- `player-logs/`：本組 AI 的逐局通訊日誌。
- `process-output/`：兩個 AI 程序的標準輸出及錯誤輸出。
- `source/`：實驗使用的程式快照，包含未修改的參考原型。

在專案根目錄執行（輸出目錄需尚不存在）：

```sh
python tools/benchmark_reference_ai.py --reference-bc experiments/reference-ai-100/source/reference_bc.py --games {stats['games']} --seed {meta['seed']} --output experiments/reference-ai-rerun
python tools/verify_logs.py experiments/reference-ai-100/server-logs experiments/reference-ai-100/player-logs
```

本實驗使用課程提供的本機參考 AI，並非連上官方評分伺服器，也不是跨組對玩紀錄。100 局的估計仍有抽樣誤差；本結果不保證正式評分或其他對手下會得到相同勝率。
'''


async def main(args):
    output = args.output.resolve()
    if output.exists():
        raise SystemExit('Output exists; use a fresh directory to preserve earlier results')
    plan = schedule(args.games, args.seed)
    output.mkdir(parents=True)
    (output / 'process-output').mkdir()
    source = output / 'source'
    source.mkdir()
    inputs = {'bc.py': ROOT / 'bc.py', 'bcai.py': ROOT / 'bcai.py',
              'bcadvanced.py': ROOT / 'bcadvanced.py',
              'reference_bc.py': args.reference_bc.resolve(),
              'benchmark_reference_ai.py': Path(__file__).resolve()}
    hashes = {}
    for name, path in inputs.items():
        shutil.copyfile(path, source / name)
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
    meta = {'seed': args.seed, 'games': args.games,
            'started_at_utc': datetime.now(timezone.utc).isoformat(),
            'python': platform.python_version(), 'platform': platform.platform(),
            'source_sha256': hashes, 'schedule': plan,
            'reference_description': 'User-provided unmodified BC-ref/0.9 course prototype',
            'network': 'actual loopback TCP', 'strategy': 'strongest = multi_entropy',
            'limits_seconds': {'guess': 10, 'feedback': 10, 'commit': 10, 'reveal': 5,
                              'join': 60, 'batch_game_guard': 1500}, 'max_turns': 60}
    (output / 'metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    rows = []
    with (output / 'games.jsonl').open('w', encoding='utf-8') as log:
        for config in plan:
            row = await run_game(config, output)
            rows.append(row)
            log.write(json.dumps(row, ensure_ascii=False) + '\n')
            log.flush()
            n = config['game_number']
            if n <= 2 or n % 10 == 0:
                print(f"TCP {n}/{args.games}: {row['reason']}, {row['turns']} turns; "
                      f"ours score={row['ours']['win_share']}, errors={row['ours']['errors']}", flush=True)
    stats = summarize(rows)
    (output / 'summary.json').write_text(json.dumps(stats, indent=2), encoding='utf-8')
    (output / 'REPORT.md').write_text(report(meta, stats), encoding='utf-8')
    fields = ['game', 'pair', 'first', 'ours_rank', 'reference_rank', 'ours_win_share',
              'ours_failure', 'ours_errors', 'reference_errors', 'reason', 'turns',
              'reveals_ok', 'log_verified', 'game_id', 'server_log']
    with (output / 'results.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            writer.writerow(dict(game=r['game_number'], pair=r['pair'], first=r['first'],
                ours_rank=r['ours']['rank'], reference_rank=r['reference']['rank'],
                ours_win_share=r['ours']['win_share'], ours_failure=r['ours']['failure'],
                ours_errors=r['ours']['errors'], reference_errors=r['reference']['errors'],
                **{k: r[k] for k in ('reason', 'turns', 'reveals_ok', 'log_verified', 'game_id', 'server_log')}))
    print(json.dumps(stats, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-bc', required=True, type=Path)
    parser.add_argument('--games', type=int, default=100)
    parser.add_argument('--seed', type=int, default=20261222)
    parser.add_argument('--output', type=Path, default=ROOT / 'experiments/reference-ai-100')
    options = parser.parse_args()
    if not options.reference_bc.is_file():
        parser.error('Reference source does not exist')
    asyncio.run(main(options))
