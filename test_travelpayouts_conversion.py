import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import convert_travelpayouts as converter


class ConversionTests(unittest.TestCase):
    def test_market_destinations_preserve_product_dates_and_search_parameters(self):
        region = {'klookLocale': 'ja', 'currency': 'JPY', 'tripHost': 'jp.trip.com'}
        klook = converter.market_destination('https://www.klook.com/zh-TW/activity/9909-test/?date=2026-12-20&currency=TWD', region)
        self.assertIn('/ja/activity/9909-test/', klook)
        self.assertIn('date=2026-12-20', klook)
        self.assertIn('currency=JPY', klook)
        self.assertNotIn('TWD', klook)
        trip = converter.market_destination('https://tw.trip.com/flights/?dcity=TPE&acity=NRT&curr=TWD', region)
        self.assertIn('https://jp.trip.com/flights/', trip)
        self.assertIn('dcity=TPE', trip)
        self.assertIn('acity=NRT', trip)
        self.assertIn('curr=JPY', trip)

    def test_batches_separate_urls_that_become_identical_after_localization(self):
        region = {'klookLocale': 'ja', 'currency': 'JPY'}
        entries = [(str(index), {'destinationUrl': url}) for index, url in enumerate([
            'https://www.klook.com/zh-TW/activity/9909/',
            'https://www.klook.com/en/activity/9909/',
            'https://www.klook.com/en/activity/9910/',
        ])]
        groups = list(converter.batches(entries, 10, region))
        self.assertEqual([len(group) for group in groups], [1, 2])
        for group in groups:
            urls = [converter.market_destination(entry['destinationUrl'], region) for _, entry in group]
            self.assertEqual(len(urls), len(set(urls)))

    def fixture(self, root):
        (root / 'affiliate_config.json').write_text(json.dumps({'regions': {'TW': {}, 'JP': {}}}))
        catalog = {'version': 1, 'aliases': {}, 'links': {
            key: {'originalUrl': f'https://www.klook.com/activity/{key}',
                  'destinationUrl': f'https://www.klook.com/activity/{key}', 'markets': {}}
            for key in ('first', 'second')
        }}
        (root / 'affiliate_links.json').write_text(json.dumps(catalog))
        return catalog

    def args(self):
        return SimpleNamespace(market='TW', trs=617034, marker=801416, apply=True, batch_size=1, delay=1)

    def test_partial_failure_keeps_originals_and_other_markets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = self.fixture(root)
            original['links']['first']['markets']['JP'] = 'https://klook.tpk.lu/japan'
            (root / 'affiliate_links.json').write_text(json.dumps(original))
            def response(token, payload, delay, log):
                url = payload['links'][0]['url']
                success = url.endswith('/first')
                return {url: {'status': 'converted' if success else 'failed', 'url': 'https://klook.tpk.lu/first' if success else '', 'message': 'ok' if success else 'not brand link'}}
            with patch.object(converter, 'ROOT', root), patch.dict(os.environ, {'TRAVELPAYOUTS_TOKEN': 'test-token'}), patch.object(converter, 'request_links', side_effect=response), contextlib.redirect_stdout(io.StringIO()):
                converter.run(self.args())
            saved = json.loads((root / 'affiliate_links.json').read_text())
            self.assertEqual(saved['links']['first']['markets']['TW'], 'https://klook.tpk.lu/first')
            self.assertEqual(saved['links']['first']['markets']['JP'], 'https://klook.tpk.lu/japan')
            self.assertEqual(saved['links']['second'], original['links']['second'])
            folder = next((root / 'data/travelpayouts_runs').glob('*-TW'))
            self.assertEqual(json.loads((folder / 'affiliate_links.before.json').read_text()), original)
            self.assertNotIn('test-token', (folder / 'events.jsonl').read_text())
            summary = json.loads((folder / 'summary.json').read_text())
            self.assertEqual((summary['converted'], summary['failed']), (1, 1))

    def test_interruption_leaves_completed_batch_durable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            responses = [
                {'https://www.klook.com/activity/first': {'status': 'converted', 'url': 'https://klook.tpk.lu/first', 'message': 'ok'}},
                RuntimeError('interrupted'),
            ]
            with patch.object(converter, 'ROOT', root), patch.dict(os.environ, {'TRAVELPAYOUTS_TOKEN': 'test-token'}), patch.object(converter, 'request_links', side_effect=responses), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(RuntimeError):
                    converter.run(self.args())
            saved = json.loads((root / 'affiliate_links.json').read_text())
            self.assertIn('TW', saved['links']['first']['markets'])
            self.assertEqual(saved['links']['second']['markets'], {})

    def test_rate_limit_waits_retry_after(self):
        payload = {'trs': 617034, 'marker': 801416, 'shorten': True, 'links': [{'url': 'https://www.klook.com/activity/first', 'sub_id': 'first-TW'}]}
        body = {'code': 'success', 'result': {'trs': 617034, 'marker': 801416, 'links': [{'url': payload['links'][0]['url'], 'code': 'success', 'partner_url': 'https://klook.tpk.lu/first'}]}}
        response = io.BytesIO(json.dumps(body).encode())
        limited = urllib.error.HTTPError('https://api.travelpayouts.com', 429, 'limited', {'Retry-After': '2'}, None)
        with patch.object(converter.urllib.request, 'urlopen', side_effect=[limited, response]), patch.object(converter.time, 'sleep') as sleep:
            result = converter.request_links('test-token', payload, 1, lambda event: None)
        self.assertEqual(result[payload['links'][0]['url']]['status'], 'converted')
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2, 1])


if __name__ == '__main__':
    unittest.main()
