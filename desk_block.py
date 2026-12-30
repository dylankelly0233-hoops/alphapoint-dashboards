"""
desk_block.py
The private /handicappers page. desk.enc arrives in this public repo already rendered, compressed and encrypted (AES-256, the
TOP_PLAYS_KEY secret); this puts it in the site's page frame at deploy time. worker.js serves the page only to the testers in
TOP_PLAYS_VIEWERS. Never on the public site, in the free copy, the sitemap, the data branch or the build logs. Standard library only.

  python desk_block.py --page out.html
"""
import os
import sys
import zlib

import top_plays as tp

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk.enc')
LOGO = ('<svg width="30" height="30" viewBox="0 0 160 160" aria-hidden="true"><rect x="4" y="4" width="152" height="152" rx="32" fill="#0b1a2e" '
        'stroke="#2a3d57" stroke-width="6"/><polyline points="40,124 80,58 120,124" fill="none" stroke="#fff" stroke-width="20" '
        'stroke-linecap="round" stroke-linejoin="round"/><circle cx="80" cy="34" r="14" fill="#4b8dff"/></svg>')
FONTS = ''.join(f'@font-face{{font-family:"{n}";font-weight:{w};font-display:swap;src:url(/brand/fonts/{n.replace(" ", "")}-{w}.woff2) format("woff2")}}'
                for n, ws in (('Barlow', (400, 500, 600, 700)), ('Barlow Condensed', (700, 800))) for w in ws)
CSS = FONTS + ('*{box-sizing:border-box}body{margin:0;background:#fff;color:#0b1b32;font:16px/1.55 Barlow,system-ui,sans-serif}'
               'header{background:#0b1a2e;color:#fff;padding:14px 0 0}.in{max-width:820px;margin:0 auto;padding:0 16px}'
               '.mark{display:flex;align-items:center;gap:9px;color:#fff;text-decoration:none;font:800 24px/1 "Barlow Condensed",sans-serif;text-transform:uppercase}'
               '.mark span{color:#4b8dff}nav{display:flex;gap:20px;overflow-x:auto;margin-top:8px}nav a{color:#c5d0de;text-decoration:none;font-weight:600;padding:9px 0;white-space:nowrap;border-bottom:3px solid transparent}'
               'nav a[aria-current]{color:#fff;border-color:#4b8dff}main.in{padding-top:28px;padding-bottom:60px}a:focus-visible,summary:focus-visible{outline:2px solid #1557d0;outline-offset:3px}'
               'footer{border-top:1px solid #dde2ea;color:#5b6678;font-size:14px;padding:18px 0 40px}')
NAV = (('Home', '/'), ('NFL', '/nfl.html'), ('CFB', '/cfb.html'), ('CBB', '/cbb.html'), ('NBA', '/nba.html'), ('NHL', '/nhl.html'))


def read():
    with open(PATH, encoding='ascii') as f:
        return zlib.decompress(tp._crypt(f.read().strip().encode() + b'\n', True)).decode('utf-8')


def page(out):
    nav = ''.join(f'<a href="{u}">{n}</a>' for n, u in NAV) + '<a href="/handicappers" aria-current="page">Handicappers</a>'
    doc = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<meta name="robots" content="noindex"><title>Handicappers</title><link rel="icon" href="/brand/favicon-32.png"><style>{CSS}</style></head><body>'
           f'<header><div class="in"><a class="mark" href="/">{LOGO}<b>Alpha<span>Point</span> Sports</b></a><nav aria-label="Sports">{nav}</nav></div></header>'
           f'<main class="in">{read()}</main><footer><div class="in">Research and entertainment only. 21+. Gambling problem? Call or text 1-800-GAMBLER.</div></footer></body></html>')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(doc)
    print('Private page written')


if __name__ == '__main__' and sys.argv[1:2] == ['--page']:
    page(sys.argv[2])
