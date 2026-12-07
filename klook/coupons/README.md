# Klook 台灣優惠碼每日更新

下載程式會開啟 Klook Affiliate 的台灣優惠碼頁，確認畫面有「台灣」和「匯出」，下載 CSV 並轉成 `affiliate_coupons.json`。登入狀態由 Chromium 保存在執行使用者的 `~/.local/share/klook-affiliate-browser`。系統用排程前，請先向 Klook Affiliate 確認允許自動化匯出。

## 在執行排程的 Mac 設定一次

在 ActivityEvent 根目錄執行以下命令。登入和 runner 必須使用同一個 macOS 使用者。

```bash
python3 -m venv ~/.local/share/klook-coupons-venv
~/.local/share/klook-coupons-venv/bin/python -m pip install playwright==1.56.0
~/.local/share/klook-coupons-venv/bin/python -m playwright install chromium
~/.local/share/klook-coupons-venv/bin/python klook/coupons/download_coupons.py --login
```

登入後在優惠碼頁選「台灣」，看到「匯出」按鈕後回終端機按 Enter。接著測試背景下載。

```bash
~/.local/share/klook-coupons-venv/bin/python klook/coupons/download_coupons.py \
  --output /tmp/klook-affiliate-coupons.json
```

若登入到期或驗證頁出現，匯出會失敗並保留前一次 JSON。重新執行 `--login` 即可更新本機登入狀態。

## 啟用 GitHub Actions

1. 把 `download_coupons.py` 與 `import_coupons.py` 推送到 ActivityEvent 的 `main`。
2. 建立私有的排程 repo。用同一個 macOS 使用者註冊 self-hosted runner，加上 `klook-coupons` 標籤，並把 [workflow 範本](private-repo-workflow.yml) 放到私有 repo 的 `.github/workflows/klook-coupons.yml`。
3. 在私有 repo 設定 Actions variable `KLOOK_COUPON_PYTHON`，填上方虛擬環境 Python 的絕對路徑。設定 Actions secret `ACTIVITYEVENT_WRITE_TOKEN`，使用僅限 ActivityEvent repo、具有 Contents 讀寫權限的 fine-grained token。ActivityEvent 的分支規則也須允許這個帳號推送。
4. 先用 **Run workflow** 測試一次。成功後，每天台灣時間早上 8 點排程執行，只有資料變更時才會推送 `klook/coupons/affiliate_coupons.json`。請確認這份優惠碼資料可以公開，因為推送目標是公開的 ActivityEvent repo。

瀏覽器設定檔和原始 CSV 都留在本機。Mac 關機或 runner 未在線時，當次工作無法執行。
