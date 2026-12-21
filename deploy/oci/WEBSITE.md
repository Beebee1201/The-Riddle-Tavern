# 公開網站部署紀錄

部署日期：2026-11-09（台北時間）。

正式入口：**https://riddle-tavern.duckdns.org**。

## 玩家與跨組連線

玩家直接開網頁，設定名字與角色後即可開房，朋友從同一個網站的列表加入。不需要在玩家電腦安裝 Python 或設定家用路由器。

房間由 Oracle VM 建立，對外主機名稱為 `riddle-tavern.duckdns.org`，每桌分配 TCP `15040` 至 `15043` 其中一個埠號。一般 BC/1.0 客戶端可直接加入同一房間，例如：

```sh
python bc.py client --host riddle-tavern.duckdns.org --port 15040 --name G07-小明 --team G07
```

請使用該房間實際公布的埠號。網站每回合仍以標準 BC/1.0 格式與裁判溝通，沒有把遊戲協定改成僅網頁能用的格式。原本獨立的課程四人房 `129.146.192.54:5040` 繼續運作。

公開網站的「直接連線」只允許本站的受管房間與 5040，不提供任意主機/埠轉送。要加入其他組的伺服器，可使用保留的本機 `client`、`ai` 或 `ui`；這三種課程角色仍可各自啟動。

## 架構與安全邊界

```text
瀏覽器 ── HTTPS/WSS:443 ── Nginx ── 127.0.0.1:8088 網站橋接
                                              │
                                              ├─ 127.0.0.1:8091 內部目錄/造型/走動
                                              └─ BC TCP 房間 15040–15043
其他組 client/ai ────────── 原始 BC/1.0 TCP ──────────────┘
```

- 新增 `bc.py web` 公開模式；原本 `ui` 的 loopback 與 Origin 保護不變，沒有直接把本機管理程式公開。
- 每個 WebSocket 是獨立玩家；每桌有自己的裁判與房主物件。只能控制自己建立的房間，其他玩家不能透過傳 room_id 取得管理權。
- 僅伺服器決定房間地址與埠號。訪客不能修改共用目錄、選擇管理埠、連到 metadata、資料庫或其他內部目標。
- 簽章、到期的 HttpOnly / Secure / SameSite=Strict Cookie，加上精確 Host / Origin 檢查；網站沒有帳號系統，遊戲名稱仍依課程協定由玩家自行填寫。
- 上限四桌、每桌 2–6 人、最多三位 AI；每分鐘每個來源最多開三次房，最多 48 個網頁連線、每來源最多 24 個。WebSocket 訊息有大小、佇列、頻率和慢速傳送限制。
- 等候超過十分鐘、使用超過兩小時、對局完成或房主分頁斷線後回收房間。瀏覽器重新整理不提供斷線續局。
- `riddle-web` 無登入 shell、無 capabilities、不可提權。程式、虛擬環境與 Nginx 設定由 root 擁有，遊戲日誌另放在可寫的受限目錄。
- systemd：MemoryMax=512 MiB、CPUQuota=100%、TasksMax=64、LimitNOFILE=512、單一日誌 16 MiB 上限；每分鐘檢查總日誌 512 MiB 和剩餘磁碟至少 1 GiB。
- 不保存網頁玩家的 client log，避免額外把尚未揭示的秘密寫入磁碟；正式裁判 JSONL 日誌依課程規定保留，只有揭示時才包含秘密。
- 網站帳號的 OUTPUT 只允許已建立連線回應及必要的 loopback BC/目錄埠。metadata `169.254.169.254:80` 與本機模型 `127.0.0.1:11434` 的連線阻擋已實測。
- Nginx 提供 HTTP→HTTPS、TLS 1.2/1.3、HSTS、CSP、禁止嵌入、請求限流及 WebSocket 連線數限制。沒有新增第三方分析或外部字體載入。
- 新增網站 INPUT 規則鏈只放行 80/443/15040–15043，其他封包回到既有的封鎖規則；沒有修改 Docker FORWARD。

## HTTPS 與外網規則

使用者已在實際關聯子網路的 `The-Riddle-Tavern` Security List 新增 Stateful TCP 80、443、15040–15043；來源 `0.0.0.0/0`、來源埠 All，並保留原本 SSH / 5040。

Nginx 憑證由 Ubuntu 套件版 Certbot 管理，正式憑證目前到期日為 2027-02-07。`certbot.timer` 每日執行續期檢查，deploy hook 先 `nginx -t`，成功才 reload。已通過 `certbot renew --dry-run --run-deploy-hooks`。HTTP 80 的 ACME 路徑需保留，不能只為了 HTTPS 而關閉它。

網域須持續指向 `129.146.192.54`。這次沒有取得或保存 DuckDNS token，也沒有變更 DNS。

## 實際驗證

