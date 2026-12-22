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
TAGS = {'nfl': 'NFL', 'cfb': 'College football', 'cbb': 'College basketball', 'nba': 'NBA', 'nhl': 'NHL', 'playoff-rewind': 'Newsletter', 'epl': 'Coming soon', 'mlb': 'Coming soon', 'golf': 'Coming soon'}
# the same light page as the game pictures (game_art.py): Dylan, 2026-12-22
CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;overflow:hidden;position:relative;background:#f7f8fa;color:#0b1a2e;font-family:"Barlow Condensed";font-weight:600}
.top,.foot{position:absolute;left:64px;right:64px;display:flex;align-items:center;justify-content:space-between;font-size:30px;line-height:1;color:#5b6779}
.brand{display:flex;align-items:center;gap:14px;font-weight:700;font-size:32px;letter-spacing:.3px;color:#0b1a2e}.brand img{width:46px;border-radius:9px}
.rule{position:absolute;left:64px;right:64px;height:2px;background:#0b1a2e}.mid{position:absolute;left:64px;right:64px;top:116px;height:384px;display:flex;align-items:center;gap:64px}
.l{flex:1;min-width:0}h1{font-weight:700;line-height:.98;text-wrap:balance}p{font-size:36px;line-height:1.2;color:#5b6779;margin-top:18px;text-wrap:balance}
.r{width:400px;flex:none}.g{padding:9px 0;border-top:1px solid #d3d9e2;font-size:27px;line-height:1.2;color:#5b6779}.g:first-child{border-top:0}.g b{display:block;font-weight:700;font-size:35px;color:#0b1a2e}
.s{padding:9px 0;font-size:31px;line-height:1.22;color:#5b6779}.s div{display:flex;justify-content:space-between}.s .w{font-weight:700;color:#0b1a2e}'''


def row(r):
    if len(r) == 4:                     # a final score, the winner in bold
        return '<div class="g s">' + ''.join(f'<div{" class=w" if a > b else ""}><span>{n}</span><span>{a}</span></div>' for n, a, b in ((r[0], r[1], r[3]), (r[2], r[3], r[1]))) + '</div>'
    return f'<div class="g"><b>{r[0]}</b>{r[1] if len(r) > 1 else ""}</div>'


def main(only):
    root = 'file:///' + HERE.replace('\\', '/')
    faces = ''.join(f'@font-face{{font-family:"Barlow Condensed";font-weight:{w};src:url({root}/brand/fonts/BarlowCondensed-{w}.woff2)}}' for w in (600, 700))
    tmp = os.path.join(HERE, '_card.html')
    with sync_playwright() as p:
        g = p.chromium.launch().new_page(viewport={'width': 1200, 'height': 630})
        for page, (tag, head, line, rows) in CARDS.items():
            if only and page not in only:
                continue
            size = 112 if len(head) <= 26 and not (rows and len(head) > 18) else 88
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(f'<meta charset="utf-8"><style>{faces}{CSS}</style><div class="top" style="top:40px"><div class="brand"><img src="{root}/brand/icon-180.png">AlphaPoint Sports</div>'
                        f'<span>{TAGS.get(page, "")}</span></div><div class="rule" style="top:114px"></div><div class="mid"><div class="l"><h1 style="font-size:{size}px">{head}</h1><p>{line}</p></div>'
                        + (f'<div class="r">{"".join(map(row, rows))}</div>' if rows else '')
                        + '</div><div class="rule" style="top:500px"></div><div class="foot" style="bottom:52px"><span style="color:#0b1a2e;font-weight:700;font-size:34px">alphapointsports.com</span><span>Research and education</span></div>')
            g.goto('file:///' + tmp.replace('\\', '/'))
            g.evaluate('document.fonts.ready')
            bad = g.evaluate("[...document.querySelectorAll('h1,p,.g,.g div,.r')].filter(e=>{const r=e.getBoundingClientRect();"
                             "return e.scrollWidth>e.clientWidth+1||r.bottom>498||r.top<116}).map(e=>e.textContent)")
            if bad:
                print(f'  ! {page}: does not fit: {bad}')
            g.screenshot(path=os.path.join(HERE, 'brand', f'og-{page}.png'))
    os.remove(tmp)


if __name__ == '__main__':
    main(sys.argv[1:])
