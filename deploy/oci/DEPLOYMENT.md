# 部署實測紀錄

日期：2026-11-09。VM：`129.146.192.54`。

## 目前狀態

**主機端與外網連線已完成。2026-11-09 22:58（台北時間）已通過外部 BC 握手與四人跨網對局驗證。**

- Ubuntu 24.04.4 LTS / ARM64 / Python 3.12.3。
- `riddle-tavern.service`、`riddle-tavern-firewall.service`、`riddle-tavern-storage.timer` 皆啟用，並設為開機啟動；沒有為驗證而重開整台共用 VM。
- 正式遊戲位址：`0.0.0.0:5040`；設定四位玩家，其中一位本機 AI。
- 目前未部署公開網頁或共用目錄，沒有開放 80/443/8080/8090/15040–15059。
- 部署來源 SHA-256：`350aeb25fecbaaeec02a31c91cef43fbf9a5c7671b9dd8b6e55bfdf3e9cb7cc6`（`bc.py`）。
- 主機防火牆備份及部署雜湊：`/var/lib/riddle-tavern-admin/20261109T144031Z/`。

## 已通過

1. 從使用者電腦新開 SSH 連線；金鑰登入正常，既有停用密碼設定保留。
2. VM 內正式服務完成 HELLO → WELCOME / LOBBY。
3. 正式服務對壞 JSON 回 BAD_JSON；超過 4096 bytes 回 LINE_TOO_LONG。
4. 正式服務四人 AI 對局：10 回合，以 LAST_PLAYER 結束，四人名次正常；全部 REVEALED verdict 為 OK；自動重新開放大廳，沒有重啟程序。
5. 實機執行公開 `bc_selftest.py`：48/48，包含 2–6 人各 10 局 AI 對局。JSON 證據位於本機 `test-results/oci-selftest.json`。
6. 以獨立暫時 network namespace 由非 loopback 介面測試：22/5040 可達，111/3306/8080/8090 被阻擋。測試 namespace/veth 已移除。
7. 正式服務 UID/GID 均為專用非 root 身分、有效 capabilities 為零、NoNewPrivs=1、Seccomp=2、MemoryMax=512 MiB、ProtectSystem=strict。
8. 遊戲帳號嘗試連到 `169.254.169.254:80` 被 OUTPUT 規則阻擋，沒有傳送 HTTP 請求或讀取 metadata。
9. systemd-analyze security 實測 exposure 2.8 / OK；此工具分數不代表完整安全稽核。
10. 既有 `wanyun-discord-bot` 容器維持原本的 healthy 狀態；未更動 Docker 規則。

## 外網排查與最終驗證

- 初次從使用者電腦對 `129.146.192.54:5040` 的 TCP / BC 握手逾時。主機防火牆與服務測試已通過，推測是 OCI 入口規則；當時沒有 OCI 主控台/API 管理工作階段。
- 使用者回報已在子網路 Security List 新增規則後，再次外部測試：22 可達、5040 逾時；同期於主網卡 `enp0s6` 以 tcpdump 觀察 12 秒，5040 捕獲 0 個封包。服務仍為 active/running，監聽 `0.0.0.0:5040`，重啟次數 0。封包未到主網卡，優先核對主 VNIC 私有 IP `10.0.0.197` 所在子網路及 Security List 的來源 CIDR、來源/目的埠；來源網路的出口限制尚未以另一個外部網路排除。
- 截圖確認規則為 Stateful、來源 `0.0.0.0/0`、來源埠 All、目的 TCP 5040；引導將新建的 `The-Riddle-Tavern` Security List 關聯到 VM 所在子網路，保留既有清單。使用者完成後，外部立即收到 WELCOME / LOBBY。
- 三個從使用者電腦啟動的標準 AI，與 VM 內的 AI 完成四人跨網對局：game_id `fded978b5ffd`，10 回合，LAST_PLAYER；三個外部客戶端都收到相同 GAME_OVER、全部四次 REVEALED 均 OK，沒有 ERROR、FORFEIT 或 DQ。證據：本機 `test-results/oci-external-game.json`。
- 外部端口檢查：22/5040 可達；111/3306/8080/8090/11434/18789 均不可達。證據：本機 `test-results/oci-external-ports.json`。此項僅涵蓋列出的埠，不是全埠掃描。
- 對局後正式服務自動重新開放大廳；NRestarts=0、記憶體約 30 MiB，防火牆和儲存保護保持 active，既有 Discord 容器仍為 healthy。

## 後續範圍

- 公開網頁、雲端開房及共用目錄已於同日完成，見 [網站部署紀錄](WEBSITE.md)；本文件保留第一階段的驗證過程。
- 這次是本組跨網連線驗證；課程要求的實際跨組互通與助教外部連通測試仍需依時程另行完成。
