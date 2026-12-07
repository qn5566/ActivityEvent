#!/usr/bin/env python3
"""Download the Taiwan coupon export using a local Klook browser profile."""

import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import Error, sync_playwright

from import_coupons import read_coupons, write_snapshot


COUPON_URL = "https://affiliate.klook.com/zh-TW/my_ads/ad_promo_code"
PROFILE_DIRECTORY = Path.home() / ".local" / "share" / "klook-affiliate-browser"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--login", action="store_true", help="開啟瀏覽器，手動登入或重新驗證")
    parser.add_argument("--output", type=Path, help="輸出的優惠碼 JSON")
    args = parser.parse_args()
    if args.login == (args.output is not None):
        parser.error("請指定 --login 或 --output，其中一項即可")
    if not args.login and not PROFILE_DIRECTORY.is_dir():
        parser.exit(1, "請先在 runner 主機執行 --login，建立本機登入狀態。\n")

    try:
        PROFILE_DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch_persistent_context(
                str(PROFILE_DIRECTORY), headless=not args.login, accept_downloads=True,
                locale="zh-TW", timezone_id="Asia/Taipei",
            )
            try:
                page = browser.pages[0] if browser.pages else browser.new_page()
                page.goto(COUPON_URL, wait_until="domcontentloaded", timeout=45_000)
                if args.login:
                    input("請在瀏覽器登入 Klook。看到優惠碼頁面後，回到終端機按 Enter。")
                    page.goto(COUPON_URL, wait_until="domcontentloaded", timeout=45_000)
                export = page.get_by_text("匯出", exact=True)
                export.wait_for(state="visible", timeout=20_000)
                if not args.login:
                    page.get_by_text("台灣", exact=True).wait_for(state="visible", timeout=10_000)
                    with page.expect_download(timeout=45_000) as pending:
                        export.click(timeout=10_000)
                    with TemporaryDirectory() as directory:
                        source = Path(directory) / "affiliate_coupons.csv"
                        pending.value.save_as(source)
                        coupons = read_coupons(source)
            finally:
                browser.close()
        if not args.login:
            write_snapshot(coupons, args.output)
            print(f"已更新 {len(coupons)} 筆優惠碼")
    except (OSError, ValueError, csv.Error, EOFError, Error) as exc:
        # Browser errors can include URLs from account or authentication pages.
        if isinstance(exc, Error):
            parser.exit(1, "無法匯出台灣優惠碼。請在 runner 主機確認登入、台灣篩選和匯出按鈕。\n")
        parser.exit(1, f"優惠碼更新失敗：{exc}\n")


if __name__ == "__main__":
    main()
