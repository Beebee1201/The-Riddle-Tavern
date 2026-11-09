# 猜數酒館 — BC CLUB

Python 3.10+ 的 BC/1.0 多人猜數字遊戲，加上本機網頁介面、房間目錄和 LPC 像素角色換裝。

正式介面採用像素酒館主題：木製佈告欄、爐火 Banner、羊皮紙面板與俐方體 11 號繁體中文字體。字體已隨專案保存，不依賴外部 CDN。舊的三種風格 Demo 仍可由 `pixel-demo.bat` 開啟。

## 快速啟動

Windows：雙擊 `start.bat`。第一次會建立專案自己的 `.venv` 並安裝 `requirements.txt`，需要網路；之後網頁介面與角色素材可離線使用。

也可以自行執行：

```powershell
cd D:\網應專
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe bc.py ui
```

macOS / Linux：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python bc.py ui
```

介面預設在 http://127.0.0.1:8080 。若埠號已被使用，執行 `python bc.py ui --port 8081`。瀏覽器通常會自動開啟；用 `--no-browser` 可取消自動開啟。本機操作服務僅監聽 loopback，請勿將它當作公網網站公開。

1. 點「編輯角色與名字」，設定玩家名稱與組別；使用「身形與臉型、髮型、服飾、配件」四個分頁換裝。
2. 點「和 AI 練一局」即可開啟兩人局並自動入座，網頁開房的遊戲埠號預設 15040（避開 Windows 可能占用的 5040）；原本命令列的預設值仍是規範要求的 5040。
3. 想找朋友玩就「建立房間」，設定總人數、AI 數、IP 與遊戲埠號。
4. 從房間列表加入，或用「直接連線」輸入他組的伺服器地址。
5. 人數到齊自動開局；房主可在至少兩人加入時點「提早開始」。開局後依提示設定秘密、猜數與確認回報。承諾、揭示及 PING/PONG 由程式處理。
6. 玩完後重新加入下一局。**關閉或重新整理開房者的瀏覽器分頁會關閉該房間**；關閉 Python 視窗則停止整個啟動器。

每個瀏覽器分頁是一位玩家，同局名稱不能重複。切換到大廳不會自動離開對局，可回到對局繼續操作。

## 酒館桌邊互動

加入房間後，點選其他玩家的小人，再按「打招呼、乾杯、鼓掌、思考中」，可向該玩家做動作；不選對象時送給全桌。點選自己的小人可開啟換裝。每次動作間隔至少 1.5 秒，玩家也可以照常在「桌邊聊聊」輸入文字。

動作由遊戲伺服器以一般 BC/1.0 CHAT 廣播。同版介面會在發送者上方顯示短暫泡泡與動作動畫，指定對象會亮起回應提示；一般聊天也會顯示泡泡。其他組客戶端會收到正常可讀文字，不需新增協定訊息。一般玩家手動輸入同樣的動作文字，也會產生相同裝飾效果；它不代表額外權限、準備狀態或遊戲判定。

互動不依賴房間目錄，直接 IP 加入、目錄離線與跨本機啟動器皆可使用。AI 不會自動回應表情。此版為固定桌位互動，沒有自由走動地圖；角色動畫尊重系統的減少動態設定。更新後請重新啟動 Python 啟動器並重新整理網頁。

## 讓不同電腦看見同一份列表

未指定目錄時，啟動器會建立一個隨機埠號的本機目錄，方便單機練習；不同電腦不會自動共用這份列表。

在大家都能連入的主機部署目錄：

```sh
python bc.py directory --host 0.0.0.0 --port 8090
```

各玩家啟動時指定同一個地址，或在介面的「連線設定」輸入：

```sh
python bc.py ui --directory http://DIRECTORY_HOST:8090
```

房間目錄只登記遊戲地址、公開玩家清單和造型 ID；**不轉送遊戲流量，也不解決 NAT 或埠轉發**。目錄預設 35 秒沒有房主更新就移除房間；重啟後清空列表。目錄是課堂小型服務，沒有帳號、配對、付費或正式公網濫用防護；正式公開前請部署於受控網路或加設反向代理與流量限制。

課程要求外網可連入。開房時要公布可達的 IP／主機名稱，並開放對應 TCP 埠號（預設 5040）。`127.0.0.1` 只能供同一台電腦使用。可以採公開 IP、雲端主機、路由器埠轉發或共同覆蓋式 VPN。部署共用目錄並不等於完成課程外網檢查。

```powershell
Test-NetConnection GAME_HOST -Port 5040
```

## 相容性與造型

角色目前包含男性／女性兩種身形、16 種髮型、8 種髮色、11 種上衣／套裝（男性 8 種、女性 11 種）、3 種下身、2 種鞋子，以及 6 種頭飾選項（含不佩戴）。服裝依身形載入對應版型；女性另有寬袖襯衫、長袍與連身洋裝。洋裝自動組合裙襬，長袍不疊加一般下身。

造型目錄統一維護於 `web/assets/avatar-catalog.json`，Python 與網頁共用同一份允許清單與素材對照。造型資料升為 v2，會保留舊 v1 角色的選項並補上新欄位；舊客戶端不認識 v2 時顯示其預設角色，BC/1.0 遊戲仍照常進行。更新後請重新啟動本機 Python 程式，再重新整理瀏覽器。

- `server`、`client`、`ai` 的既有命令列選項與 BC/1.0 訊息格式保留；`ui` 和 `directory` 是額外子命令。
- 網頁透過本機 WebSocket 與 Python 溝通，再由 Python 使用標準 TCP 連到 BC 伺服器。
- 他組玩家進入我們的房間，可正常遊戲，我們的介面顯示預設小人。
- 我們加入他組伺服器時，自己顯示自訂造型，其他人預設造型；他組不需要實作我們的額外服務。
- 經由我們房間列表加入的玩家可同步造型；直接 IP 加入仍能玩，但第一版不自動查找該房間的造型服務。
- 不用 `software` 字串識別造型能力，不新增 BC 訊息，不把造型藏進 CHAT。無效版本或不存在的部件 ID 退回預設值。
- 造型是裝飾資訊。目錄的造型聲明不作身分驗證、排名或遊戲判定依據；本版未提供帳號與防冒用造型機制。秘密與鹽值不傳給目錄。
- 暫不提供走動地圖、隊伍對戰、斷線續局或跨局保留座位；規範的 `team` 是組別標示，不改為隊伍計分。

## 原本的三種角色

```sh
python bc.py server --players 3 --bots 1 --port 5040
python bc.py client --host 127.0.0.1 --name G07-小明 --team G07
python bc.py ai --host 127.0.0.1 --name G07-AI --team G07
python bc.py server --players 2 --bots 2 --games 10
```

根目錄 `bc.py` 以使用者提供的 BC-ref/0.9 參考原型為基礎。原型保留，入口另增加兩個子命令。網頁層另有 `HostedServer` 和 `BrowserClient`，共用原核心的狀態機、驗證、排名和 AI。課程繳交時需說明程式來源與 AI 使用範圍，並由組員理解與驗證實作。

## 目錄與模組

| 路徑 | 功能 |
| --- | --- |
| `bc.py` | 課程命令列入口、BC/1.0 核心、基準 AI |
| `bcweb/app.py` | 本機網頁啟動器、瀏覽器玩家、房主生命週期 |
| `bcweb/directory.py` | HTTP 房間目錄、心跳、造型資訊 |
| `bcweb/interactions.py` | 角色動作驗證、一般 CHAT 文字與冷卻時間 |
| `bcweb/avatars.py` | 造型允許清單與預設值 |
| `web/` | 不需 Node 建置的 HTML、CSS、JavaScript 與離線素材 |
| `tests/` | 新增功能的整合測試 |
| `assets/` | 原始素材路徑、作者與授權資訊 |
| `logs/` | BC 伺服器 JSONL 日誌，一局一檔 |
| `client-logs/` | 網頁玩家的通訊日誌；與伺服器日誌分開 |

前端直接使用原生 ES modules 和 Canvas，不需要 React、Node 或 npm 才能啟動。所有文字與玩家名稱以文字或跳脫後輸出；本機控制端檢查來源與同站 cookie，避免其他網頁直接控制本機遊戲。

## 測試與繳交

```sh
python -m unittest discover -s tests -v
python tools/verify.py
python bc_selftest.py --server "python bc.py server" --json test-results/selftest.json
```

建議用 `python tools/verify.py`，會自動選擇目前的 Python、處理路徑引號，並將完整 UTF-8 輸出、48 項 JSON 結果及協定日誌保存到 `test-results/`。

手動呼叫 `bc_selftest.py` 時，請先啟用虛擬環境，或在 `--server` 的引號中明確指定同一個 Python。Windows 路徑含空白時，請把命令中的執行檔和程式路徑分別加上雙引號。`test-results/` 目錄需先建立。

公開自測通過不代表跨組或課程隱藏測試已完成。仍需實際參考伺服器地址、至少一組互通對局、外網連通檢查，以及至少 100 局 AI 實驗與報告。這些外部驗證不能用單機測試替代。

## 角色素材與授權

使用 [Universal LPC](https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator) 的原始 PNG 部件，Canvas 於執行時合成與著色；沒有把整個生成器專案嵌入遊戲。詳見 `assets/README.md`，介面左下角也有「素材與製作資訊」。

## 生成式 AI 使用紀錄

本版本由 OpenAI Codex 協助閱讀規範、研究素材、開發網頁層／房間目錄、整理文件及執行測試。核心參考程式由使用者提供。課程報告請補上組員實際分工、修改內容、測試證據與對程式的理解，不要把此 README 當作已完成的期末報告。
