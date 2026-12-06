#!/usr/bin/env python3
"""Writes appcast.xml, the feed Clickwheel's updater (Sparkle) reads, from the PUBLISHED GitHub releases.

Usage: python3 tools/make_appcast.py OUT.xml      (the website workflow writes site/appcast.xml)

A release is in the feed when it is published (never a draft) and carries Clickwheel-<version>.dmg and
Clickwheel-<version>.dmg.sparkle: the update signature app/release.sh made with the private key (JSON:
version, build, edSignature, length, minimumSystemVersion). So no secret is needed here, and a release
without a signature (0.12.1 and older) is simply left out. The release notes are GitHub's own Markdown,
turned into HTML by GitHub's /markdown API, and shown in Sparkle's dialog.
Set GITHUB_TOKEN to avoid GitHub's rate limit for anonymous requests (the workflow does).
"""
import email.utils, json, os, sys, urllib.request
from datetime import datetime
from xml.sax.saxutils import escape, quoteattr

REPO = 'EUCTechTopics/clickwheel'
API = 'https://api.github.com'


def _request(url, data=None, accept='application/vnd.github+json'):
    req = urllib.request.Request(url, data=data, headers={'Accept': accept, 'User-Agent': 'Clickwheel appcast'})
    if os.environ.get('GITHUB_TOKEN'):
        req.add_header('Authorization', 'Bearer ' + os.environ['GITHUB_TOKEN'])
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def render_markdown(text):
    body = json.dumps({'text': text or '', 'mode': 'gfm', 'context': REPO}).encode()
    return _request(API + '/markdown', body, accept='text/html').decode()


def items(releases, fetch, render):
    """The feed's items, newest first: (release, signature info, notes HTML) for each signed published release."""
    out = []
    for rel in releases:
        if rel.get('draft'):
            continue
        assets = {a['name']: a['browser_download_url'] for a in rel.get('assets', [])}
        version = rel['tag_name'].lstrip('v')
        dmg, sig = f'Clickwheel-{version}.dmg', f'Clickwheel-{version}.dmg.sparkle'
        if dmg not in assets or sig not in assets:
            continue
        info = json.loads(fetch(assets[sig]))
        if info.get('version') != version:
            raise SystemExit(f'{sig}: version {info.get("version")} does not match the release {version}')
        out.append((rel, assets[dmg], info, render(rel.get('body') or '')))
    return out


def feed(entries):
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             '<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">',
             '<channel>',
             '<title>Clickwheel</title>',
             '<link>https://euctechtopics.github.io/clickwheel/</link>',
             '<description>Updates for Clickwheel</description>',
             '<language>en</language>']
    for rel, url, info, notes in entries:
        published = datetime.fromisoformat(rel['published_at'].replace('Z', '+00:00'))
        lines += ['<item>',
                  f'<title>{escape(rel.get("name") or "Clickwheel " + info["version"])}</title>',
                  f'<pubDate>{email.utils.format_datetime(published)}</pubDate>',
                  f'<sparkle:version>{escape(str(info["build"]))}</sparkle:version>',
                  f'<sparkle:shortVersionString>{escape(info["version"])}</sparkle:shortVersionString>',
                  f'<sparkle:minimumSystemVersion>{escape(info.get("minimumSystemVersion", "14.0"))}</sparkle:minimumSystemVersion>',
                  f'<sparkle:fullReleaseNotesLink>{escape(rel["html_url"])}</sparkle:fullReleaseNotesLink>',
                  '<description><![CDATA[' + notes.replace(']]>', ']]&gt;') + ']]></description>',
                  f'<enclosure url={quoteattr(url)} length="{int(info["length"])}" type="application/octet-stream" '
                  f'sparkle:edSignature={quoteattr(info["edSignature"])}/>',
                  '</item>']
    lines += ['</channel>', '</rss>', '']
    return '\n'.join(lines)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    releases = json.loads(_request(f'{API}/repos/{REPO}/releases?per_page=30'))
    entries = items(releases, _request, render_markdown)
    with open(sys.argv[1], 'w', encoding='utf-8') as f:
        f.write(feed(entries))
    print(f'{sys.argv[1]}: {len(entries)} update(s)' + (f', newest {entries[0][2]["version"]}' if entries else ''))


if __name__ == '__main__':
    main()
