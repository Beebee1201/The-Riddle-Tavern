# 上游整合與期末繳交驗證

日期：2026-12-21（台北時間）。上游版本：`2ec58373ed87278865f9af8321ecb8587ae6ef49`，包含 `d5ef5bd` 與 `2ec5837`。以共同基底 `810da66` 整合，保留本地未提交功能。

## 修正與保留

- 修正測試清理順序，先關閉既有 TCP 連線，最後等待 listener 關閉，消除 Python 3.12.14 的等待卡死。
- 日誌檢查改為追蹤同區間的待判定操作，容許 CHAT／PING／PONG 穿插；依欄位、回合、身分與階段區分錯誤，不任意吞掉有效 GUESS。協定沒有 request_id，無法唯一對應時保留紀錄，由後續公告一致性檢查明確拒絕。
- 整合上游特殊 JSON、長度、PING/PONG、版本、致命錯誤及日誌保存改進。
- 保留 `web`、CloudHub、受管房間、房主權限、位址限制、公開玩家與機器人停用額外玩家日誌、走動、換裝、品牌與進階 AI。沒有變更 BC/1.0 的共同訊息格式或必要命令預設值。
- 新增精準註解說明串流、清理順序、回報關聯與移動驗證不變量；沒有以大量重述語法的註解代替架構說明。
- 根 README 填入 B1329054 陳立峰、B1329008 張智翔，分工依要求留白。正式組別代碼尚未指定，命令內 G07 仍為範例。

## 本次驗證

| 項目 | 結果 |
| --- | --- |
| 開發目錄完整 Python 測試 | 65 項，63 通過、2 項選用 NumPy 測試略過 |
| 含 NumPy 的實驗環境另跑策略測試 | 5/5 與 6/6 通過，包含前述兩項加速／策略樹對照 |
| 老師未修改的 bc_selftest.py | 48/48，0 失敗 |
| 新版日誌驗證器重算完成自測對局 | 58/58 份完整伺服器日誌通過 |
| 全新 ZIP 解壓＋全新 venv | 僅安裝 requirements.txt 成功，六入口 help 均成功 |
| 解壓副本完整 Python 測試 | 65 項，63 通過、2 項選用 NumPy 測試略過 |
| 解壓副本全 AI 對戰 | 兩位內建 AI 正常 LAST_PLAYER 結束，全部揭示 OK |
| 進階 AI 實際 TCP 對照 | 9/9 局逐回合與模擬一致，0 ERROR，全部揭示 OK |
| JavaScript | app.js 語法、走動路徑測試通過 |
| 瀏覽器操作 | 從乾淨解壓副本驗證角色設定、等候走動、提早開始、承諾、回報與猜測後表單切換，console 無 error/warn |
| 歷史 AI 資料保留 | 11,000 局與 10,600 局稽核通過，舊資料與來源快照維持一致 |
| Python 3.10 語法 | runtime／工具／測試以 3.10 grammar 解析通過 |

實際執行平台為 Windows、Python 3.12.14、aiohttp 3.14.5；選用實驗環境為 NumPy 2.3.5。語法相容檢查不等於已在 Python 3.10、Linux 或 macOS 實際執行。老師隱藏測試、正式參考伺服器、真正跨組對局及助教外網測試仍需依課程完成，不能以本次本機結果替代。

本次原始輸出與備份保存於 `test-results/integration-84540828/`，包含 `unit.txt`、`teacher-selftest.json`、`teacher-selftest.txt`、`teacher-protocol-logs/`、`clean-unit.txt`、`clean-smoke.json`、`log-verifier-results.json`、`advanced-tcp/` 及網頁截圖。該目錄不加入程式 ZIP；繳交完整證據時另附。

## 繳交包與版本範圍

`python tools/package_submission.py` 產生 `dist/the-riddle-tavern-submission.zip`。根目錄直接包含 README.md、bc.py、requirements.txt；README 逐 byte 複製，SUBMISSION_CONTENTS.json 記錄 SHA-256。排除金鑰、憑證、虛擬環境、Git、執行日誌、私人講稿與大型實驗原始資料，另附報告及摘要。詳細範圍見 [FINAL_SUBMISSION.md](FINAL_SUBMISSION.md)。

本次只整合本地原始碼與繳交檔，沒有 push GitHub、沒有部署或重啟 Oracle VM。若要更新既有執行中的本機程式，需先正常關閉自己主持的房間，再重新啟動 Python；只重新整理網頁不會重載已匯入的 Python 模組。
