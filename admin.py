#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本機內容管理頁面（先支援 rankings.json）。

啟動後開啟瀏覽器 http://127.0.0.1:8765 即可檢視/編輯 content/<lang>/rankings.json。

用法
----
  python3 admin.py                 # 預設埠 8765
  python3 admin.py --port 9000     # 指定埠
  python3 admin.py --open          # 啟動後自動開啟瀏覽器

關閉方式：
  在執行該指令的終端機（Terminal）畫面中，按鍵盤快捷鍵 `Ctrl + C` 即可中斷並關閉伺服器。

API 寫入範圍：content/、klook/ 底下的 .json，以及根目錄設定白名單。
報導儲存另同步相鄰 taiwan-travel/data/editorial_reports/ 的固定語言副本；
/preview/ 只提供相鄰前端的網頁與靜態素材，讓編輯者檢視本機內容。
"""

import argparse
import copy
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

from admin_translation import AddedContentTranslator
from affiliate_config import apply_codes, save_codes, validate_config
from editorial_reports import prepare_reports
from michelin_articles import prepare_articles

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PORT = 8765
WEB_ROOT = os.path.realpath(os.path.join(HERE, '..', 'taiwan-travel'))

ALLOWED_DIRS = (
    os.path.join(HERE, "content"),
    os.path.join(HERE, "klook"),
)
ALLOWED_ROOT_FILES = {
    "links.json",
    "info.json",
    "affiliate_config.json",
    "affiliate_codes.json",
}

# 這些檔在 11 種語言間完全一樣（無翻譯），存檔時「整份」同步到其他語言。
SYNC_ALL_FILES = {"charter.json"}

SAVE_LOCK = threading.RLock()

JSON_INDENT = 2
JSON_ENSURE_ASCII = False


def resolve_json(rel):
    """把相對路徑解析成絕對路徑，只允許白名單內的 .json。不合規則回傳 None。"""
    if not rel or not rel.endswith(".json"):
        return None
    if rel in ALLOWED_ROOT_FILES:
        return os.path.join(HERE, rel)
    cand = os.path.normpath(os.path.join(HERE, rel))
    for d in ALLOWED_DIRS:
        if cand == d or cand.startswith(d + os.sep):
            return cand
    return None


def detect_format(raw):
    """偵測原始 JSON 格式：minified（單行）與縮排空格數。"""
    minified = raw.count("\n") <= 1
    indent = 2
    if not minified:
        for line in raw.split("\n")[1:]:
            stripped = line.lstrip(" ")
            if stripped and stripped[0] not in " \n":
                indent = len(line) - len(stripped)
                break
    return minified, indent


def dump_json(data, minified, indent):
    if minified:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(data, ensure_ascii=False, indent=indent)


def should_sync(key, value):
    """同步規則：http 開頭的字串，以及 links 內的 type 欄位。

    flight（themes.json 的 bookingCta.flight）例外：其 URL 依語言不同
    （出發城市 TPE/SIN/TYO/BKK…），故不做跨語言同步。
    """
    if key == "flight":
        return False
    if isinstance(value, str) and value.startswith("http"):
        return True
    if key == "type" and isinstance(value, str):
        return True
    return False


def sync_node(src, tgt, new_item=copy.deepcopy):
    """把 src 中應同步的欄位（http / type）就地合併進 tgt（並行結構）。

    列表長度也會對齊 src：多出的會刪除、少掉的會補上（深拷貝 src 的新增項），
    讓刪除/新增「景點」等清單項目時能同步到其他語言。
    """
    if isinstance(src, dict) and isinstance(tgt, dict):
        for key, sval in src.items():
            if should_sync(key, sval):
                tgt[key] = sval
            elif isinstance(sval, (dict, list)):
                if key not in tgt:
                    tgt[key] = new_item(sval)
                elif isinstance(tgt[key], (dict, list)):
                    sync_node(sval, tgt[key], new_item)
    elif isinstance(src, list) and isinstance(tgt, list):
        # Match stable identifiers before merging translated nested lists.
        for id_key in ('id', 'activityId', 'en', 'rank'):
            if src and all(isinstance(item, dict) and isinstance(item.get(id_key), (str, int))
                           and not isinstance(item.get(id_key), bool) for item in src + tgt):
                if len({item[id_key] for item in src}) == len(src) and len({item[id_key] for item in tgt}) == len(tgt):
                    tgt[:] = sync_by_id(src, tgt, id_key, new_item)
                    return
        for i, sval in enumerate(src):
            if i < len(tgt):
                sync_node(sval, tgt[i], new_item)
        if len(tgt) > len(src):
            del tgt[len(src):]
        elif len(tgt) < len(src):
            tgt.extend(new_item(item) for item in src[len(tgt):])


def sync_by_id(src, tgt, id_key='id', new_item=copy.deepcopy):
    """以固定 ID 對齊項目，新增／刪除時保留仍存在項目的翻譯與本體結構。"""
    existing = {item[id_key]: item for item in tgt if isinstance(item, dict) and id_key in item}
    result = []
    for item in src:
        translated = existing.get(item[id_key])
        if translated is None:
            translated = new_item(item)
        else:
            sync_node(item, translated, new_item)
        result.append(translated)
    return result


def sync_cafes(src, tgt, new_item=copy.deepcopy):
    return sync_by_id(src, tgt, new_item=new_item)


def sync_cafe_articles(src, tgt, new_item=copy.deepcopy):
    return sync_by_id(src, tgt, new_item=new_item)


def souvenir_item_key(item):
    # Existing editions have no item IDs; their original rank is stable across locales.
    return ('id', item['id']) if item.get('id') else ('rank', item['rank'])


def sync_souvenirs(src, tgt, new_item=copy.deepcopy):
    categories = {category['id']: category for category in tgt}
    result = []
    for category in src:
        translated = categories.get(category['id'])
        if translated is None:
            result.append(new_item(category))
            continue
        sync_node({key: value for key, value in category.items() if key != 'items'}, translated, new_item)
        existing = {souvenir_item_key(item): item for item in translated.get('items', [])}
        items = []
        for item in category['items']:
            translated_item = existing.get(souvenir_item_key(item))
            if translated_item is None:
                translated_item = new_item(item)
            else:
                sync_node(item, translated_item, new_item)
            items.append(translated_item)
        translated['items'] = items
        result.append(translated)
    return result


def validate_souvenirs(data):
    if not isinstance(data, list):
        raise ValueError('伴手禮資料必須為陣列')
    categories = set()
    for category in data:
        if not isinstance(category, dict) or not isinstance(category.get('id'), str) or not category['id'].strip():
            raise ValueError('分類須有非空白的 ID')
        if category['id'] in categories:
            raise ValueError('分類 ID 不可重複')
        categories.add(category['id'])
        if not isinstance(category.get('items'), list):
            raise ValueError('分類商品必須為陣列')
        keys = set()
        for item in category['items']:
            if not isinstance(item, dict) or type(item.get('rank')) is not int or item['rank'] < 1:
                raise ValueError('商品 rank 必須為正整數')
            if 'id' in item and (not isinstance(item['id'], str) or not item['id'].strip()):
                raise ValueError('商品 ID 不可空白')
            key = souvenir_item_key(item)
            if key in keys:
                raise ValueError('同分類商品識別不可重複')
            keys.add(key)


def validate_michelin(data):
    if not isinstance(data, dict) or any(not isinstance(data.get(group), list) for group in ('stars', 'bib')):
        raise ValueError('米其林資料必須包含 stars 與 bib 陣列')
    ids = set()
    for group in ('stars', 'bib'):
        for item in data[group]:
            if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id'].strip():
                raise ValueError('餐廳須有非空白的 ID')
            if item['id'] in ids:
                raise ValueError('餐廳 ID 不可重複')
            ids.add(item['id'])
    # Directory changes propagate to all locales. Keep linked articles valid there too.
    content_root = os.path.join(HERE, 'content')
    for language in sorted(os.listdir(content_root)):
        directory_path = os.path.join(content_root, language, 'michelin.json')
        article_path = os.path.join(content_root, language, 'michelin_articles.json')
        if not os.path.isfile(directory_path) or not os.path.isfile(article_path):
            continue
        with open(directory_path, encoding='utf-8') as fh:
            existing = json.load(fh)
        removed = {r['id'] for group in ('stars', 'bib') for r in existing.get(group, [])} - ids
        with open(article_path, encoding='utf-8') as fh:
            articles = json.load(fh)
        if any(article.get('restaurantId') in removed for article in articles):
            raise ValueError('無法刪除餐廳：%s 語言仍有對應文章，請先刪除文章並存檔' % language)


def sync_to_other_langs(rel, data, translator=None):
    """同步新增／刪除與共用欄位，僅翻譯新項目，保留既有譯文。"""
    if not rel.startswith("content/"):
        return []
    parts = rel.split("/")
    if len(parts) != 3:
        return []
    _, lang, filename = parts
    synced = []
    content_root = os.path.join(HERE, "content")
    for other_lang in sorted(os.listdir(content_root)):
        if other_lang == lang or other_lang == "_translations":
            continue
        target_dir = os.path.join(content_root, other_lang)
        if not os.path.isdir(target_dir):
            continue
        try:
            target_path = os.path.join(target_dir, filename)
            if not os.path.isfile(target_path):
                raw = "[]" if isinstance(data, list) else "{}"
            else:
                with open(target_path, encoding="utf-8") as fh:
                    raw = fh.read()
            try:
                target_data = json.loads(raw)
            except Exception as exc:  # noqa: BLE001
                raise ValueError("目標 JSON 無法讀取：%s" % exc) from exc
            original_target = copy.deepcopy(target_data)
            minified, indent = detect_format(raw)
            new_item = (lambda item: translator.translate(item, other_lang)) if translator else copy.deepcopy
            if filename in ("editorial_reports.json", "michelin_articles.json"):
                existing = {item["id"]: item for item in target_data}
                target_data = [existing[item["id"]] if item["id"] in existing else new_item(item) for item in data]
                for item in target_data:
                    item["language"] = other_lang
                    if item["id"] not in existing:
                        prepare_reports([item], other_lang)
                if filename == "editorial_reports.json":
                    prepare_reports(copy.deepcopy(target_data), other_lang)
                else:
                    with open(os.path.join(target_dir, "michelin.json"), encoding="utf-8") as fh:
                        prepare_articles(copy.deepcopy(target_data), other_lang, json.load(fh))
            elif filename == "cafes.json":
                target_data = sync_cafes(data, target_data, new_item)
            elif filename == "cafe_articles.json":
                target_data = sync_cafe_articles(data, target_data, new_item)
            elif filename in ("blog.json", "themes.json", "theme_grid.json"):
                target_data = sync_by_id(data, target_data, new_item=new_item)
            elif filename == "activities.json":
                target_data = sync_by_id(data, target_data, 'activityId', new_item)
            elif filename == "souvenirs.json":
                target_data = sync_souvenirs(data, target_data, new_item)
            elif filename == "michelin.json":
                for group in ('stars', 'bib'):
                    target_data[group] = sync_by_id(data[group], target_data.get(group, []), new_item=new_item)
            elif filename in SYNC_ALL_FILES:
                target_data = copy.deepcopy(data)
            else:
                sync_node(data, target_data, new_item)
            if target_data == original_target and os.path.isfile(target_path):
                continue
            tmp = target_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(dump_json(target_data, minified, indent) + "\n")
            os.replace(tmp, target_path)
            synced.append("content/%s/%s" % (other_lang, filename))
            if filename in ("editorial_reports.json", "michelin_articles.json"):
                mirror_report_snapshot(other_lang, target_data, filename[:-5])
        except Exception as exc:
            if translator is None:
                raise
            translator.warnings.append('%s 同步未完成：%s' % (other_lang, exc))
    return synced


def list_files():
    """回傳 {相對資料夾: [files]} 清單，供前端下拉選單使用。"""
    result = {}
    content_root = os.path.join(HERE, "content")
    if os.path.isdir(content_root):
        for lang in sorted(os.listdir(content_root)):
            if lang == "_translations":
                continue
            lang_dir = os.path.join(content_root, lang)
            if not os.path.isdir(lang_dir):
                continue
            files = sorted(
                f for f in os.listdir(lang_dir)
                if f.endswith(".json") and os.path.isfile(os.path.join(lang_dir, f))
            )
            if files:
                result["content/" + lang] = files
    klook_root = os.path.join(HERE, "klook")
    if os.path.isdir(klook_root):
        files = sorted(
            f for f in os.listdir(klook_root)
            if f.endswith(".json") and os.path.isfile(os.path.join(klook_root, f))
        )
        if files:
            result["klook"] = files
    result["."] = sorted(ALLOWED_ROOT_FILES)
    return result


def mirror_report_snapshot(language, data, collection='editorial_reports'):
    """Keep the sibling frontend's local preview in sync when that checkout exists."""
    if not language.isalpha() or not os.path.isfile(os.path.join(WEB_ROOT, 'journals.html')):
        return False
    if collection not in ('editorial_reports','michelin_articles'):
        raise ValueError('Unknown article collection')
    folder = os.path.join(WEB_ROOT, 'data', collection)
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, language + '.json')
    with open(target + '.tmp', 'w', encoding='utf-8') as fh:
        fh.write(dump_json(data, False, JSON_INDENT) + '\n')
    os.replace(target + '.tmp', target)
    return True


