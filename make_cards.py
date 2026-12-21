"""
make_cards.py: the link-preview pictures (1200x630), brand/og-<page>.png: one per section of the site and one per newsletter
issue (Dylan, 2026-12-21: "each section of the site should have its own graphic like that"). An issue's <page> is its 'Link:'
line; an issue without a picture uses og-newsletter.png. Replaces make_brand.py's preview cards (that file still draws the
icons). They are fixed pictures, so nothing here may go stale: no records, lines or counts. Run locally, commit brand/.
"""
import os
import sys
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
RA = ('Research Assistant', 'Why the numbers differ')
WIRE = ('Injury Wire', 'The absences that matter')
CARDS = {   # page -> (tag, headline, line under it, right-hand rows: (name, line) or (team, score, team, score))
    'index': ('', 'Sharper research, every game', 'Our line next to the market, and the news behind the gap',
              [('NFL',), ('College football',), ('College basketball',), ('NBA',), ('NHL',)]),
    'featured': ('FEATURED', 'Featured Games', 'The games worth a closer look in every sport',
                 [('Our line', 'Next to the market'), ('The gap', 'How far apart we are'), ('The news', 'What could explain it')]),
    'nfl': ('NFL', 'Pro Football', 'Every game: our line next to the market',
            [('Spreads and totals', 'Ours and the market'), ('Power ratings', 'All 32 teams'), RA, WIRE]),
    'cfb': ('CFB', 'College Football', 'Every FBS game: our line next to the market',
            [('Spreads and totals', 'Ours and the market'), ('Power ratings', 'Every FBS team'), RA, WIRE]),
    'cbb': ('CBB', 'College Basketball', 'All of Division I: our line next to the market',
            [('Spreads and totals', 'Ours and the market'), ('Power ratings', 'Every Division I team'), RA, WIRE]),
    'nba': ('NBA', 'Pro Basketball', 'Every game: our line next to the market',
            [('Spreads', 'Ours and the market'), ('Power ratings', 'All 30 teams'), ('Futures', 'Wins, playoffs and titles'), WIRE]),
    'nhl': ('NHL', 'Pro Hockey', 'Every game: our win chances next to the market',
            [('Win chances', 'Ours and the market'), ('Goalies', 'Who starts, and what it means'), ('Power ratings', 'All 32 teams')]),
    'strategies': ('STRATEGIES', 'Strategies', 'Ideas that had to prove themselves first',
                   [('Tested', 'On past seasons'), ('Tracked', 'On every new game'), ('Paused', 'If one drops too far')]),
    'best-spots': ('BEST SPOTS', 'Best Spots', 'Games that match a strategy that passed our tests',
                   [('Tested first', 'On past seasons'), ('Shown with why', 'The reason on every game'), ('Research', 'Not picks')]),
    'newsletter': ('NEWSLETTER', 'The AlphaPoint newsletter', 'What we tested, what we learned and what changed', []),
    'epl': ('COMING SOON', 'Premier League', 'Match research is on the way', []),
    'mlb': ('COMING SOON', 'Pro Baseball', 'Game research is on the way', []),
    'golf': ('COMING SOON', 'Golf', 'Tournament research is on the way', []),
    'legal': ('', 'Disclaimer and responsible gaming', '21+. Research, not picks. 1-800-GAMBLER', []),
    # newsletter issues
    'playoff-rewind': ('NEWSLETTER', 'Playoff Rewind', 'How our numbers did in round one',
                       [('BYU', 31, 'Indiana', 21), ('Iowa', 25, 'Tennessee', 24), ('Texas', 44, 'Boise State', 18), ('Miami', 35, 'Texas Tech', 33)]),
}
CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;background:#0b1a2e repeating-linear-gradient(135deg,transparent 0 24px,#0e2036 24px 32px);
color:#fff;font-family:Barlow;border-bottom:14px solid #1d6ff2;padding:64px 72px;display:flex;gap:56px;justify-content:space-between}
.l{flex:1;display:flex;flex-direction:column}.b{display:flex;align-items:center;gap:20px;font:700 50px "Barlow Condensed"}.b img{width:88px;border-radius:20px;border:3px solid #2a4266}.b i{font-style:normal;color:#4b8dff}
.t{align-self:flex-start;background:#1d6ff2;border-radius:8px;padding:6px 16px;font:700 32px "Barlow Condensed";margin-top:56px}
h1,p{text-wrap:balance}h1{font:700 104px/1 "Barlow Condensed";margin:18px 0 16px}p{font-size:36px;line-height:1.25;color:#c5d0de}
.r{align-self:center;width:400px}.g{background:#13263f;border-radius:10px;padding:12px 22px;margin:12px 0;font:600 32px/1.3 "Barlow Condensed"}.g div{display:flex;justify-content:space-between}.g div+div{color:#a9b7c9;font-weight:500}.f div+div{font-size:28px}'''


def row(r):
    if len(r) == 4:
        return (f'<div class="g"><div><span>{r[0]}</span><span>{r[1]}</span></div>'
                f'<div><span>{r[2]}</span><span>{r[3]}</span></div></div>')
    return '<div class="g f">' + ''.join(f'<div>{x}</div>' for x in r) + '</div>'


def main(only):
    root = 'file:///' + HERE.replace('\\', '/')
    faces = ''.join(f'@font-face{{font-family:"{n}";font-weight:{w};src:url({root}/brand/fonts/{f}-{w}.woff2)}}'
                    for n, f, w in [('Barlow', 'Barlow', 400)] + [('Barlow Condensed', 'BarlowCondensed', w) for w in (500, 600, 700)])
    tmp = os.path.join(HERE, '_card.html')
    with sync_playwright() as p:
        g = p.chromium.launch().new_page(viewport={'width': 1200, 'height': 630})
        for page, (tag, head, line, rows) in CARDS.items():
            if only and page not in only:
                continue
            size = 104 if len(head) <= 26 and not (rows and len(head) > 18) else 84
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(f'<meta charset="utf-8"><style>{faces}{CSS}</style><div class="l"><div class="b"><img src="{root}/brand/icon-180.png">'
                        f'<span>ALPHA<i>POINT</i> SPORTS</span></div>'
                        + (f'<div class="t">{tag}</div>' if tag else '<div style="height:48px"></div>')
                        + f'<h1 style="font-size:{size}px">{head}</h1><p>{line}</p></div>'
                        + (f'<div class="r">{"".join(map(row, rows))}</div>' if rows else ''))
            g.goto('file:///' + tmp.replace('\\', '/'))
            g.evaluate('document.fonts.ready')
            bad = g.evaluate("[...document.querySelectorAll('h1,p,.g div,.r')].filter(e=>{const r=e.getBoundingClientRect();"
                             "return e.scrollWidth>e.clientWidth+1||r.bottom>600||r.top<20}).map(e=>e.textContent)")
            if bad:
                print(f'  ! {page}: does not fit: {bad}')
            g.screenshot(path=os.path.join(HERE, 'brand', f'og-{page}.png'))
    os.remove(tmp)


if __name__ == '__main__':
    main(sys.argv[1:])
