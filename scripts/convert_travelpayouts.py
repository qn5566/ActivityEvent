#!/usr/bin/env python3
"""Generate a market's catalog links locally, with backups, logs and resumable caching."""
import argparse
import csv
import email.utils
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from build_affiliate_catalog import validate

ENDPOINT = 'https://api.travelpayouts.com/links/v1/create'


def market_destination(url, region):
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key.lower() not in {'currency', 'curr'}]
    if host in {'www.klook.com', 'klook.com'} and region.get('klookLocale'):
        path = re.sub(r'^/(zh-TW|zh-HK|zh-CN|en-US|en-SG|en|ja|ko|th|vi|id|ms)(?=/|$)', '', parsed.path)
        parsed = parsed._replace(path='/' + region['klookLocale'] + (path or '/'))
        query.append(('currency', region['currency']))
    elif (host == 'trip.com' or host.endswith('.trip.com')) and region.get('currency'):
        parsed = parsed._replace(netloc=region.get('tripHost') or host)
        query.append(('curr', region['currency']))
    else:
        return url
    return urlunsplit(parsed._replace(query=urlencode(query)))


def batches(entries, size, region):
    batch = []
    targets = set()
    for key, entry in entries:
        target = market_destination(entry['destinationUrl'], region)
        if batch and (len(batch) >= size or target in targets):
            yield batch
            batch, targets = [], set()
        batch.append((key, entry))
        targets.add(target)
    if batch:
        yield batch


def write_json(path, value):
    with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write('\n')
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def request_links(token, payload, delay, log):
    for attempt in range(5):
        time.sleep(delay)
        request = urllib.request.Request(ENDPOINT, data=json.dumps(payload).encode(), method='POST', headers={
            'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Access-Token': token,
        })
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                body = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 400):
                raise RuntimeError(f'API 設定或權限錯誤（HTTP {error.code}），請檢查 Token、trs 與 Marker。') from None
            if error.code != 429 and error.code < 500:
                raise RuntimeError(f'API 請求失敗（HTTP {error.code}）。') from None
            retry = error.headers.get('Retry-After', '')
            try:
                seconds = int(retry)
            except ValueError:
                try:
                    seconds = email.utils.parsedate_to_datetime(retry).timestamp() - time.time()
                except (ValueError, TypeError):
                    seconds = (attempt + 1) * 15
            seconds = max(1, seconds)
            log({'event': 'retry', 'http': error.code, 'seconds': seconds})
            time.sleep(seconds)
            continue
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            log({'event': 'retry', 'message': '網路或回應格式異常', 'attempt': attempt + 1})
            time.sleep((attempt + 1) * 5)
            continue
        result = body.get('result', {}) if isinstance(body, dict) else {}
        if not isinstance(body, dict) or not isinstance(result, dict) or body.get('code') != 'success' or result.get('trs') != payload['trs'] or result.get('marker') != payload['marker']:
            raise RuntimeError('API 回應的專案、Marker 或狀態與請求不符。')
        expected = {link['url'] for link in payload['links']}
        converted = {}
        for item in result.get('links', []):
            url = item.get('url')
            if url not in expected or url in converted:
                raise RuntimeError('API 回應的網址無法唯一對應請求。')
            partner = item.get('partner_url', '')
            parsed = urlsplit(partner)
            success = item.get('code') == 'success' and parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username and not parsed.password and partner != url
            converted[url] = {
                'status': 'converted' if success else 'failed',
                'url': partner if success else '',
                'message': '已產生推薦連結' if success else (item.get('message') or '品牌或網址無法轉換'),
            }
        if set(converted) != expected:
            raise RuntimeError('API 未完整回傳所有網址，已保留先前批次進度。')
        return converted
    raise RuntimeError('API 連續暫時性失敗，已保留快取及先前批次進度。')


