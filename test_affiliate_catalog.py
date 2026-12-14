import json
import tempfile
import unittest
from pathlib import Path

from build_affiliate_catalog import build, destination, link_key


class CatalogTests(unittest.TestCase):
    def test_duplicate_languages_keep_overrides_and_exclude_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'affiliate_config.json').write_text(json.dumps({'regions': {'TW': {}, 'JP': {}}}))
            url = 'https://www.klook.com/zh-TW/activity/9909-test/?aid=123'
            for language in ('zh', 'en', '_translations'):
                folder = root / 'content' / language
                folder.mkdir(parents=True)
                (folder / 'blog.json').write_text(json.dumps([{
                    'url': url, 'img': 'https://www.klook.com/image.jpg',
                    'fullHtmlArticle': '<a href="' + url + '">Book</a>'
                }]))
            catalog, report = build(root)
            self.assertEqual(report['files'], 2)
            self.assertEqual(report['keys'], 1)
            self.assertEqual(report['occurrences'], 4)
            key = link_key(destination(url))
            catalog['links'][key]['markets']['JP'] = 'https://klook.tpk.lu/test'
            (root / 'affiliate_links.json').write_text(json.dumps(catalog))
            rebuilt, _ = build(root)
            self.assertEqual(rebuilt, catalog)

    def test_nested_product_destination_and_tracking_normalization(self):
        raw = 'https://affiliate.klook.com/redirect?aid=123&k_site=https%3A%2F%2Fwww.klook.com%2Factivity%2F9909%2F%3Faid%3D123'
        self.assertEqual(destination(raw), 'https://www.klook.com/activity/9909/')
        self.assertIsNone(destination('https://res.klook.com/image.jpg'))
        self.assertIsNone(destination('https://affiliate.klook.com/redirect?k_site=https%3A%2F%2Fevil.example'))


if __name__ == '__main__':
    unittest.main()
