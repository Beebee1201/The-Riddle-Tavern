# 期末專題繳交說明

## README 與小組資料

ZIP 根目錄的 README.md 直接取自 GitHub 專案根目錄同一檔案，不另外產生簡版。成員為 B1329054 陳立峰、B1329008 張智翔，分工欄依組員要求留白。繳交前請填實際分工與正式組別代碼，再重建 ZIP；不要直接修改壓縮檔內的第二份 README。

## 封裝與驗證

```sh
python tools/package_submission.py
```

預設輸出 `dist/the-riddle-tavern-submission.zip`，也可用 `--output` 指定位置。來源白名單包含根程式、必要資料、bcweb、web、素材授權、測試、明確列出的工具、部署範例及實驗摘要。封裝保留原始 README bytes，重新開 ZIP 比對內容及每一檔的 SHA-256；清單存於 SUBMISSION_CONTENTS.json。

在新的解壓縮目錄，依根 README 建立 venv，執行 `pip install -r requirements.txt`。確認 `python bc.py server --help`、`client --help`、`ai --help` 能啟動，再用 `python bc.py server --players 2 --bots 2 --log-dir logs` 進行全自動一局。需要圖形操作時使用 `python bc.py ui --no-browser`，自行開啟 localhost:8080。NumPy 僅供選用的大量實驗，並非 server/client/ai 的執行依賴。

## 沒有放進程式 ZIP 的資料

- `.git`、`.venv`、`.env`、SSH／TLS 金鑰與憑證、私人工作目錄及期中講稿。
- `logs/`、`client-logs/`、`bot-logs/`、`test-results/` 的執行日誌和審核備份。
- 大型實驗原始 `games.jsonl`、`score-matrix.npy`、`depths.npz`，以及實驗過程的逐局 TCP 日誌。程式 ZIP 只附明確列出的報告、summary/results JSON，故報告中提到的完整原始證據可能不在這份 ZIP。

如老師要求完整測試證據，請另行整理實際自測輸出、參考伺服器與跨組對局日誌，以及實驗資料作為證據附件；先檢查是否含不必要個人資訊。它們不是執行遊戲所需的程式資產，不要把 SSH 私鑰混進證據包。

## 重新產生實驗資料

在實驗用環境安裝 `requirements-benchmark.txt`，依 `experiments/AI.md` 及各 REPORT.md 中的命令重跑。工具會依需要建立被 Git 忽略的 score matrix。摘要內 SHA-256 指向當時的原始程式版本；整合更新後的程式與歷史版本不同，重新跑出的資料要另存新目錄並記錄版本，不可偽裝成舊結果。

`tools/audit_ai_results.py` 需完整 games.jsonl 與對應來源快照；`tools/report_advanced_ai.py` 需兩批完整逐局資料及 TCP 結果。封裝版若只附摘要，不能直接對缺漏的原始證據執行這兩項稽核；應使用原始完整實驗資料目錄，或先按報告重新產生資料。

## 評分項目對照

| 評分面向 | 對應內容 |
| --- | --- |
| README 說明 | 根 README 的成員表、安裝與六個入口、架構、演算法、限制、來源與工具聲明 |
| 程式註解 | 核心協定不變量、非同步清理、公開資料與私有秘密邊界、AI 評分公式和抽樣、介面狀態／角色同步 |
| 正確性 | 老師自測、專案單元／整合測試、日誌重算、實際 TCP 對照；正式跨組與隱藏案例須另外驗證 |
| 程式技巧 | asyncio、多連線佇列、狀態機、WebSocket/TCP 橋接、候選集合與資訊量評分、分層模組、可重現實驗 |

README 不取代老師要求的完整設計報告、分工確認與實際對玩證據。封裝工具不會自動 commit、push、部署 VM 或提交作業。
