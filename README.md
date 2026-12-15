# ActivityEvent
台灣活動展覽資訊

## 全球分潤分流

官網 `index.html` 與 WordPress 區塊 `taiwan-travel-map.html` 已加入旅程預訂區。
`affiliate.js` 讀取 `affiliate_config.json`，依 IP 國家分流到台灣／港澳／星馬／日本／韓國／泰越印／南亞／其他亞洲／全球；泰、越、印尼各自保留母語與幣別。
使用者可以手動選擇市場，或選「Automatic / 自動偵測」恢復自動分流。IP 偵測限時 2.5 秒，國家結果快取 24 小時；失敗時依瀏覽器／手機系統語系備援。只快取國家碼與時間，不儲存 IP。

- `affiliate_codes.json` 用 `{{佔位符}}` 作為欄位名稱，值填實際追蹤代號或完整 HTTPS 分潤網址。點後台頂端的「分潤代號與平台連結」按鈕，儲存後會產生官網與 App 可直接讀取的 `affiliate_config.json`。市場、語系、幣別與目的地仍在 `affiliate_config.json` 編輯。
- Trip.com 共用 `Allianceid`、`SID` 和 `trip_sub3`。舊連結的 `trip_sub1=app` 是來源標籤。Klook 商品與包車共用 `aid`。Travelpayouts、聯盟網及 LinkGo 等平台以整條分潤網址管理。
- 執行 `python3 migrate_affiliate_links.py --apply` 可同步既有 Trip.com／Klook 連結及相容用的 `links.json`。不帶 `--apply` 只預覽。更換平台短網址時，新設定會用於共用入口；內容內已寫入舊短網址的地方要另外更新。
- 原有 `python3 update_links.py --set KEY=VALUE` 也會同步分潤代號檔與共用設定。Klook 包車和 Trip 機票的相容別名會一起更新。
- 全台 22 縣市已逐一核對 Trip.com 官方住宿頁並填入城市 ID；新竹縣／市、嘉義縣／市分開設定，連江縣使用馬祖目的地。台北為 617、新北為 7662；765 是斯圖加特。行政區與景點搜尋仍保留關鍵字。
- 機票各市場優先 Trip.com，Expedia 是「更多旅遊與生活服務」裡的備選。住宿在亞洲用 Trip.com，非亞洲用 Hotels.com，並提供 Tripadvisor 評價比價。Hotels.com 短網址直接開啟聯盟頁面。
- 行程、包車及體驗在台灣使用已建檔的 AffOne Klook 通道，其他亞洲市場優先採用 `{{PLATFORM_KLOOK_TRAVELPAYOUTS_URL}}`，該欄留空時使用 KKday；非亞洲使用 Viator。網卡在台灣使用 Klook、其他亞洲使用 KKday，非亞洲使用 Yesim。12Go Asia 和 Discover Cars 分別提供交通與租車。
- 原兩條 Travelpayouts 備用短鏈分別導向 Rakuten Travel 與 Traveloka，保留在分潤代號檔。「分潤代號與平台連結」按鈕可編輯正式 Klook Travelpayouts 網址；平台優先順序可在 `affiliate_config.json` 的 `bookingRoutes` 調整。
- 幣別參數控制預訂網站的顯示偏好；既有內容的台幣參考價不做匯率換算，最終成交價格／幣別以平台顯示為準。
- 寵物品牌只提供了追蹤標籤，沒有實際網址，列於 `unconfigured`，待補網址後再開啟。

本機預覽官網：`python3 -m http.server 8000 --bind 127.0.0.1`，開啟 `http://127.0.0.1:8000/`。
WordPress 需同時部署 `affiliate.js`、`affiliate_config.json` 與 CSS；若 JSON 不在 JS 同目錄，請在 `data-affiliate-panel` 元素設定 `data-config-url="完整 HTTPS 網址"`，跨網域需允許 CORS。

Flutter 專案：`../ActivityEventFlutter`。App 已加入 `AffiliateService` 並接到共用 `launchExternal`；「好玩的」首頁可展開旅程預訂，調整市場與幣別、縣市／行政區。App 使用內附 `assets/affiliate_config.json` 備援，背景讀取本專案 main 分支發布的同名檔案。修改共同設定時，請同步更新 App 的內附備援副本。既有 App 語言偏好不會被 IP 偵測覆蓋；商品的特定目的地保留，只調整語系與追蹤參數；一般服務入口則依市場切換平台。

發布時需一併部署官網 JS／CSS／JSON、更新遠端內容，並重新建置與發行 Flutter App，既有安裝版本不會自動取得新程式功能。此修改不包含推送、官網部署或商店發行。

本專案驗證：`node --test test_affiliate.js test_affiliate_panel.js` 與 `python3 -m unittest test_affiliate_migration.py test_admin.py`。
Flutter 專案依其 `AGENTS.md` 規則，只有明確要求時才執行格式化、分析、測試或建置。

## 後台存檔與多語同步

啟動 `python3 admin.py --open`。新增或刪除內容後按存檔，會同步其他語言的項目，新增文字優先套用 `content/_translations/<lang>.json`，缺譯時使用 Argos 離線模型；既有譯文保留。報導與米其林文章也會同步新增／刪除，既有文章內容與發布狀態仍按語言獨立編輯。HTML 只翻譯文字，網址、固定 ID、價格與原生菜單語言版本保留；`charter.json` 維持各語言共用整份資料。

