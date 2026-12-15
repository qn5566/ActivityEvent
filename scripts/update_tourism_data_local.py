#!/usr/bin/env python3
"""下載觀光署三個資料集，只在內容變更時更新本機 data/。"""

import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BASE_URL = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw"
DATASETS = {
    "Attraction": ["AttractionList.json", "AttractionFeeList.json", "AttractionServiceTimeList.json"],
    "Event": ["EventList.json"],
    "Restaurant": ["RestaurantList.json"],
}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def download(kind, destination):
    url = f"{BASE_URL}/{kind}-json.zip"
    request = urllib.request.Request(url, headers={"User-Agent": "ActivityEvent-local-updater/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as output:
        shutil.copyfileobj(response, output)


def extract(kind, archive_path):
    with zipfile.ZipFile(archive_path) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"{archive_path} 內容損壞")
        members = {}
        for name in archive.namelist():
            filename = name.rsplit("/", 1)[-1]
            if filename in DATASETS[kind]:
                if filename in members:
                    raise ValueError(f"{archive_path} 有重複的 {filename}")
                members[filename] = name
        missing = set(DATASETS[kind]) - set(members)
        if missing:
            raise ValueError(f"{archive_path} 缺少 {', '.join(sorted(missing))}")
        for filename, member in members.items():
            document = json.loads(archive.read(member).decode("utf-8-sig"))
            target = DATA / "zh" / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    DATA.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="activityevent-update-") as temporary:
        temporary_dir = Path(temporary)
        changed = []
        for kind in DATASETS:
            filename = f"{kind}-json.zip"
            incoming = temporary_dir / filename
            print(f"下載 {filename} ...")
            download(kind, incoming)
            with zipfile.ZipFile(incoming) as archive:
                if archive.testzip() is not None:
                    raise ValueError(f"{filename} 內容損壞")
            current = DATA / filename
            if current.exists() and digest(current) == digest(incoming):
                print(f"  {filename} 沒有更新")
                continue
            incoming.replace(current)
            extract(kind, current)
            changed.append(filename)
            print(f"  {filename} 已更新並解壓縮")
        print("完成。" if changed else "三個資料集都沒有新版本。")


if __name__ == "__main__":
    main()
