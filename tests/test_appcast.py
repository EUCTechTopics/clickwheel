"""tools/make_appcast.py: the update feed is made from published, signed releases only (no network)."""
import json, os, sys, unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import make_appcast  # noqa: E402

SP = '{http://www.andymatuschak.org/xml-namespaces/sparkle}'


def release(version, draft=False, signed=True, sig_version=None):
    assets = [{'name': f'Clickwheel-{version}.dmg', 'browser_download_url': f'https://x/{version}.dmg'}]
    if signed:
        assets.append({'name': f'Clickwheel-{version}.dmg.sparkle', 'browser_download_url': f'https://x/{version}.sparkle'})
    return {'tag_name': f'v{version}', 'name': f'Clickwheel {version}', 'draft': draft, 'body': f'notes {version}',
            'published_at': '2026-12-06T10:00:00Z', 'html_url': f'https://github.com/r/{version}', 'assets': assets,
            '_sig_version': sig_version or version}


class Appcast(unittest.TestCase):
    def build(self, releases):
        sigs = {f'https://x/{r["tag_name"][1:]}.sparkle': json.dumps({
            'version': r['_sig_version'], 'build': '300', 'edSignature': 'c2ln', 'length': 1234,
            'minimumSystemVersion': '14.0'}) for r in releases}
        entries = make_appcast.items(releases, lambda url: sigs[url], lambda md: f'<p>{md} & more</p>')
        return ET.fromstring(make_appcast.feed(entries))

    def test_only_published_signed_releases(self):
        rss = self.build([release('0.12.3', draft=True), release('0.12.2'), release('0.12.1', signed=False)])
        items = rss.findall('./channel/item')
        self.assertEqual([i.find(SP + 'shortVersionString').text for i in items], ['0.12.2'])
        item = items[0]
        self.assertEqual(item.find(SP + 'version').text, '300')
        self.assertEqual(item.find(SP + 'minimumSystemVersion').text, '14.0')
        enc = item.find('enclosure')
        self.assertEqual(enc.get('url'), 'https://x/0.12.2.dmg')
        self.assertEqual(enc.get('length'), '1234')
        self.assertEqual(enc.get(SP + 'edSignature'), 'c2ln')
        self.assertIn('notes 0.12.2 & more', item.find('description').text)

    def test_signature_for_another_version_is_refused(self):
        with self.assertRaises(SystemExit):
            self.build([release('0.12.2', sig_version='0.12.1')])


if __name__ == '__main__':
    unittest.main()
