# 友邦保險香港公開產品資料下載器（新手版）

這個專案會從 [友邦保險香港網站](https://www.aia.com.hk/zh-hk) **公開產品頁** 收集產品名稱、簡介、保障期、投保年齡、產品特點，以及官網提供的產品簡介 PDF。收集完成後，你可以選擇上傳到自己的 Google Drive。

適合完全沒寫過爬蟲的人：安裝 Python 套件 → 執行一支指令 → 得到 `output` 資料夾。

## 請先讀這幾點

- 只抓 **公開網頁**。不會登入 AIA Connect、不會進入投保／代理人頁面。
- 會遵守網站的 `robots.txt`，並且每次請求之間會停一下，避免對網站造成負擔。
- 下載的文字和 PDF 都是友邦保險的版權資料，**只可留給自己參考**，不可以再公開發布。
- 保險產品以保單合約為準，這個工具不能代替官方條款或持牌顧問意見。

## 你會得到什麼

執行成功後，`output` 資料夾裡會有：

| 檔案 | 用途 |
| --- | --- |
| `products.csv` | 用 Excel / Google 試算表打開的產品列表 |
| `products.json` | 完整產品資料（含特點、內文、文件連結） |
| `brochures.json` | 「產品簡介」頁列出的 PDF 清單 |
| `index.md` | 方便閱讀的目錄 |
| `pdfs/` | 下載下來的產品簡介 PDF |

## 第一次使用（約 5 分鐘設定）

1. 安裝 [Python 3.10 或更新版本](https://www.python.org/downloads/)。
2. 打開終端機，進入這個專案資料夾。
3. 安裝套件：

```bash
python3 -m pip install -r requirements.txt
```

4. 先試抓 2 個產品（不下載 PDF，很快）：

```bash
python3 scrape_aia.py --limit 2 --skip-pdfs
```

5. 確認 `output/products.csv` 有資料後，再抓全部：

```bash
python3 scrape_aia.py
```

完整抓取需要幾分鐘到十幾分鐘，因為程式會慢慢下載每一頁和每一份 PDF。可以隨時按 `Ctrl+C` 停止；下次再執行時，已經下載的 PDF 會跳過。

常用選項：

```bash
python3 scrape_aia.py --delay 2          # 請求間隔改成 2 秒，更溫和
python3 scrape_aia.py --skip-pdfs        # 只要文字，不要 PDF
python3 scrape_aia.py --include-sitemap  # 額外用網站地圖補漏
python3 scrape_aia.py -o my-data         # 改輸出資料夾名稱
```

## 上傳到 Google Drive（可選）

爬蟲本身 **不需要** Google 帳號。只有要把檔案送到 Drive 時才需要。

### 方法 A：OAuth（建議新手用）

1. 開啟 [Google Cloud Console](https://console.cloud.google.com/)。
2. 建立一個專案（例如 `aia-archive`）。
3. 啟用 **Google Drive API**。
4. 建立 OAuth 用戶端 ID，類型選 **Desktop app**，下載 JSON。
5. 把下載的檔案改名成 `credentials.json`，放到這個專案資料夾。
6. 執行：

```bash
python3 upload_to_google_drive.py
```

第一次會跳出瀏覽器，用你的 Google 帳號登入並允許存取。之後會在 Drive 建立一個名叫 `output` 的資料夾。

指定已有資料夾（網址列最後那一串 ID）：

```bash
python3 upload_to_google_drive.py --folder-id 你的資料夾ID
```

### 方法 B：服務帳戶（進階）

把服務帳戶 JSON 金鑰放到專案裡，並把目標 Drive 資料夾分享給該服務帳戶電郵，然後：

```bash
python3 upload_to_google_drive.py --service-account service-account.json --folder-id 你的資料夾ID
```

也可以把設定寫進 `.env`（可先複製 `.env.example`）。

## 這個爬蟲做了什麼

1. 讀取官網產品目錄 JSON（健康、人壽、儲蓄、投資、一般保險、團體保險等）。
2. 逐頁開啟產品介紹，抽出概覽與特點。
3. 讀取「產品簡介」頁（個人及企業）。
4. 只下載產品相關 PDF，略過索償表格、登入區等 `robots.txt` 禁止路徑。

資料來源都是網站已經公開給瀏覽者看的內容，不是後台或客戶保單資料。
