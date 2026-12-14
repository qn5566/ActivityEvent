# Travelpayouts 安裝交接

## 商品連結集中管理

`affiliate_links.json` 管理商品代號、原始網址與各市場的實際推薦網址。`aliases` 將既有內容網址對應到固定代號，網站與新版 App 點擊時套用相同對照。

目前從 134 個內容 JSON 盤點出 5,808 處 Klook／Trip.com 預訂連結，建立 941 個固定代號與 945 個原網址對應。翻譯快取、圖片及地圖排除於盤點範圍之外。

### 編輯方式

在 `affiliate_links.json` 的 `links` 找到商品代號，例如 `klook-activity-9909-c798c13414c1`，修改該項的 `markets`。

```json
{
  "markets": {
    "TW": "<台灣市場的實際 HTTPS 推薦網址>",
    "JP": "<日本市場的實際 HTTPS 推薦網址>",
    "GLOBAL": "<全球市場的實際 HTTPS 推薦網址>"
  }
}
```

上述網址為填寫位置的示意。`markets` 的鍵使用 `affiliate_config.json` 已有的市場代號，額外支援 `DEFAULT` 作為所有未指定市場的共用網址。`GLOBAL` 對應現有全球市場群組。未設定推薦網址的市場沿用原連結及既有市場處理。

語言與市場各自獨立。使用者選擇的市場或 IP 偵測結果決定推薦網址，文章翻譯語言維持原設定。

既有內容的完整網址可直接透過 `aliases` 套用對照。新版解析器也支援在既有字串欄位或 HTML 的 href 使用 `affiliate:商品代號`。App 新版發布後，再安排內容切換為代號，以配合目前已安裝的舊版 App。新版 App 已內附目前對照表，啟動後從 ActivityEvent main 分支背景取得更新。

### 增加商品

先新增內容中的商品完整網址，再執行以下命令建立或補齊對照。重跑會保留既有市場推薦網址與原網址對應。

```sh
python3 build_affiliate_catalog.py
python3 build_affiliate_catalog.py --apply
```

API 批次產生連結前，先確認此專案的 Project ID（trs）、Marker 與品牌加入狀態。來源碼及公開 JSON 保存可公開的推薦網址。API Token 使用本機環境變數或後端私有設定。

### 發布

- 網站一併部署 `affiliate.js`、`affiliate_config.json`、`affiliate_links.json`。
- App 已加入對照表載入與解析，發布新版後可使用此功能。網址更新可由遠端對照表取得，新增代號時也需更新 App 內附的 `assets/affiliate_links.json`，提供離線備援。
- 網站解析器已通過 JavaScript 測試，盤點工具已通過 Python 測試。
- Flutter 依該專案 AGENTS.md，這次修改後的格式化、分析、測試與建置待使用者明確要求時執行。

此節為商品網址的集中管理。下方網站收益安裝碼仍依原安裝腳本套用與發布。

## 本次設定

安裝使用者提供的 Travelpayouts 收益程式，遠端網址為 `https://tpembars.com/NjE3MDM0.js?t=617034`，保留 `data-cmp-ab="2"` 與原始外掛最佳化屬性。

網站內容以台灣旅遊為主，程式對造訪安裝頁面的所有訪客載入。使用者尚未要求依訪客 IP 限制載入地區。平台的實際功能、可用合作品牌與收益資格，需依 Travelpayouts 後台設定確認。

## 交給 AI 的指令

```text
請讀取 TRAVELPAYOUTS.md，執行 scripts/install_travelpayouts.py 的預覽、安裝與檢查，並驗證首頁與 WordPress 區塊中的程式碼。
確認每頁只新增一份 Travelpayouts 安裝碼，重新執行腳本仍能通過檢查。
用瀏覽器檢查首頁是否發出指定的 tpembars.com 請求，回報實際結果與尚待部署的項目。
```

## 執行方式

在 ActivityEvent 專案根目錄執行，Python 3 即可。

```sh
python3 scripts/install_travelpayouts.py
python3 scripts/install_travelpayouts.py --apply
python3 scripts/install_travelpayouts.py --check
 git diff --check
 git diff -- index.html taiwan-travel-map.html
```

預設只預覽。`--apply` 修改檔案，重跑會略過已安裝的相同程式。`--check` 在兩個目標都已安裝時回傳 0，尚有待安裝頁面時回傳 1。遇到其他既有 Travelpayouts 安裝碼會列出檔案，需先確認其內容再整合。

## 安裝位置與入口

- `index.html` 是官網完整頁面，安裝碼插在 `</head>` 前。
- `taiwan-travel-map.html` 是 WordPress 自訂 HTML 區塊，安裝碼插在既有 `affiliate.js` 標籤前。瀏覽器執行時會把遠端 script 加入 `document.head`。
- `app.html` 目前會立即跳轉 App 商店，收益安裝目標為上述兩個旅遊內容入口。
- Flutter 原生 App 位於相鄰的 `ActivityEventFlutter`，網站 JavaScript 的安裝範圍為 HTML 網頁。原生 App 的分潤入口使用現有 `AffiliateService` 與分潤設定。

既有 `affiliate.js`、`affiliate_codes.json`、`affiliate_config.json` 仍負責預訂連結與市場分流。本腳本僅插入提供的收益安裝碼。

## 驗證與發布

1. 執行 `--check` 並檢視 diff，再執行一次 `--apply`，確認沒有重複插入。
2. 執行 `python3 -m http.server 8000 --bind 127.0.0.1`，開啟 `http://127.0.0.1:8000/`。
3. 在瀏覽器 Network 搜尋 `tpembars.com`，確認指定網址有發出請求並檢查回應狀態。Console 檢查 `document.querySelectorAll('script[src="https://tpembars.com/NjE3MDM0.js?t=617034"]').length`，預期為 1。
4. 部署更新後的 `index.html`。WordPress 使用者需更新自訂 HTML 區塊，或透過既有可執行 JavaScript 的佈景主題／外掛安裝同一段程式，並清除頁面快取。部分 WordPress 帳號或編輯器會過濾 script，請在發布頁重新驗證。
5. 到正式網域重做 Network 檢查，並在 Travelpayouts 後台確認對應網站／專案及啟用狀態。遠端載入成功與收益產生需分別確認，收益需有符合合作方案條件的轉換。

## 準備狀態

本次已備妥安裝腳本與本文件。正式頁面的套用由切換專案後的 AI 依以上指令執行。
