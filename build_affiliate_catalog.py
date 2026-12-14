#!/usr/bin/env python3
"""Build the shared booking-link catalog. Preview by default, --apply to save."""
import argparse
import hashlib
import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, parse_qs, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
TRACKING = {'aid', 'allianceid', 'sid', 'trip_sub1', 'trip_sub3', 'aff_label1', 'aff_label2'}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href')
            if href:
                self.urls.append(href)


def urls(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() not in {'img', 'image', 'heroimg', 'iconimg', 'bannerimg', 'deckbg', 'mapurl'}:
                yield from urls(item)
    elif isinstance(value, list):
        for item in value:
            yield from urls(item)
    elif isinstance(value, str):
        if '<a' in value.lower():
            parser = Links()
            parser.feed(value)
            yield from parser.urls
        elif value.startswith(('https://', 'http://')):
            yield value


def destination(raw):
    parsed = urlsplit(html.unescape(raw))
    host = (parsed.hostname or '').lower()
    if host == 'affiliate.klook.com':
        query = parse_qs(parsed.query)
        nested = urlsplit(query.get('k_site', [''])[0])
        if nested.hostname not in {'www.klook.com', 'klook.com'}:
            return None
        parsed = nested
        host = parsed.hostname
    if host not in {'www.klook.com', 'klook.com', 'trip.com'} and not host.endswith('.trip.com'):
        return None
    if parsed.scheme not in {'https', 'http'} or parsed.username or parsed.password:
        return None
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key.lower() not in TRACKING]
    return urlunsplit(parsed._replace(query=urlencode(query)))


def link_key(url):
    parsed = urlsplit(url)
    brand = 'klook' if 'klook.com' in parsed.hostname else 'trip'
    product = re.search(r'/activity/(\d+)', parsed.path)
    kind = 'activity-' + product[1] if product else ('hotel' if 'hotel' in parsed.path else 'booking')
    return f'{brand}-{kind}-{hashlib.sha256(url.encode()).hexdigest()[:12]}'


def validate(catalog, markets):
    if catalog.get('version') != 1 or not isinstance(catalog.get('links'), dict) or not isinstance(catalog.get('aliases'), dict):
        raise ValueError('對照表需包含 version=1、links 與 aliases')
    for key, entry in catalog['links'].items():
        if not re.fullmatch(r'[a-z0-9-]+', key) or not isinstance(entry, dict):
            raise ValueError('連結代號格式錯誤')
        for field in ('originalUrl', 'destinationUrl'):
            parsed = urlsplit(entry.get(field, ''))
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError(f'{key} 的 {field} 格式錯誤')
        if not isinstance(entry.get('markets'), dict):
            raise ValueError(f'{key} 缺少 markets')
        for market, url in entry['markets'].items():
            parsed = urlsplit(url) if isinstance(url, str) else urlsplit('')
            if market not in {*markets, 'DEFAULT'} or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError(f'{key} 的市場或推薦網址格式錯誤')
    for original, key in catalog['aliases'].items():
        if key not in catalog['links'] or not isinstance(original, str):
            raise ValueError('aliases 必須指向存在的連結代號')


def build(root):
    path = root / 'affiliate_links.json'
    catalog = json.loads(path.read_text()) if path.exists() else {'version': 1, 'links': {}, 'aliases': {}}
    files = 0
    occurrences = 0
    for path in sorted((root / 'content').glob('*/*.json')):
        if path.parent.name.startswith('_'):
            continue
        files += 1
        for raw in urls(json.loads(path.read_text())):
            raw = html.unescape(raw)
            target = destination(raw)
            if target is None:
                continue
            occurrences += 1
            key = link_key(target)
            catalog['links'].setdefault(key, {'originalUrl': raw, 'destinationUrl': target, 'markets': {}})
            if raw in catalog['aliases'] and catalog['aliases'][raw] != key:
                raise ValueError('舊網址已綁定另一個代號，請先確認 aliases')
            catalog['aliases'][raw] = key
    config = json.loads((root / 'affiliate_config.json').read_text())
    validate(catalog, config['regions'])
    return catalog, {'files': files, 'occurrences': occurrences, 'keys': len(catalog['links']), 'aliases': len(catalog['aliases'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    catalog, report = build(ROOT)
    if args.apply:
        path = ROOT / 'affiliate_links.json'
        pending = path.with_suffix('.json.tmp')
        pending.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n')
        pending.replace(path)
    print(json.dumps({'mode': 'saved' if args.apply else 'preview', **report}, ensure_ascii=False))


if __name__ == '__main__':
    main()