翻譯在存檔時執行，首次載入模型或新增長文可能需要較久。請使用已安裝 `argostranslate` 與所需語言模型的 Python 環境；目前本機模型涵蓋中文到原有十種目標語言及德文（經英文中轉）。其他電腦或從其他來源語言新增時，需備妥對應翻譯路徑。缺少模型或翻譯失敗時，畫面會列出語言與錯誤，該語言維持原檔，其他語言繼續同步。來源檔已儲存，修正環境後可再按存檔重試。若後台已啟動，修改程式後需重啟並重新整理管理頁。

## 一鍵翻譯（推薦）

到任何一台新電腦，只需把整個專案資料夾複製過去，然後執行：

```sh
bash run.sh
```

`run.sh` 會自動完成六件事：

1. 檢查 Python 3
2. 建立虛擬環境（`.venv`）
3. 安裝依賴（argostranslate、pypinyin）
4. 下載語言模型（約 10 個，每個數十 MB，首次需連網）
5. 前置處理（專名音譯、食物/物種查表、符號保留，避免 argos 亂翻）
6. 離線翻譯並打包 ZIP（斷點續傳，可隨時 Ctrl-C，再次執行會接續）

全程不需 API key、不需付費。進度寫入 `data/translate.log`，用 `tail -f data/translate.log` 查看。

## 搬移到新電腦

複製這幾個東西即可（模型與依賴不用搬，`run.sh` 會自動處理）：

- 程式碼：`run.sh`、`preprocess.py`、`offline_translate.py`、`translate.py`、`translation_io.py`、`update_data.py`、`README.md`
- 資料：`data/zh/`（原始中文）、`data/glossary.json`（食物/物種查表）、`data/_translations/`（翻譯成果，搬了才可斷點續傳）

一鍵打包（在舊電腦執行）：

```sh
tar czf /tmp/activityevent_migrate.tar.gz \
  run.sh preprocess.py offline_translate.py translate.py translation_io.py update_data.py README.md \
  data/zh data/glossary.json data/_translations
```

新電腦解壓後，直接 `bash run.sh` 即可接續。

## 前置處理

`preprocess.py` 在 argos 翻譯前，先用確定性規則預填對照表，避免 argos 把專名、食物、符號翻壞：

- 無漢字（符號／數字／ASCII）→ 保留原樣
- 食物／物種 → 查 `data/glossary.json`
- 地名／建物 → `pypinyin` 音譯 + 英文後綴（如 `七堵區 → Qidu District`）
- 圖片授權（`【姓名/拍攝】`）→ `Photo by 姓名`

正典策略：專名、食物、物種、授權的結果套用所有語言共用同一英文/拼音值。可單獨執行：

```sh
python3 preprocess.py --dry-run   # 只列統計與樣本，不寫檔
python3 preprocess.py             # 預填所有語言對照表（補缺漏）
python3 preprocess.py --force     # 連已有人工值也覆寫（謹慎）
```

## 翻譯說明

- 讀取 `data/zh/*.json`，翻譯到 `data/en/`、`data/ja/`、`data/ko/`、`data/th/`、`data/vi/`、`data/ms/`、`data/fil/`、`data/hi/`、`data/id/`、`data/es/`。
- 英文保留人工翻譯（地名、景點名、地址等），描述用離線翻譯補齊；其餘語言從英文中轉。
- 對照表存於 `data/_translations/<lang>.json`，斷點續傳靠它。
- 單一語言完成後自動打包：`Attraction` 三個 JSON 合併為 `Attraction-json.zip`，`Event`、`Restaurant` 各自打包。
- JSON 與翻譯對照表只在內容改變時寫入；ZIP 比對內部檔案內容，相同時保留原檔與修改時間。變更先寫入同目錄暫存檔，ZIP 檢查完整性後才替換舊版，減少重複覆寫並避免中斷造成半成品。`content/` 翻譯 JSON 亦採用相同寫法。
- 此方式減少不必要的檔案操作，但不保證 Sophos CryptoGuard 不再告警。若仍觸發，請由 IT 依事件詳情確認誤判及適當的處理方式。

## 只翻譯部分語言 / 手動打包

```sh
python3 offline_translate.py en ja    # 只翻譯指定語言
python3 translate.py en               # 手動套用並打包 en
```

## 更新原始繁體中文資料

```sh
python3 update_data.py --source-only
```

下載觀光署最新的景點、活動、餐飲 ZIP 到 `data/` 根目錄，並更新 `data/zh/` 的 JSON。

## 本機更新觀光資料

如果要自己控制更新與翻譯，可以在專案根目錄執行：

```sh
python3 scripts/update_tourism_data_local.py
```

腳本會下載活動、景點、餐飲三個官方 ZIP，檢查 ZIP 是否損壞，再以 SHA-256 比對 `data/` 內的舊檔案。內容沒有變更時不會替換或解壓縮；有新版本時才會更新 ZIP，並解壓縮 JSON 到 `data/zh/`。

資料更新後，再執行既有的本機翻譯流程：

```sh
bash run.sh
```

`run.sh` 會保留現有翻譯，只補翻新增文字，完成後產生各語系 JSON 與 ZIP。建議先備份 `data/`，確認結果後再提交 Git：

```sh
git diff -- data
git add data scripts/update_tourism_data_local.py README.md
git commit -m "chore: update tourism data"
git push origin main
```

## GitHub Actions 自動更新

`.github/workflows/update-tourism-data.yml` 會在隔週星期一（台灣時間 08:00）下載三個官方 ZIP，更新 `data/zh/`，再用 Argos 翻譯並打包 `en`、`ja`、`ko`、`th`、`vi`、`ms`、`fil`、`hi`、`id`、`es`，最後自動提交回目前分支。也可以在 GitHub Actions 頁面使用 `workflow_dispatch` 立即執行。
