# 謎數酒館 — The Riddle Tavern

[![線上遊玩](https://img.shields.io/badge/%E7%B6%B2%E9%A0%81-%E7%AB%8B%E5%8D%B3%E9%81%8A%E7%8E%A9-2E7D32)](https://riddle-tavern.duckdns.org/)
[![版本下載](https://img.shields.io/badge/Release-%E4%B8%8B%E8%BC%89-8250DF)](https://github.com/Beebee1201/The-Riddle-Tavern/releases/latest)
[![需要 Python 3.10 以上](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#本機版本安裝與選擇執行方式)
[![網頁依賴 aiohttp 3.14.5](https://img.shields.io/badge/aiohttp-3.14.5-2C5BB4)](https://docs.aiohttp.org/en/stable/)
![通訊協定 BC/1.0](https://img.shields.io/badge/Protocol-BC%2F1.0-6D4C41)
[![程式碼採用 MIT 授權](https://img.shields.io/badge/Code%20License-MIT-5C6BC0)](LICENSE)

以像素酒館為主題的多人「幾 A 幾 B」遊戲。支援瀏覽器遊玩、獨立伺服器、真人客戶端與 AI，並使用課程的 BC/1.0 TCP 協定與其他組互通。

## 快速開始

- **直接試玩**。打開 [線上酒館](https://riddle-tavern.duckdns.org/)，設定玩家名稱，再建立房間或加入現有房間。
- **在本機開啟網頁**。Windows 使用者安裝 Python 3.10 以上後，可雙擊 `start.bat`。也可以依 [本機安裝說明](#本機版本安裝與選擇執行方式) 安裝依賴後，執行 `python bc.py ui`，再開啟 [本機網頁](http://127.0.0.1:8080/)。
- **用命令列快速驗證**。在專案根目錄執行下列指令，伺服器會啟動兩位 AI，完成一局後顯示名次，並在 `logs/` 存下日誌。也可查看 [真人連線](#本機真人客戶端) 和 [獨立 AI 連線](#本機-ai-端) 的操作方式。

```sh
python bc.py server --host 127.0.0.1 --port 15040 --players 2 --bots 2 --log-dir logs
```

若 `15040` 已被占用，可將 `--port` 改成其他空閒埠，例如 `15041`。

## 版本下載

前往 [GitHub Releases](https://github.com/Beebee1201/The-Riddle-Tavern/releases/latest) 的 **Assets** 選擇下載檔。

| 下載檔 | 適用情境 |
| --- | --- |
| `the-riddle-tavern-版本-play.zip` | 本機遊玩。包含啟動腳本、網頁素材及伺服器、真人與 AI 客戶端。已安裝 Python 的 Windows 使用者解壓後可執行 `start.bat`。macOS／Linux 依下方本機安裝說明啟動。 |
| `the-riddle-tavern-版本-submission.zip` | 專題檢閱。另附課程自測、專案測試、日誌驗證工具、修改紀錄、部署範例與實驗摘要。 |

兩種 ZIP 均需自行安裝 Python。只想用瀏覽器遊玩，可以直接開啟 [線上酒館](https://riddle-tavern.duckdns.org/)。

## 小組成員與分工

<table>
  <thead>
    <tr>
      <th width="12%">學號</th>
      <th width="12%" align="center">姓名</th>
      <th width="76%">分工</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>B1329054</td>
      <td align="center">陳立峰</td>
      <td>
        <strong>【系統整體架構規劃、雲端部署 ＆ 創意系統開發】</strong><br>
        1. <strong>系統大框架設計與雲端部署</strong>：主導整體系統架構設計、跨模組整合，並負責伺服器雲端化部署與多端連線環境建置。<br>
        2. <strong>房間大廳與狀態同步</strong>：設計多房間大廳，支援建立房間、查看房間列表與更新房間狀態。房間資訊透過獨立的網頁服務同步，猜測、A/B 回報與結算沿用 BC/1.0。<br>
        3. <strong>創意「小人換裝系統」開發</strong>：設計角色外觀客製化架構，實作造型資料編碼與即時跨端同步渲染。<br>
        4. <strong>自動化 AI 對戰策略</strong>：設計並實作遊戲 AI 決策演算法，提供單人練習與動態補位之智慧對戰機制。
      </td>
    </tr>
    <tr>
      <td>B1329008</td>
      <td align="center">張智翔</td>
      <td>
        <strong>【基礎通訊協定實作與核心玩法邏輯】</strong><br>
        1. <strong>基礎網路通訊實作</strong>：依課程規範串接老師提供之基礎通訊介面，處理基本封包收發與雙端連線建立。<br>
        2. <strong>遊戲基礎規則與玩法判定</strong>：實作遊戲核心規則、操作判定與基本流程邏輯。<br>
        3. <strong>基礎狀態同步與防呆處理</strong>：維護基本對戰資料同步，並處理常見斷線與異常輸入之防呆機制。<br>
        4. <strong>基礎功能驗證與測試</strong>：負責單局遊戲流程與基礎連線功能之測試驗證。
      </td>
    </tr>
  </tbody>
</table>

## 網站版：直接進入酒館

**遊玩網址：[https://riddle-tavern.duckdns.org/](https://riddle-tavern.duckdns.org/)**

網頁版已架設於 Oracle Cloud，使用瀏覽器即可遊玩，不需安裝 Python。

1. 開啟網站，設定玩家名稱、組別與角色造型。
2. 選擇「建立房間」，設定人數與 AI 數量；或從房間列表加入朋友的房間。
3. 等待時可在酒館走動、聊天及與其他角色互動。
4. 人數到齊後自動開局；至少兩人入座時，房主也可提早開始。
5. 依畫面提示設定秘密數字、猜數與確認 A/B 回報，最後查看結算名次。

### 小人走動、換裝與互動

- **自由走動**：等待開局時，點選地板會自動繞過桌子，也可用 WASD、方向鍵或畫面方向按鈕移動；開局後返回桌位。
- **角色換裝**：可選男性／女性身形、16 種髮型、8 種髮色，以及多款上衣、長袍、洋裝、下身、鞋子與頭飾。點選自己的角色即可換裝。
- **桌邊互動**：點選其他玩家，可打招呼、乾杯、鼓掌或顯示思考動作；文字聊天會顯示在角色旁的泡泡。同一房間的網頁玩家可同步造型與等待時的位置。

網站最多同時四桌，每桌 2–6 人、最多三位 AI。房主關閉或重新整理分頁會關閉房間，等待超過十分鐘也會關房；遊戲不支援斷線後恢復原座位。

### 跨組客戶端相容性

其他組不需實作小人系統即可加入。在網站建立房間後，將房間顯示的主機名稱與 TCP 埠號提供給對方。主機名稱為 `riddle-tavern.duckdns.org`，房間埠號由 `15040–15043` 分配，請以該房間實際顯示的數字為準。

例如房間顯示埠號為 `15040`，本專案的真人客戶端可這樣加入；其他組使用其客戶端輸入相同地址與埠號即可：

```sh
python bc.py client --host riddle-tavern.duckdns.org --port 15040 --name Guest --team G00
```

猜測、A/B 回報與結算仍使用標準 BC/1.0，不要求對方支援角色功能。沒有提供造型或位置資料的玩家，會在我們的網頁顯示為預設小人及預設位置；聊天與遊戲照常進行。角色動作透過一般聊天文字傳送，對方也能看懂。

反過來，我們的本機客戶端、AI 或本機網頁介面也能加入其他組伺服器；自己的介面可保留造型，其他玩家顯示預設角色。**公開網站僅連接本站管理的房間**，連到其他組請使用下方的本機版本。

## 本機版本：安裝與選擇執行方式

需要 **Python 3.10 以上**。在專案根目錄開啟終端機，先建立並啟用虛擬環境。

Windows「命令提示字元」（cmd）：

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

macOS／Linux：

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

下方命令都在已啟用環境的終端機執行。每開一個新終端機，需再次啟用環境；Windows PowerShell 也可直接以 `.\.venv\Scripts\python.exe` 取代命令中的 `python`。`--name` 是玩家名稱，`--team G00` 請換成自己的組別代碼。

| 執行方式 | 用途 | 是否需要另一個遊戲伺服器 |
| --- | --- | --- |
| `python bc.py server` | 擔任裁判、接受玩家連線 | 否，本身就是伺服器 |
| `python bc.py client` | 真人以終端機遊玩 | 是，填入主機與埠號 |
| `python bc.py ai` | AI 全自動參賽 | 是，填入主機與埠號 |
| `python bc.py ui` | 以本機網頁介面開房或加入房間 | 可自行開房，也可連接其他主機 |

「本機版本」指程式在自己的電腦執行，也能連接內網或網際網路上的伺服器。

### 本機伺服器端

先啟動伺服器，再讓玩家連入。以下建立三人局，其中一席由伺服器自動啟動的 AI 加入，剩下兩席由真人或獨立 AI 客戶端加入：

```sh
python bc.py server --host 0.0.0.0 --port 5040 --players 3 --bots 1
```

`--players` 為總人數（2–6，包含 AI）；`--bots` 為自動加入的 AI 數量。人數到齊自動開始，也可在伺服器終端機輸入 `start` 提早開始。預設完成一局後結束，使用 `--games 0` 可持續舉辦。

要讓另一台電腦加入，提供這台伺服器可連入的 IP／主機名稱及埠號，並允許該 TCP 埠通過主機防火牆。若跨網際網路連線，還需可公開連入的主機或路由器埠轉發。

### 本機真人客戶端

在另一個終端機執行：

```sh
python bc.py client --host 127.0.0.1 --port 5040 --name Player-1 --team G00
```

依提示設定四位不重複的秘密數字（可含前導零），輪到自己時輸入猜測，其他人猜測後確認 A/B 回報。承諾、揭示與連線保活由程式處理。

可使用 `/say 文字` 聊天、`/cands` 查看候選數、`/quit` 離開。同一局玩家名稱不可重複。

### 本機 AI 端

AI 會自動設定秘密、猜測、回報與揭示。以下使用**最強模式**加入同一台電腦的伺服器：

```sh
python bc.py ai --host 127.0.0.1 --port 5040 --name AI-Strongest --team G00 --strategy strongest
```

`strongest` 採用「多人總資訊熵」，等同 `--strategy multi_entropy`。也可選擇其他策略；不指定 `--strategy` 時使用 `baseline`。加上 `--quiet` 可減少終端輸出。

要讓 AI 加入網站房間，將 `--host` 換成 `riddle-tavern.duckdns.org`，並將 `--port` 換成房間實際顯示的埠號。

### 連線地址與埠號

| 伺服器位置 | 客戶端的 `--host` | `--port` |
| --- | --- | --- |
| 與客戶端在同一台電腦 | `127.0.0.1` | 本機伺服器設定值，例如 `5040` |
| 同一內網的另一台電腦 | 伺服器的內網 IP，例如 `192.168.1.20` | 該伺服器設定值 |
| 本站網頁建立的房間 | `riddle-tavern.duckdns.org` | 房間顯示值，範圍 `15040–15043` |
| 其他組或自行架設的伺服器 | 對方提供的可連入 IP／主機名稱 | 對方提供的 TCP 埠號 |

`0.0.0.0` 是伺服器的監聽設定，不是提供給玩家的連線地址。`127.0.0.1` 只能連到自己的電腦。

### 本機網頁介面與共用房間列表

Windows 可直接雙擊 `start.bat`，首次啟動會安裝依賴。其他系統或已安裝環境可執行：

```sh
python bc.py ui
```

瀏覽器開啟 [http://127.0.0.1:8080/](http://127.0.0.1:8080/)，即可使用相同的換裝、開房、走動與遊戲介面。「和 AI 練一局」適合單機練習；「直接連線」可輸入其他組的伺服器地址。若 `8080` 已被占用，可改用 `python bc.py ui --port 8081`。

預設房間列表只供該本機啟動器使用。多台電腦要共用列表，可在大家都能連到的主機執行：

```sh
python bc.py directory --host 0.0.0.0 --port 8090
```

各玩家啟動時指定同一個目錄地址，或在網頁「連線設定」輸入該地址：

```sh
python bc.py ui --directory http://DIRECTORY_HOST:8090
```

將 `DIRECTORY_HOST` 換成目錄主機的 IP／主機名稱。**目錄提供房間列表、造型及位置同步，不轉送遊戲連線**；開房者的遊戲 TCP 埠仍需讓其他玩家能直接連入。本機共用目錄與公開網站的列表各自獨立。

## AI 策略與實驗結論

**在六種策略的四人、六人混合模擬中，「多人總資訊熵（`multi_entropy`）」平均勝率最高，為 26.4%，因此本專案的最強模式 AI 採用此策略。**

比較採用 3,000 局四人賽與 3,000 局六人賽，輪換座位以降低出手順序的影響。下表的平均勝率依兩種賽制的出場次數加權；並列第一時平分一勝。

| 策略 | 四人勝率 | 六人勝率 | 平均勝率 |
| --- | ---: | ---: | ---: |
| **多人總資訊熵 `multi_entropy`（最強模式）** | **33.15%** | **21.90%** | **26.40%** |
| 淘汰機率＋多人資訊 `hybrid` | 25.75% | 16.93% | 20.46% |
| 單目標資訊熵 `entropy` | 23.55% | 16.17% | 19.12% |
| 最小最壞候選數 `minimax` | 23.75% | 14.87% | 18.42% |
| 最多分組 `baseline` | 22.00% | 15.17% | 17.90% |
| 最小預期候選數 `expected` | 21.80% | 14.97% | 17.70% |

每位對手起初有 5,040 個可能答案。AI 依公開的猜測與 A/B 回報，各自縮小對手候選集合；多人總資訊熵會評估一次猜測對所有存活對手帶來的資訊量，優先選擇整體資訊收益最大的數字。若已確定對手答案，則優先進行淘汰。

上述結論適用於本次多人模擬條件；雙人對戰另有比較，完整方法、信賴區間與結果見 [AI 驗證報告](experiments/ai-validation/REPORT.md)。另提供 `lookahead` 前瞻選數與 `--secret-strategy robust` 秘密設定選項，說明見 [進階策略實驗](experiments/secret-model/REPORT.md)。

### 對課程參考 AI 的 100 局實測

最強模式與課程提供的原版 `BC-ref/0.9` AI，透過本機 TCP 進行 **100 局雙人對戰**，雙方各先手 50 局。本組取得 **57 勝、43 負，勝率 57%**，平均名次 **1.43**、平均每局 **8.75 回合**；雙方沒有協定錯誤、棄權或失格，全部揭示驗證通過。

完整測試設定、信賴區間、逐局結果與原始日誌，見 [100 局參考 AI 對戰實驗報告](experiments/reference-ai-100/REPORT.md)。報告與證據皆附於專案的 `experiments/reference-ai-100/` 目錄。

## 程式架構與技術

```text
真人命令列／AI ─────────── BC/1.0 TCP ── 遊戲伺服器
                                            ▲
瀏覽器 ── WebSocket ── Python 網頁玩家端 ──────┘
   │
   └── 房間目錄與位置通道：房間列表、角色造型、等待時走動
```

網站版的 Python 玩家端執行於雲端；本機 `ui` 的玩家端則執行於自己的電腦。公開網站由 HTTPS／WSS 進入，遊戲伺服器同時提供標準 TCP 埠，讓網頁與其他組客戶端能在同一桌遊玩。

- **通訊與並行**：Python `asyncio` 處理多位玩家、回合逾時與訊息佇列；TCP 以換行分隔 JSON 訊息。網頁操作透過 WebSocket 橋接到標準 BC/1.0。
- **裁判與驗證**：以大廳、承諾、對局、揭示與結算階段控制動作，檢查玩家及回合編號；使用候選集合檢查矛盾回報。
- **公平性**：開局提交 SHA-256 承諾，揭示時核對秘密與鹽值，再重算歷史 A/B 回報及名次。
- **像素介面**：原生 JavaScript、Canvas 與 LPC 分層角色合成，支援四向走路與繞路；不需 Node 或 npm 建置即可遊玩。造型與位置獨立於裁判協定，不影響勝負。

| 主要檔案／目錄 | 職責 |
| --- | --- |
| `bc.py` | 命令列入口、BC/1.0 伺服器、真人與 AI 客戶端 |
| `bcai.py` | 六種選數策略與最強模式 |
| `bcadvanced.py`、`ai-data/` | 前瞻選數及秘密設定策略 |
| `bcweb/app.py`、`bcweb/cloud.py` | 本機網頁玩家端與公開網站房間管理 |
| `bcweb/directory.py`、`bcweb/walking.py` | 房間目錄、造型及位置同步 |
| `web/` | 網頁介面、像素素材、角色目錄與動畫 |
| `tests/`、`bc_selftest.py` | 功能測試及課程協定自測 |
| `tools/`、`experiments/` | 日誌檢查、策略模擬、實驗報告與封裝工具 |

核心以課程提供的 BC-ref/0.9 參考原型為基礎；Most-parts 為課程基準策略。本組擴充多人策略比較、網頁橋接、房間目錄及像素角色互動。

## 測試與執行紀錄

```sh
python -m unittest discover -s tests -v
python tools/verify.py
```

第一項檢查功能與整合行為；第二項執行課程協定自測，結果保存至 `test-results/`。若已安裝 Node，可另外執行 `node tests/walking.test.mjs` 檢查走動與尋路。

伺服器日誌預設存於 `logs/`，命令列玩家日誌存於 `client-logs/`。可用下列命令核對回報、揭示及名次：

```sh
python tools/verify_logs.py logs client-logs
```

需要重新產生專案壓縮檔時，執行 `python tools/package_submission.py`，輸出為 `dist/the-riddle-tavern-submission.zip`。

## 素材來源與授權

角色使用 [Universal LPC](https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator) 圖層素材；各部件作者與授權見 [素材說明](assets/README.md) 及 `assets/SELECTED-CREDITS.csv`。繁體中文像素字體與其他素材的授權隨檔案附於 `web/assets/`，遊戲內亦可查看「素材與製作資訊」。