class Handler(BaseHTTPRequestHandler):
    server_version = "ActivityEventAdmin/1.0"

    def _send(self, code, payload, ctype="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/" or path == "/admin.html":
            return self._serve_index()
        if path in ("/cafe-menu-html.js", "/cafe-menu-editor.js", "/editorial-report-editor.js"):
            with open(os.path.join(HERE, path[1:]), "rb") as fh:
                return self._send(200, fh.read(), "text/javascript; charset=utf-8")
        if path.startswith('/preview/'):
            relative = unquote(path[len('/preview/'):]) or 'journals.html'
            target = os.path.realpath(os.path.join(WEB_ROOT, relative))
            if not target.startswith(WEB_ROOT + os.sep) or not os.path.isfile(target):
                return self._send(404, {'error': '預覽檔案不存在'})
            allowed = {'.html', '.js', '.css', '.json', '.png', '.jpg', '.jpeg', '.webp', '.svg', '.ico', '.woff', '.woff2', '.gif'}
            if os.path.splitext(target)[1].lower() not in allowed:
                return self._send(404, {'error': '不支援的預覽檔案'})
            with open(target, 'rb') as fh:
                body = fh.read()
            if target.endswith('.html'):
                body = body.replace(b'<head>', b'<head><script>window.CONTENT_BASE_URL="/content";</script>', 1)
            return self._send(200, body, mimetypes.guess_type(target)[0] or 'application/octet-stream')
        if path.startswith('/content/'):
            rel = unquote(path[1:])
            parts = rel.split('/')
            if len(parts) != 3 or parts[1].startswith('_'):
                return self._send(404, {'error': 'not found'})
            target = resolve_json(rel)
            if target and os.path.isfile(target):
                with open(target, 'rb') as fh:
                    return self._send(200, fh.read())
            return self._send(404, {'error': 'not found'})
        if path == "/api/files":
            return self._send(200, list_files())
        if path == "/api/file":
            qs = parse_qs(parsed.query)
            rel = qs.get("path", [""])[0]
            abs_path = resolve_json(rel)
            if not abs_path:
                return self._send(400, {"error": "不允許的路徑：%s" % rel})
            if not os.path.isfile(abs_path):
                return self._send(404, {"error": "檔案不存在：%s" % rel})
            try:
                with open(abs_path, encoding="utf-8") as fh:
                    data = json.load(fh)
            except Exception as exc:  # noqa: BLE001
                return self._send(500, {"error": "讀取失敗：%s" % exc})
            return self._send(200, {"path": rel, "data": data})
        if path == "/api/links":
            abs_path = os.path.join(HERE, "links.json")
            try:
                with open(abs_path, encoding="utf-8") as fh:
                    return self._send(200, json.load(fh))
            except Exception as exc:  # noqa: BLE001
                return self._send(500, {"error": str(exc)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        # Translation and file writes must not race another save.
        with SAVE_LOCK:
            self._save_request()

    def _save_request(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/file":
            qs = parse_qs(parsed.query)
            rel = qs.get("path", [""])[0]
            abs_path = resolve_json(rel)
            if not abs_path:
                return self._send(400, {"error": "不允許的路徑：%s" % rel})
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                return self._send(400, {"error": "JSON 解析失敗：%s" % exc})
            if rel in {"affiliate_config.json", "affiliate_codes.json"}:
                config_path = os.path.join(HERE, "affiliate_config.json")
                try:
                    if rel == "affiliate_codes.json":
                        save_codes(HERE, data)
                        return self._send(200, {"ok": True, "path": rel, "synced": []})
                    validate_config(data)
                    with open(os.path.join(HERE, "affiliate_codes.json"), encoding="utf-8") as fh:
                        codes = json.load(fh)
                    if apply_codes(data, codes) != data:
                        raise ValueError("追蹤代號與平台網址請在 affiliate_codes.json 修改")
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                except OSError as exc:
                    return self._send(500, {"error": "分潤設定讀寫失敗：%s" % exc})
            if rel.startswith('content/') and rel.endswith('/editorial_reports.json'):
                try:
                    prepare_reports(data, rel.split('/')[1])
                except ValueError as exc:
                    return self._send(400, {'error': str(exc)})
            if rel.startswith('content/') and rel.endswith('/michelin_articles.json'):
                try:
                    language=rel.split('/')[1]
                    restaurant_path=os.path.join(HERE,'content',language,'michelin.json')
                    if not os.path.isfile(restaurant_path):restaurant_path=os.path.join(HERE,'content','en','michelin.json')
                    with open(restaurant_path,encoding='utf-8') as fh:restaurants=json.load(fh)
                    prepare_articles(data,language,restaurants)
                except (ValueError,OSError) as exc:
                    return self._send(400,{'error':str(exc)})
            if rel.startswith('content/') and rel.endswith('/michelin.json'):
                try:
                    validate_michelin(data)
                except (ValueError, OSError) as exc:
                    return self._send(400, {'error': str(exc)})
            if rel.startswith('content/') and rel.endswith('/activities.json'):
                if not isinstance(data, list) or any(
                    not isinstance(activity, dict)
                    or not isinstance(activity.get('activityId'), str) or not activity['activityId'].strip()
                    or not isinstance(activity.get('name'), str) or not activity['name'].strip()
                    for activity in data
                ):
                    return self._send(400, {'error': '活動資料必須為陣列，且每筆須有非空白的 activityId 與名稱'})
                if len({activity['activityId'] for activity in data}) != len(data):
                    return self._send(400, {'error': '活動 ID 不可重複'})
            if rel.startswith('content/') and rel.endswith('/souvenirs.json'):
                try:
                    validate_souvenirs(data)
                except ValueError as exc:
                    return self._send(400, {'error': str(exc)})
            if rel.startswith('content/') and rel.endswith('/themes.json'):
                if not isinstance(data, list) or any(
                    not isinstance(theme, dict) or not isinstance(theme.get('id'), str)
                    or not theme['id'].strip()
                    or any(not isinstance(theme.get(key, []), list) for key in ('subCategories', 'experiences', 'itineraries', 'spots'))
                    or not isinstance(theme.get('bookingCta', {}), dict)
                    for theme in data
                ):
                    return self._send(400, {'error': '主題須有非空白的 ID，分類、體驗、行程與景點須為陣列，預訂連結須為物件'})
                if len({theme['id'] for theme in data}) != len(data):
                    return self._send(400, {'error': '主題 ID 不可重複'})
            if rel.startswith("content/") and rel.endswith("/cafes.json"):
                if not isinstance(data, list) or any(
                    not isinstance(cafe, dict) or not isinstance(cafe.get("id"), str)
                    or not cafe["id"].strip() for cafe in data
                ):
                    return self._send(400, {"error": "咖啡店資料必須為陣列，且每筆須有非空白的 ID"})
                if len({cafe["id"] for cafe in data}) != len(data):
                    return self._send(400, {"error": "咖啡店 ID 不可重複"})
            if rel.startswith("content/") and rel.split('/')[-1] in ('cafe_articles.json', 'blog.json'):
                if not isinstance(data, list) or any(
                    not isinstance(art, dict) or not isinstance(art.get("id"), str)
                    or not art["id"].strip() for art in data
                ):
                    return self._send(400, {"error": "文章資料必須為陣列，且每筆須有非空白的 ID"})
                if len({art["id"] for art in data}) != len(data):
                    return self._send(400, {"error": "文章 ID 不可重複"})
            try:
                with open(abs_path, encoding="utf-8") as fh:
                    orig_raw = fh.read()
                minified, indent = detect_format(orig_raw)
            except Exception:  # noqa: BLE001
                minified, indent = False, JSON_INDENT
            try:
                tmp = abs_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(dump_json(data, minified, indent) + "\n")
                os.replace(tmp, abs_path)
            except Exception as exc:  # noqa: BLE001
                return self._send(500, {"error": "寫入失敗：%s" % exc})
            translator = AddedContentTranslator(HERE, rel)
            sync_warning = None
            try:
                synced = sync_to_other_langs(rel, data, translator)
            except Exception as exc:  # noqa: BLE001
                synced = []
                sync_warning = "來源已儲存，但多語同步未完成：%s" % exc
                sys.stderr.write("[admin] 同步失敗：%s\n" % exc)
            response = {"ok": True, "path": rel, "synced": synced}
            warnings = ([sync_warning] if sync_warning else []) + translator.warnings
            if warnings:
                response["syncWarning"] = "來源已儲存；" + "；".join(warnings)
            if rel.startswith('content/') and rel.split('/')[-1] in ('editorial_reports.json','michelin_articles.json'):
                try:
                    response['snapshotUpdated'] = mirror_report_snapshot(rel.split('/')[1], data, rel.split('/')[-1][:-5])
                except OSError as exc:
                    response['snapshotWarning'] = '後台已儲存，本機前端副本更新失敗：%s' % exc
            return self._send(200, response)
        return self._send(404, {"error": "not found"})

    def _serve_index(self):
        html_path = os.path.join(HERE, "admin.html")
        if not os.path.isfile(html_path):
            return self._send(404, {"error": "找不到 admin.html"})
        with open(html_path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write("[admin] %s\n" % (fmt % args))


def main():
    parser = argparse.ArgumentParser(description="本機內容管理頁面")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="啟動後自動開啟瀏覽器")
    args = parser.parse_args()

    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = "http://127.0.0.1:%d" % args.port
    print("ActivityEvent 管理頁面已啟動：%s" % url)
    print("按 Ctrl-C 結束。")
    if args.open:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")


if __name__ == "__main__":
    main()
