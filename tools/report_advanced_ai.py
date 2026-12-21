"""Audit both paired batches and generate the human-readable experiment report."""
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bc
from tools.benchmark_advanced_ai import VARIANTS,summary


def load_and_audit(folder,prefix):
    data=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
    for name,digest in data['meta']['source_sha256'].items():
        # Historical experiments bind to the source used then, while current
        # runtime code may receive protocol fixes without changing the results.
        source=folder/'source'/name
        if not source.exists():
            source=ROOT/name
        assert hashlib.sha256(source.read_bytes()).hexdigest()==digest,('Source changed',name)
    games=[];cases=defaultdict(dict);feedbacks=0;wins=Counter();counts=Counter()
    for line in (folder/'games.jsonl').read_text().splitlines():
        game=json.loads(line);n=game['players'];alive=list(range(n));last=-1;out={}
        for turn,row in enumerate(game['trace'],1):
            actor=next(p%n for p in range(last+1,last+n+1) if p%n in alive)
            assert row['turn']==turn and row['guesser']==actor;last=actor
            assert bc.valid_number(row['guess'])
            results=[[p,*bc.score(row['guess'],game['secrets'][p])] for p in alive if p!=actor]
            assert row['results']==results
            removed=[p for p,a,b in results if (a,b)==(4,0)]
            assert row['eliminated']==removed
            out.update({p:turn for p in removed});alive=[p for p in alive if p not in removed]
            feedbacks+=len(results)
        assert game['turns']==len(game['trace'])<=60
        assert game['reason']=='LAST_PLAYER' and len(alive)==1
        focal=game['focal']
        rank=1 if focal in alive else 1+len(alive)+sum(t>out[focal] for t in out.values())
        assert rank==game['rank']
        assert game['win_share']==int(rank==1)
        cases[game['block'],focal][game['variant']]=game
        key=n,game['variant'];counts[key]+=1;wins[key]+=game['win_share']
        game['block']=prefix+':'+game['block']
        games.append(game)
    for case in cases.values():
        assert set(case)==set(VARIANTS)
        c=case['control'];focal=c['focal']
        assert c['secrets']==case['model_only']['secrets']==case['rollout_uniform']['secrets']
        assert case['secret_only']['secrets']==case['combined']['secrets']
        for g in case.values():
            assert all(g['secrets'][p]==c['secrets'][p] for p in range(g['players']) if p!=focal)
    for r in data['results']:
        key=r['players'],r['variant']
        assert counts[key]==r['games']
        assert abs(wins[key]/counts[key]-r['win_rate'])<1e-12
    assert len(games)==data['meta']['games']
    return games,feedbacks


