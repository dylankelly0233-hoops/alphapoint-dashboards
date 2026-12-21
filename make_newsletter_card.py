"""
make_newsletter_card.py: the link-preview pictures (1200x630) for newsletter issues, brand/og-<link>.png (Dylan, 2026-12-21).
<link> is the issue's 'Link:' line; an issue without a picture uses brand/og-newsletter.png. Run locally, commit brand/.
"""
import os
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
CARDS = {   # link -> (headline, line under it, right-hand rows)
    'newsletter': ('The AlphaPoint newsletter', 'What we tested, what we learned and what changed', []),
    'playoff-rewind': ('Playoff Rewind', 'How our numbers did in round one',
                       [('BYU', 31, 'Indiana', 21), ('Iowa', 25, 'Tennessee', 24), ('Texas', 44, 'Boise State', 18), ('Miami', 35, 'Texas Tech', 33)]),
}
CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;background:#0b1a2e repeating-linear-gradient(135deg,transparent 0 24px,#0e2036 24px 32px);
color:#fff;font-family:Barlow;border-bottom:14px solid #1d6ff2;padding:64px 72px;display:flex;gap:56px;justify-content:space-between}
.l{flex:1;display:flex;flex-direction:column}.b{display:flex;align-items:center;gap:20px;font:700 50px "Barlow Condensed"}.b img{width:88px;border-radius:20px;border:3px solid #2a4266}.b i{font-style:normal;color:#4b8dff}
.t{align-self:flex-start;background:#1d6ff2;border-radius:8px;padding:6px 16px;font:700 32px "Barlow Condensed";margin-top:56px}
h1{font:700 104px/1 "Barlow Condensed";margin:18px 0 16px}p{font-size:36px;line-height:1.25;color:#c5d0de}
.r{align-self:center;width:400px}.g{background:#13263f;border-radius:10px;padding:12px 22px;margin:12px 0;font:600 32px/1.3 "Barlow Condensed"}.g div{display:flex;justify-content:space-between}.g div+div{color:#a9b7c9;font-weight:500}'''


def main():
    root = 'file:///' + HERE.replace('\\', '/')
    faces = ''.join(f'@font-face{{font-family:"{n}";font-weight:{w};src:url({root}/brand/fonts/{f}-{w}.woff2)}}'
                    for n, f, w in [('Barlow', 'Barlow', 400)] + [('Barlow Condensed', 'BarlowCondensed', w) for w in (500, 600, 700)])
    tmp = os.path.join(HERE, '_card.html')
    with sync_playwright() as p:
        g = p.chromium.launch().new_page(viewport={'width': 1200, 'height': 630})
        for link, (head, line, rows) in CARDS.items():
            games = ''.join(f'<div class="g"><div><span>{a}</span><span>{x}</span></div><div><span>{b}</span><span>{y}</span></div></div>' for a, x, b, y in rows)
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(f'<meta charset="utf-8"><style>{faces}{CSS}</style><div class="l"><div class="b"><img src="{root}/brand/icon-180.png">'
                        f'<span>ALPHA<i>POINT</i> SPORTS</span></div><div class="t">NEWSLETTER</div><h1>{head}</h1><p>{line}</p></div>'
                        + (f'<div class="r">{games}</div>' if games else ''))
            g.goto('file:///' + tmp.replace('\\', '/'))
            g.evaluate('document.fonts.ready')
            g.screenshot(path=os.path.join(HERE, 'brand', f'og-{link}.png'))
    os.remove(tmp)


if __name__ == '__main__':
    main()