- 本機 Windows 與 VM ARM64 Linux：各 20/20 項測試通過。包含錯誤 Origin/Host/Cookie、房主權限、兩桌互不影響、私有目標阻擋、共用造型/位置、一般 TCP 加入及完整 AI 對局。
- Node 的 JS 語法與走路尋路測試通過。
- 正式 HTTPS 瀏覽器：兩名旅人從列表入座，走動後兩個畫面的座標一致，乾杯泡泡與聊天正常，兩分頁 console error/warn 均為空。
- 正式網站混合對局：2026-11-09 23:29，兩名 HTTPS/WSS 玩家＋一名外部原始 TCP AI＋一名 VM AI，同局 `2fdff53edbc6`，10 回合，以 LAST_PLAYER 正常結束；全部揭示 OK，沒有 FORFEIT/DQ。
- 外部確認 22/80/443/5040 可達；111/3306/8080/8088/8090/8091/11434/18789 不可達。15041 已在混合對局實際完成 BC 連線；沒有對未列出的埠做完整掃描。
- 憑證公信鏈與 HTTPS 標頭通過檢查，續期演練成功。
- 正式網站 NRestarts=0，記憶體約 31 MiB。原本 5040 服務、網站/儲存/防火牆 guards 與 certbot.timer 均 active；原有 Discord 容器維持 healthy。
- 驗證用房間與第二分頁已清除，正式服務持續運作。

本機證據（`test-results/` 不加入 Git）：`oci-website-game.json`、`oci-website-security.json`、`oci-website-tests.txt`、`website-online-room.png`、`website-online-preview.png`。

## 部署位置與管理

| 位置 | 用途 |
| --- | --- |
| `/opt/riddle-tavern-web/releases/42739277dc338030/` | 本次唯讀版本 |
| `/opt/riddle-tavern-web/current` | 啟用版本的 symlink |
| `/opt/riddle-tavern-web/venv` | 網站專用 Python 依賴（aiohttp 3.14.5） |
| `/var/log/riddle-tavern-web/rooms/` | 每局裁判日誌 |
| `/etc/nginx/sites-available/riddle-tavern` | HTTPS/WS 代理設定 |
| `/usr/local/sbin/riddle-tavern-web-firewall.py` | 網站新增的雙協定防火牆鏈 |
| `/var/lib/riddle-tavern-admin/web-20261109T152000Z/` | 部署前防火牆、Nginx 備份與版本雜湊 |

封裝 SHA-256：`42739277dc33803080fa28ca27c1acd36a96027fb12315ba3873a10086c14ed1`。封裝僅含白名單程式、素材、授權和測試，不含金鑰、既有日誌、Git 資料或 venv。

檢查狀態：

```sh
sudo systemctl status riddle-tavern-web nginx --no-pager
sudo journalctl -u riddle-tavern-web -n 80 --no-pager
systemctl list-timers certbot.timer riddle-tavern-web-storage.timer
```

修改網站後應建立新版本目錄，先安裝依賴並測試，再切換 `current` 並重啟網站；重啟會中斷網站開的對局，不影響分開運行的 5040 服務。不要讓網站帳號直接寫入正式程式。

停止網站時，停止 `riddle-tavern-web.service` 即可，保留主機防火牆。憑證或 Nginx 設定更新須先 `nginx -t`；可透過上述備份和舊版 symlink 回復，避免直接清空整機規則。

公開網站未提供帳號、房主斷線接手或跨局保留座位。課程正式的跨組互通和助教外部測試仍需照規範另行完成；本次混合測試由我們控制的客戶端執行，不宣稱已和其他組完成對玩。

## 品牌靜態更新（2026-11-09）

左上標題統一為 `the-riddle-tavern`，搭配「謎數酒館｜以數為謎，以友為伴」。首頁主標為「四個數字，一桌好對手」，並統一桌名、頁尾、頁籤及素材資訊頁。新增原創像素木製吊牌 SVG，同時作為網站 favicon。

這次僅更新六個靜態檔案，沒有重啟服務或切換版本目錄，以保留進行中的房間。正式版本目錄仍為 `42739277dc338030`，其靜態檔案已套用此補丁，不能再視為與原始封裝完全相同。更新前逐檔比對原始 SHA-256，備份後原子替換，入口 HTML 最後發布；服務 MainPID 維持 `3859407`，NRestarts 為 0。

- 備份、前後檔案雜湊與結果：`/var/lib/riddle-tavern-admin/branding-20261109T155521Z/`。
- 品牌補丁封裝 SHA-256：`84b1ac867b283fc020eb5f71a431c78a2bf23826952daf663ab45d7b4ecf9f1a`。
- 素材頁文字對比度修正：備份位於 `/var/lib/riddle-tavern-admin/branding-20261109T155712Z/`，修正包 SHA-256 為 `c4774530c3daf841c4b11f335341c55db81c3aee6eeff3b92409656e07bbd126`。只改變 `web/brand.css`，服務 PID 與重啟次數維持不變。
- 更新檔案：`web/index.html`、`web/app.js`、`web/credits.html`、`web/favicon.svg`、`web/brand.css`、`web/assets/riddle-tavern-mark.svg`。
- 驗證：JS 語法、SVG XML 解析、正式 HTTPS 桌面及窄螢幕畫面、雲端連線狀態；瀏覽器 console 無 error/warn。截圖：`test-results/branding/website-branding.png`。

後續完整發版應包含這些品牌檔案，繼續使用新版本目錄與既有部署流程。回復此補丁時，以備份的原檔替換；兩個新增檔案可保留或移走，舊版入口不會引用它們。
