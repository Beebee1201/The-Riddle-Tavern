# Oracle Cloud：BC 遊戲伺服器與公開網站

標準 BC/1.0 TCP 伺服器與公開網站都已部署。玩家可以直接開啟 **https://riddle-tavern.duckdns.org**，或從自己的標準客戶端連入 TCP 5040。網站開的房間另使用 15040–15043。網站設定與最新實測見 [WEBSITE.md](WEBSITE.md)，最初的 TCP 驗證見 [DEPLOYMENT.md](DEPLOYMENT.md)。

## 主機與入口

- VM：`129.146.192.54`，Ubuntu 24.04 ARM64，Python 3.12。
- 遊戲：TCP `5040`，四個座位，其中一位為伺服器啟動的 AI；另三位加入後自動開始。
- SSH：TCP `22`，沿用既有金鑰登入與停用密碼設定，主機端另限制每個來源的建立連線頻率。
- 管理介面 `8080`、目錄 `8090`、資料庫 `3306`、RPC `111` 均不新增外網放行規則。
- 網站另使用 TCP `80`（憑證驗證與轉址）、`443`（HTTPS/WSS）與 `15040–15043`（四桌遊戲）；沒有開放整段 15040–15059。

OCI 的 NSG 和 Security List 是主機防火牆之外的另一層，兩邊都必須放行。請在這台 VM 的 VNIC 所屬 NSG，或子網路的 Security List 新增一條：

| 欄位 | 值 |
| --- | --- |
| Direction | Ingress |
| Stateless | 不勾選（Stateful） |
| Source Type / CIDR | CIDR / `0.0.0.0/0` |
| IP Protocol | TCP |
| Source Port Range | All |
| Destination Port Range | **僅 `5040`** |
| Description | BC/1.0 course game |

不需要開放全部 TCP/UDP，也不需要為回應流量新增對稱的入站埠。只有在有固定管理來源、且確定保有主控台救援方式時，才另外將 SSH 的雲端來源 CIDR 限縮到該來源；目前沒有擅自將管理入口綁死在一次連線的動態 IP。

參考：[OCI 安全規則](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/securityrules.htm)、[OCI 公開 IP 與必要路由](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingpublicIPs.htm)。

## 玩家連線

本機網頁介面選「直接連線」，主機填 `129.146.192.54`、埠號填 `5040`。這個獨立的課程房間不會自動出現在本機列表；公開網站建立的房間則有自己的共用列表、造型與走動同步。

其他組可直接使用標準命令列客戶端，不需要我們的網頁：

```sh
python bc.py client --host 129.146.192.54 --port 5040 --name G07-小明 --team G07
python bc.py ai --host 129.146.192.54 --port 5040 --name G07-AI --team G07
```

將 `G07` 換成實際組別。可先在自己的 Windows 電腦檢查連通性：

```powershell
Test-NetConnection 129.146.192.54 -Port 5040
```

## 已部署的防護

- `riddle-tavern` 是沒有登入 shell 的系統帳號。程式及服務設定由 root 擁有；遊戲帳號不能改寫程式，也沒有 Linux capabilities。
- systemd 啟用檔案系統唯讀、隔離家目錄與暫存目錄、禁止提權，限制可用位址類型；詳見隨附的 service。
- 記憶體上限 512 MiB、CPU 上限約一個邏輯核心、32 個 tasks、256 個檔案描述符；當機重啟有頻率上限。
- IPv4/IPv6 INPUT 都經過獨立規則鏈。保留 loopback、已建立連線、必要 ICMP/DHCP；基礎規則放行 22 和 5040，網站另以獨立規則鏈放行 80、443 與 15040–15043。8088/8091 維持僅本機可達。
- 5040 每來源同時連線上限 32、IPv4 全域上限 192，每來源新連線約每秒 2 次、burst 60。這是多名玩家共用 NAT 時的保守設定。
- 遊戲帳號不能主動連出網際網路、其他本機服務或雲端 metadata；允許遊戲回應及 AI 連回本機 5040。
- 不清空系統原有規則、不修改 Docker FORWARD 鏈，不停止既有容器或 RPC 服務。主機 INPUT 規則不代表未來 Docker 發布的新埠也受相同限制；新增容器公開入口時需另行檢查 Docker 和 OCI 規則。
- 遊戲日誌仍為原始 JSONL，每局一檔，權限 640；單檔上限 16 MiB。每分鐘檢查日誌總量，達 512 MiB 或磁碟剩餘小於 1 GiB 時停止遊戲服務，保留證據，等待管理員封存後重啟。

BC/1.0 的遊戲埠保留課程要求的明文 TCP；不把它改成僅瀏覽器能用的 WebSocket 或要求 TLS 的入口。未修改老師指定的訊息格式。systemd 設定參考：[systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec)。

## 日常管理

登入 VM 後：

```sh
sudo systemctl status riddle-tavern --no-pager
sudo journalctl -u riddle-tavern -n 80 --no-pager
sudo systemctl restart riddle-tavern
```

人數與 AI 數設定在 `/etc/riddle-tavern/server.conf`，修改後重啟遊戲服務才會生效。重啟會中斷目前對局，請在無人使用時執行。每局結束後伺服器自動重新開放大廳。

| 位置 | 用途 |
| --- | --- |
| `/opt/riddle-tavern/bc.py` | 與專案一致的遊戲核心 |
| `/etc/riddle-tavern/server.conf` | 人數與 AI 數 |
| `/var/log/riddle-tavern/` | 正式對局日誌 |
| `/var/lib/riddle-tavern-admin/` | root 專用防火牆備份、部署雜湊 |
| `/usr/local/sbin/riddle-tavern-firewall.py` | 本次的獨立規則鏈管理工具 |

檢查防火牆與儲存保護：

```sh
sudo python3 -I /usr/local/sbin/riddle-tavern-firewall.py status
systemctl status riddle-tavern-firewall riddle-tavern-storage.timer --no-pager
```

停止遊戲時保留防火牆：

```sh
sudo systemctl stop riddle-tavern riddle-tavern-storage.timer
```

## 初次安裝與回復方式

`install.py` 只接受明確列出的封裝檔案，建立帳號、安裝唯讀程式、備份當時的 IPv4/IPv6 規則，並驗證 systemd units。既有 `/opt/riddle-tavern/bc.py` 存在時會拒絕直接覆蓋；更新前應先比較差異並保留舊版。

本次套用防火牆前，先以 `systemd-run --on-active=5m` 安排只移除本次規則鏈的回復工作。新開的 SSH 連線及既有容器驗證成功後，才取消回復計時並啟用開機服務。沒有整份還原 iptables，以免覆蓋期間 Docker 或其他管理程序新增的規則。

若需在主控台救援時撤回本次防火牆：先停遊戲服務，再停用 `riddle-tavern-firewall.service`，最後以 root 執行 `riddle-tavern-firewall.py remove`。此操作會回到部署前主機 INPUT 較寬鬆的狀態，應先確認 OCI 入口規則仍只開必要埠。平常停遊戲不需要移除防火牆。

SSH 私鑰留在使用者指定的本機資料夾，沒有上傳 VM 或加入專案。封裝不含 `.venv`、日誌、瀏覽器個資或任何金鑰。
