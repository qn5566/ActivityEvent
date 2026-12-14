#!/usr/bin/env python3
"""從同一版中文與已發布譯文補回 CI 的翻譯對照表。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import translate


def collect_pairs(source, target, table, key=None):
    if isinstance(source, dict) and isinstance(target, dict):
        for field, value in source.items():
            if field in target:
                collect_pairs(value, target[field], table, field)
    elif isinstance(source, list) and isinstance(target, list):
        # 清單內的項目以官方 ID 配對，避免順序異動套到別筆譯文。
        id_field = next((field for field in ("AttractionID", "EventID", "RestaurantID")
                         if source and isinstance(source[0], dict) and field in source[0]), None)
        if id_field:
            targets = {item[id_field]: item for item in target
                       if isinstance(item, dict) and id_field in item}
            for item in source:
                if item.get(id_field) in targets:
                    collect_pairs(item, targets[item[id_field]], table, key)
        elif len(source) == len(target):
            for original, translated in zip(source, target):
                collect_pairs(original, translated, table, key)
    elif key in translate.TEXT_FIELDS and isinstance(source, str) and isinstance(target, str):
        if source.strip() and target.strip():
            table.setdefault(source, target)


def main():
    for folder in sys.argv[1:] or translate.LANGUAGES:
        table, path = translate.load_translations(folder)
        for source in translate.SOURCE_DIR.glob("*.json"):
            target = translate.DATA_DIR / folder / source.name
            if target.exists():
                collect_pairs(translate.read_json(source), translate.read_json(target), table)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
        print(f"{folder}: {len(table)} 筆既有翻譯")


if __name__ == "__main__":
    main()