def run(args):
    path = ROOT / 'affiliate_links.json'
    original = path.read_bytes()
    catalog = json.loads(original)
    config = json.loads((ROOT / 'affiliate_config.json').read_text())
    validate(catalog, config['regions'])
    if args.market not in config['regions']:
        raise ValueError('請使用設定中存在的市場代號。')
    region = config['regions'][args.market]
    pending = [(key, entry) for key, entry in catalog['links'].items() if not entry['markets'].get(args.market)]
    print(json.dumps({'mode': 'apply' if args.apply else 'preview', 'market': args.market, 'total': len(catalog['links']), 'pending': len(pending), 'batch_size': args.batch_size, 'delay': args.delay}), flush=True)
    if not args.apply:
        return
    token = os.environ.get('TRAVELPAYOUTS_TOKEN', '').strip()
    if not token or not args.trs or not args.marker or args.trs < 1 or args.marker < 1:
        raise ValueError('請設定環境變數 TRAVELPAYOUTS_TOKEN，並提供 --trs 與 --marker。')
    state = ROOT / 'data' / 'travelpayouts_runs'
    state.mkdir(parents=True, exist_ok=True)
    with (state / 'convert.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('已有本機轉換工作正在執行。') from None
        stamp = datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y%m%d-%H%M%S-%f')
        folder = state / f'{stamp}-{args.market}'
        folder.mkdir()
        (folder / 'affiliate_links.before.json').write_bytes(original)
        db = sqlite3.connect(state / 'cache.sqlite')
        db.execute('CREATE TABLE IF NOT EXISTS links (cache_key TEXT PRIMARY KEY, partner_url TEXT NOT NULL)')
        records = []
        for key, entry in catalog['links'].items():
            if entry['markets'].get(args.market):
                records.append({'key': key, 'destination': entry['destinationUrl'], 'market': args.market, 'status': 'existing', 'url': entry['markets'][args.market], 'message': '已有市場推薦網址'})

        def log(event):
            with (folder / 'events.jsonl').open('a') as output:
                output.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(), **event}, ensure_ascii=False) + '\n')

        def report():
            with (folder / 'report.csv').open('w', encoding='utf-8-sig', newline='') as output:
                fields = ['key', 'destination', 'market', 'status', 'url', 'message']
                writer = csv.DictWriter(output, fieldnames=fields)
                writer.writeheader()
                writer.writerows(records)
            summary = {status: sum(row['status'] == status for row in records) for status in ('existing', 'converted', 'failed', 'changed')}
            summary.update({'market': args.market, 'trs': args.trs, 'marker': args.marker, 'total': len(catalog['links']), 'processed': len(records), 'source_sha256': hashlib.sha256(original).hexdigest(), 'folder': str(folder)})
            write_json(folder / 'summary.json', summary)
            return summary

        try:
            offset = 0
            for batch in batches(pending, args.batch_size, region):
                results = {}
                cache_keys = {}
                network = []
                for key, entry in batch:
                    target = market_destination(entry['destinationUrl'], region)
                    fingerprint = json.dumps([args.trs, args.marker, args.market, key, target])
                    cache_key = hashlib.sha256(fingerprint.encode()).hexdigest()
                    cache_keys[key] = cache_key
                    cached = db.execute('SELECT partner_url FROM links WHERE cache_key=?', (cache_key,)).fetchone()
                    if cached:
                        results[target] = {'status': 'converted', 'url': cached[0], 'message': '沿用成功快取'}
                    else:
                        network.append({'url': target, 'sub_id': f'{key}-{args.market}'})
                if network:
                    log({'event': 'request', 'count': len(network), 'offset': offset})
                    results.update(request_links(token, {'trs': args.trs, 'marker': args.marker, 'shorten': True, 'links': network}, args.delay, log))
                current_bytes = path.read_bytes()
                current = json.loads(current_bytes)
                batch_records = []
                for key, entry in batch:
                    target = market_destination(entry['destinationUrl'], region)
                    result = dict(results[target])
                    fresh = current['links'].get(key)
                    if fresh is None or fresh.get('destinationUrl') != entry['destinationUrl'] or fresh.get('markets', {}).get(args.market):
                        result = {'status': 'changed', 'url': '', 'message': '執行期間已有修改，保留目前設定'}
                    elif result['status'] == 'converted':
                        fresh['markets'][args.market] = result['url']
                        db.execute('INSERT OR REPLACE INTO links VALUES (?,?)', (cache_keys[key], result['url']))
                    record = {'key': key, 'destination': target, 'market': args.market, **result}
                    batch_records.append(record)
                db.commit()
                validate(current, config['regions'])
                if path.read_bytes() != current_bytes:
                    raise RuntimeError('對照表在寫入前被其他程式修改，請重新執行以沿用快取。')
                write_json(path, current)
                records.extend(batch_records)
                for record in batch_records:
                    log({'event': 'result', **record})
                summary = report()
                print(json.dumps(summary, ensure_ascii=False), flush=True)
                offset += len(batch)
        finally:
            summary = report()
            db.close()
        print(json.dumps({'complete': True, **summary}, ensure_ascii=False), flush=True)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--market', default='TW')
    parser.add_argument('--all-markets', action='store_true')
    parser.add_argument('--trs', type=int)
    parser.add_argument('--marker', type=int)
    parser.add_argument('--batch-size', type=int, default=3)
    parser.add_argument('--delay', type=float, default=10)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 10 or args.delay < 1:
        parser.error('每批網址數需為 1–10，延遲至少 1 秒。')
    if not args.all_markets:
        run(args)
        return
    config = json.loads((ROOT / 'affiliate_config.json').read_text())
    summaries = []
    for market in config['regions']:
        args.market = market
        summary = run(args)
        if summary:
            summaries.append(summary)
    if args.apply:
        stamp = datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y%m%d-%H%M%S-%f')
        folder = ROOT / 'data' / 'travelpayouts_runs' / f'{stamp}-ALL'
        folder.mkdir()
        write_json(folder / 'summary.json', {'markets': summaries})
        with (folder / 'report.csv').open('w', encoding='utf-8-sig', newline='') as output:
            writer = None
            for summary in summaries:
                with (Path(summary['folder']) / 'report.csv').open(encoding='utf-8-sig', newline='') as source:
                    reader = csv.DictReader(source)
                    if writer is None:
                        writer = csv.DictWriter(output, fieldnames=reader.fieldnames)
                        writer.writeheader()
                    writer.writerows(reader)
        print(json.dumps({'all_markets_complete': True, 'folder': str(folder)}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
