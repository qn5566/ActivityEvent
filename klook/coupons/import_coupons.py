#!/usr/bin/env python3
"""Convert a Klook Affiliate coupon export into a JSON snapshot."""

import argparse
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


COLUMNS = {
    "優惠碼": "code",
    "優惠折扣": "discount",
    "優惠碼說明": "description",
    "聯合行銷夥伴說明": "affiliateDescription",
    "適用平台": "platform",
    "領取起始時間": "claimStartsAt",
    "請於前領取": "claimEndsAt",
    "有效期限：": "expiresAt",
    "時區": "timezone",
    "服務條款": "terms",
    "適用居民": "eligibleResidents",
    "不適用居民": "excludedResidents",
    "不適用商品": "excludedProducts",
}


def read_coupons(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not COLUMNS.keys() <= set(headers):
            raise ValueError("CSV 欄位與 Klook 優惠碼匯出格式不符")
        coupons = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV 第 {reader.line_num} 行欄位數不符")
            coupon = {name: row[header].strip() for header, name in COLUMNS.items()}
            offset = re.fullmatch(r"GMT\s*([+-][0-9]{2}:[0-9]{2})", coupon["timezone"])
            if not coupon["code"] or not offset:
                raise ValueError(f"CSV 第 {reader.line_num} 行缺少優惠碼或有效時區")
            for key in ("claimStartsAt", "claimEndsAt", "expiresAt"):
                relative_expiry = re.fullmatch(r"兌換後\s*([0-9]+)\s*天", coupon[key])
                if key == "expiresAt" and relative_expiry:
                    coupon["validityAfterRedemptionDays"] = int(relative_expiry[1])
                    coupon[key] = None
                    continue
                try:
                    coupon[key] = datetime.strptime(
                        coupon[key] + offset[1], "%Y-%m-%d %H:%M:%S%z"
                    ).isoformat()
                except ValueError as exc:
                    raise ValueError(f"CSV 第 {reader.line_num} 行日期格式錯誤：{key}") from exc
            coupons.append(coupon)
    if not coupons:
        raise ValueError("CSV 沒有優惠碼資料")
    return coupons


def write_snapshot(coupons, destination):
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            json.dump({"coupons": coupons}, output, ensure_ascii=False, indent=2)
            output.write("\n")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Klook 匯出的 CSV")
    parser.add_argument("output", type=Path, help="輸出的 JSON 檔案")
    args = parser.parse_args()
    try:
        if args.source.resolve() == args.output.resolve():
            raise ValueError("CSV 和 JSON 必須使用不同檔案")
        coupons = read_coupons(args.source)
        write_snapshot(coupons, args.output)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"匯入失敗：{exc}\n")
    print(f"已匯入 {len(coupons)} 筆優惠碼至 {args.output}")


if __name__ == "__main__":
    main()