def main():
    folder=ROOT/'experiments/secret-model'
    first,n1=load_and_audit(folder/'ablation','A')
    second,n2=load_and_audit(folder/'holdout','B')
    rows=summary(first+second)
    output={'games':len(first)+len(second),'feedbacks_recalculated':n1+n2,'all_traces_and_summaries_match':True,
        'paired_secrets_match':True,'results':rows,
        'input_sha256':{str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [folder/'ablation/games.jsonl',folder/'holdout/games.jsonl']}}
    (folder/'combined-results.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    secret=json.loads((folder/'secret-results.json').read_text(encoding='utf-8'))
    tcp=json.loads((folder/'tcp/results.json').read_text())
    labels={'control':'多人資訊熵＋隨機秘密（對照）','secret_only':'只加入難猜秘密',
        'rollout_uniform':'輪轉預測、對手風格等權','model_only':'觀察對手模型、隨機秘密',
        'combined':'難猜秘密＋觀察對手模型'}
    index={(r['players'],r['variant']):r for r in rows}
    lines=['# 秘密數字與對手模型實驗（2026-11-10）','',
        '此實驗使用六種本機策略作為對手，並非老師參考 AI 或跨組大賽成績。', '',
        '## 規範與策略範圍','',
        '規範 §5.5 要求 AI 全自動運作；四位秘密由程式設定。文件未要求秘密均勻隨機。鹽值仍用 secrets.token_hex(16)，承諾後不得更換秘密。',
        '數字在重新命名下對稱；此研究找的是特定策略實作的偏差，不宣稱存在普遍最難猜的固定數字。','',
        '## 1. 尋找各策略的觀測最壞情況','',
        '對每種策略以 24 個訓練種子、24 個未用於選池的驗證種子，建立完整猜測樹；每棵樹覆蓋全部 5,040 個秘密。共等價 1,451,520 次單目標解題。保留分支 RNG 狀態，與逐一重播每個秘密一致。',
        '這是有限隨機種子的觀測最壞情況，不是對所有隨機序列的數學上界。樹的目標是解出單一秘密，不代表多人局可存活相同回合數。','',
        '| 猜數策略 | 驗證最慢猜測次數 | 均勻秘密平均 | 難猜混合秘密平均 | 增加猜測次數 | 重新命名後增加 |',
        '| --- | ---: | ---: | ---: | ---: | ---: |']
    for r in secret['results']:
        lines.append(f"| {r['strategy']} | {r['worst_observed_guesses']} | {r['uniform_guesses_mean']:.3f} | {r['robust_guesses_mean']:.3f} | +{r['gain_mean']:.3f} | {r['renamed_gain_mean']:+.3f} |")
    lines += ['',
        '先以每個秘密在六個家族中的最低平均猜測次數＋0.15×家族平均評分，選前 20%（1,008 個）為候選池，再以 50% 均勻秘密＋50% 候選池抽選。不是每局使用同一個答案，也未用驗證資料選池。',
        '對固定數字標籤的實作，效果約多 0.10～0.15 次；對手私下隨機重新命名數字後，各家族改善區間均涵蓋 0，優勢大致消失。這是可被反制的實作偏差。', '',
        '## 2. 觀察對手演算法與處理平手','',
        '只讀公開的喊數、回報、輪轉與候選集合，為每位對手維護六個策略家族＋未知家族的軟權重。以公開喊數在抽樣選項中的相對評分更新；權重是啟發式分數，沒有宣稱為校準過的貝氏機率。',
        '不以對手名稱、software、實驗標籤、隨機種子或未揭示答案作輸入。模型也不把自己的真實答案寫入公開候選集合；自己的答案僅用於評估被淘汰風險。',
        '大候選集合仍使用原多人總資訊熵。接近終局時，資訊量與預期淘汰數相同的選項最多取四個，抽六個可能世界，依對手家族權重模擬直到自己下一次輪轉，選較能存活的喊數。未知風格保留隨機模型，所有權重有下限。',
        '只在每人候選不超過 32、全場總候選不超過 96 時前瞻，正式程式使用約 1 秒的軟計算預算；每個世界必須完整比較所有選項才計分。尚無足夠觀察時不假裝知道對手亂數。','',
        '## 3. 分項對照與第二批獨立種子','',
        '兩批均未調參：種子 603012、604113，各 5,300 局，合計 10,600 局。每個場景以相同對手、相同對手秘密、相同座位、相同策略抽樣種子，成對測五個版本。改變自己的設密碼策略時允許自己的秘密改變；只改猜數策略時秘密完全相同。',
        '每個版本雙人出場 600 局、四人 800 局、六人 720 局。雙人含六種對手；四人涵蓋六家族取三的全部 20 種對手組合；六人涵蓋六取五的全部六種組合。各區塊輪換我們的座位。','',
        '| 版本 | 雙人勝率 | 四人勝率 | 六人勝率 |', '| --- | ---: | ---: | ---: |']
    for variant in VARIANTS:
        lines.append('| '+labels[variant]+' | '+' | '.join(f"{index[n,variant]['win_rate']:.2%}" for n in [2,4,6])+' |')
    lines += ['', '完整組合相對對照的勝率差（整個配對區塊 bootstrap 2,000 次，95% 區間）：','',
        '| 人數 | 差異（百分點） | 95% 區間（百分點） |','| --- | ---: | ---: |']
    for n in [2,4,6]:
        r=index[n,'combined'];lo,hi=r['paired_gain_ci95']
        lines.append(f"| {n} | {r['paired_gain_vs_control']*100:+.2f} | {lo*100:+.2f}～{hi*100:+.2f} |")
    lines += ['',
        '未做多重比較校正，應視為探索性證據。此批對照是多人資訊熵而非原版 Most-parts，對手組合及抽樣配置也與上一批 11,000 局不同，不能直接拿兩份報告的總勝率相減。',
        '模型單獨是否有效，應與「輪轉預測、對手風格等權」比較，而非只看完整組合。幾種熵相關策略的行為很接近，風格識別仍不可靠；不能將完整組合的改善全部歸因於猜中對手演算法。','',
        '## 4. 實際 TCP、紀錄與重現','',
        f"新增策略另跑 9 局實際 TCP（雙人、四人、六人各三局），全部逐回合與同條件模擬一致，無協定錯誤，全部揭示 OK。純 Python 選數最慢約 {max(r['max_ms'] for r in tcp['runtime_timing'].values()):.0f} ms；樣本小，不能保證所有機器的最壞耗時。",
        f"另重播 {output['games']:,} 局、重算 {output['feedbacks_recalculated']:,} 筆 A/B、輪轉和名次，確認配對秘密與彙總統計一致。",
        '沒有更新線上 VM、沒有換預設；預設仍是 baseline＋random。', '',
        '```sh',
        'python tools/train_secret_policy.py',
        'python tools/benchmark_advanced_ai.py',
        'python tools/benchmark_advanced_ai.py --output experiments/secret-model/holdout --seed 604113',
        'python tools/verify_advanced_ai_tcp.py',
        'python tools/report_advanced_ai.py',
        'python bc.py ai --host HOST --name G07-AI --strategy lookahead --secret-strategy robust',
        '```','',
        '秘密分析矩陣見 `depths.npz`；各家族難猜範例與區間見 `secret-results.json`；兩批逐局紀錄位於 `ablation/`、`holdout/`；整合結果與稽核見 `combined-results.json`；TCP 原始伺服器日誌見 `tcp/logs/`。','']
    (folder/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({'games':output['games'],'feedbacks':output['feedbacks_recalculated'],'rows':rows},indent=2))


if __name__=='__main__':main()
