"""
dashboard_theme.py
AlphaPoint Sports — shared look for the CFB, NFL and CBB dashboards
Dylan Kelly

One place for the page shell, fonts, colors, components and team badges, so every
dashboard looks the same and a style change is made once.

Teams show as CSS badges (team colors and abbreviation), not logos: logos are trademarked
artwork, and nothing on the site loads from ESPN's image server (2026-11-23).
"""

from datetime import date
import html
import os
import re
import webbrowser



# Fonts served from our own site (Dylan, 2026-12-14): faster, and visitors' browsers don't contact Google.
# Barlow / Barlow Condensed, latin subset, from Google Fonts; SIL Open Font License 1.1 (brand/fonts/README.txt).
FONTS = ('<link rel="preload" href="brand/fonts/Barlow-400.woff2" as="font" type="font/woff2" crossorigin>'
         '<link rel="preload" href="brand/fonts/BarlowCondensed-700.woff2" as="font" type="font/woff2" crossorigin>'
         '<style>@font-face{font-family:"Barlow";font-style:normal;font-weight:400;font-display:swap;src:url(brand/fonts/Barlow-400.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow";font-style:normal;font-weight:500;font-display:swap;src:url(brand/fonts/Barlow-500.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow";font-style:normal;font-weight:600;font-display:swap;src:url(brand/fonts/Barlow-600.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow";font-style:normal;font-weight:700;font-display:swap;src:url(brand/fonts/Barlow-700.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:500;font-display:swap;src:url(brand/fonts/BarlowCondensed-500.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:600;font-display:swap;src:url(brand/fonts/BarlowCondensed-600.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:700;font-display:swap;src:url(brand/fonts/BarlowCondensed-700.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:800;font-display:swap;src:url(brand/fonts/BarlowCondensed-800.woff2) format("woff2");unicode-range:U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD}</style>')


# ==========================================
# TEAM BADGES
# ==========================================
# Team badges (Dylan, 2026-11-23): team logos are trademarked artwork, so every page shows a ringed circle in the
# team's own colors with its abbreviation instead (colors from CBBD / CFBD / nflverse, ESPN team lists for pro
# leagues). Drawn in CSS: the ring and the letters scale with whatever size the badge is shown at, and the letter size
# steps down with the abbreviation's length so even four letters sit inside the ring.
_BADGES = {}     # css class -> (abbr, fill, ring, ink)


def _hex(c):
    c = str(c or '').strip().lstrip('#')
    return c.lower() if re.fullmatch(r'[0-9a-fA-F]{6}', c) else ''


def _lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def _contrast(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + .05) / (min(x, y) + .05)


def team_badge(key, abbr, color, alt=''):
    """
    CSS class for a team badge: `color` fills the circle, `alt` draws the ring, and the abbreviation is written in
    `alt` when it reads well on the fill (4.5:1), else white or near-black, whichever reads better. Without a usable
    color the page shows the plain initials badge (returns None).
    """
    fill, ring = _hex(color), _hex(alt)
    abbr = re.sub(r'[^A-Za-z0-9&]', '', str(abbr or ''))[:4].upper()
    if not fill or not abbr:
        return None
    if not ring or _contrast(fill, ring) < 1.6:                       # missing or too close to the fill to see
        ring = 'ffffff' if _lum(fill) < .4 else '1a1a1a'
    ink = ring if _contrast(fill, ring) >= 4.5 else ('ffffff' if _contrast(fill, 'ffffff') >= _contrast(fill, '1a1a1a')
                                                      else '1a1a1a')
    cls = 'tb-' + re.sub(r'[^A-Za-z0-9_-]', '_', key)
    _BADGES[cls] = (abbr, fill, ring, ink)
    return cls


def badge_css():
    out = []
    for c, (abbr, fill, ring, ink) in _BADGES.items():
        out.append(f'.{c}{{background:#{fill};color:#{ink}}}.logo.{c}::before{{border-color:#{ring}}}'
                   f'.{c}::after{{content:"{abbr}";font-size:{BADGE_FS[len(abbr)]}cqw}}')
    return '\n'.join(out)


BADGE_FS = {1: 44, 2: 42, 3: 33, 4: 26}     # letter size, % of the badge width, by abbreviation length


# ==========================================
# COMPONENTS
# ==========================================
def possessive(name):
    """"Falcons'" / "Detroit's": a team name in the possessive (no "Falcons's")."""
    name = str(name)
    return name + ("'" if name.endswith('s') else "'s")


def esc(s):
    return html.escape(str(s))

# Plain-language explainers behind the small "?" buttons (keyed by the label they sit next to)
TIPS = {
    'Rating': 'Points above or below an average team. The gap between two teams is the projected margin on a neutral field.',
    'Projected': 'Our line: the rating gap plus home field, rounded to the half point.',
    'Our line': 'Our line: the rating gap plus home field, rounded to the half point.',
    'Market': 'The posted spread right now.',
    'Kalshi liquidity': "Dollars resting in Kalshi's spread market near the current price, at the number closest to the posted spread. On Kalshi every resting order is a bet on one side that anyone can take from the other, so 'available to bet' a team is the money resting on its opponent. When one side has 3x the other (and $5K+), it's flagged: that often means a market maker is taking a position on the side with the big resting money.",
    'Who might be out': "College basketball has no official injury list. This shows players our Injury Wire has news on, plus regulars (20+ minutes a game) with no minutes in the team's last game. Missing a game doesn't mean he is out for this one.",
    'Injury check': "NHL: who is out or questionable, from our Research Assistant's game-day look at the injury news, with the time it was checked. There is no live injury feed behind this row, so a late scratch may be missing. The effect is a rough estimate from each skater's scoring and ice time: how much his team's win chance changes. It is a mental note, not a tested number, and is not in our line. Someone out 5+ games is likely already in the line. Goalies have their own row.",
    "Who's out": "Rotation players (20+ minutes a game) and other valuable players listed out or questionable. Points are the part of the absence our line may not include yet; no number means the recent lines already count it, or it is worth under 0.4 points.",
    'Injuries': "Key players out or questionable, cluster injuries (two or more regulars out), and players returning, from the official injury report (NFL, NBA, NHL; refreshed every build) or the curated Injury Wire (college sports, Premier League). The games-missed count shows how long a player has been out: the longer, the more likely the market and the ratings have already absorbed it. NHL counts are games missed this season.",
    'Goalies': "The goalie matters more than any other player in hockey. Most teams have a usual starter and a backup who plays now and then, and some split the job. Here is our win probability with each of the team's two most-used goalies, by goals saved above expected. Our main number assumes the team's usual mix of goalies.",
    'Backup swing': "NHL: our win probability if the team's other goalie starts instead of the expected one.",
    'Total': 'NHL: our expected total goals for the game vs. the posted total.',
    'Impact': 'Our estimate of how many points per game the team is worse without this player: his points over a replacement-level player (PORPAG), blended with last season early on. An estimate, not an exact number.',
    'Injury adj.': 'Our projected line after taking out the players reported out or doubtful, each at his estimated impact, scaled down for games he has already missed once the season is a few weeks old (by then the ratings reflect those games). Questionable players are not counted.',
    'Gap': 'How far the market line is from ours. Our NBA and NHL lines come from how the market rated these teams lately, so a gap usually means something changed. It is something to explain, not an edge.',
    'Edge': 'How far our line is from the market, shown as the side our number likes. It is a reason to look closer, not a bet.',
    'Research Assistant': 'An AI assistant reads the news before the game and answers two questions. What has changed that our line may not know about, like an injury, a player coming back or a new coach? And when our line is far from the market, why? Each item links to its source. It never changes our line.',
    'Strategies': 'Every strategy that applies to this game, grouped by what it says to bet. Each line names the strategy and why it applies. Green = proven (it can appear on Best spots); grey "tracking" = being watched, not proven, never a Best spots pick. See the Strategies tab for how each one works.',
    'Line': 'Where the spread opened (or was first seen) and where it is now. A move toward our number means the market is coming around to it; a move away means it disagrees; past our number means it crossed our line and kept going.',
    'Value': 'What our disagreement with the market is worth. Fair = the market moved only part of the way toward our number: the share of past gaps vs the opening line that showed up in results (it is small, and re-tuned weekly). The cover chance at the posted line counts key numbers (NFL 3 and 7) and pushes; −110 needs 52.4% to break even. The second line is how often gaps this size saw the line move toward our number.',
    'Our pricing': 'How our line is built, in points toward each team: the rating gap, then home edge and any crowd, game-situation, back-to-back or goalie adjustments. A Spread line appears only when the posted spread clears −110 at our fair line (the market moved part of the way toward our number, by how much of past gaps showed up in results, with key numbers and pushes counted). A Total line appears when our total clears −110 or sits 3+ points from the market. Hover the percentage for the fair number.',
    'Why': 'How our projected line is built, in points toward each team: the rating gap between the teams, then home edge and any game-situation or goalie adjustments. It adds up to our line, so you can see whether a gap with the market comes from the ratings or from an adjustment the market may already know about.',
    'Confidence': 'How much to trust our projected line, based only on whether the rating sources behind it agree: High = they land within 2 points of each other, Medium = 2 to 4 apart, Low = more than 4. It does not account for injuries, news or weather.',
    'Sharp & best lines': "Sportsbook lines from The Odds API. Sharp = Pinnacle's spread and total: a market-making book known for taking the largest bets, so its number is the closest thing to the market's own estimate (from its public site, may lag slightly). Best = the US-book offer on each side with the highest expected value at Pinnacle's number (or the books' median), counting how often games land on each number and pushes: half a point at a key number like 3 or 7 is worth more than elsewhere, so a better number can beat a better price or the other way round. Use Books to choose the sportsbooks you can bet at (saved in this browser; default: the state-regulated books). Refreshed three times a day during the trial; the time shown is the last update.",
    'Schedule': "Plain schedule facts, not part of our line: days since each team's last game, where that game was and roughly how far that is (state to state, to the nearest 50 miles, so only a ballpark), and a tag when it is a team's 3rd game in 5 days. Shown for college basketball.",
    'Sharp market': "Pinnacle's spread and total when we first saw the game and now. Pinnacle is a market-making sportsbook known for taking the largest bets, so its number moving is the clearest sign of where informed money is going. From The Odds API; Pinnacle's lines come from its public site and may lag slightly. Updated each morning and about 90 minutes before the day's first kickoff (college basketball: before the evening slate). Shown for NFL, college football and college basketball.",
    'Weather': 'Kickoff forecast for outdoor stadiums. Wind of 15+ mph and heavy rain cut into passing and scoring more than anything else the ratings miss.',
    'Luck': 'From the value metrics: Unlucky = the team has won fewer games than its play supports; Lucky = more than it supports. Luck like this is largely priced into the line already, so it is not a reason to bet on its own, but it helps you judge how good a team really has been so far.',
    'Unluckiest teams': 'Teams whose record trails their underlying play the most (wins below expectation).',
    'Luckiest teams': 'Teams whose record runs ahead of their underlying play the most (wins above expectation).',
    'Biggest movers': 'Largest changes in our composite rating over about the last week.',
    'Matchup': 'The biggest style mismatch in the game: an offense against the defense it faces, by league percentile. Open it for every unit matchup and how each team has done against opponents like this one. Research context only; it does not change our line.',
    'Composite': 'Average of the value measures, in wins. Below 0 = fewer wins than the play supports.',
}


def tip(label):
    """A small "?" button that shows TIPS[label]; empty if there is no explainer for it."""
    text = TIPS.get(label)
    return (f'<button type="button" class="tip" aria-label="What is {esc(label)}?" data-tip="{esc(text)}">?</button>'
            if text else '')


def k(label):
    """A card label ("Projected", "Edge", ...) with its explainer button."""
    return f'<span class="k">{esc(label)}{tip(label)}</span>'



def _isnan(v):
    return v is None or (isinstance(v, float) and v != v)


def fmt(v, spec='{:+.1f}'):
    return '—' if _isnan(v) else spec.format(v)


def kick_text(dt, tbd=False):
    """'Sat 10/31 · 3:30 PM ET' (no leading zero on the hour); 'Sat 11/14 · Time TBD' when only the date is set."""
    if dt is None or dt != dt:
        return 'TBD'
    if tbd:
        return dt.strftime('%a %m/%d · ') + 'Time TBD'
    return dt.strftime('%a %m/%d · ') + dt.strftime('%I:%M %p').lstrip('0') + ' ET'


def _initials(name):
    words = [w for w in re.split(r'[\s\-]+', name) if w and w[0].isalnum()]
    return (''.join(w[0] for w in words[:2]) or name[:2]).upper()


def logo_img(name, logo, size='md'):
    """logo = CSS class from team_badge, or None for an initials badge."""
    if logo:
        return f'<span class="logo {size} img{" tb" if logo in _BADGES else ""} {logo}" aria-hidden="true"></span>'
    return f'<span class="logo {size} initials" aria-hidden="true">{esc(_initials(name))}</span>'


def team_name(name, key=None):
    """Team name; with a key it becomes a button that opens the team page."""
    if key is None:
        return esc(name)
    return f'<button type="button" class="tlink" data-team="{esc(key)}">{esc(name)}</button>'


def team_cell(name, logo, sub='', key=None):
    sub_html = f'<span class="sub">{esc(sub)}</span>' if sub else ''
    return (f'<div class="team">{logo_img(name, logo)}'
            f'<div class="tname"><b>{team_name(name, key)}</b>{sub_html}</div></div>')


def rating_chip(v, sd, fmt='{:+.1f}'):
    """Rating in a colored chip: five tiers by how many SDs above/below average."""
    if _isnan(v):
        return '<span class="chip">—</span>'
    z = v / sd if sd else 0
    tier = 't5' if z >= 1.2 else 't4' if z >= 0.4 else 't3' if z > -0.4 else 't2' if z > -1.2 else 't1'
    return f'<span class="chip {tier}">{fmt.format(v)}</span>'


def signal_pill(c, spot, strong, unit='games'):
    """Unlucky / Lucky pill from a value composite (negative W − xW = unlucky); tap or hover explains it. Dylan, 2026-12-07:
    was BUY / SELL, which read like picks. Logs and code still say BUY (unlucky) and SELL (lucky)."""
    if _isnan(c) or abs(c) <= spot:
        return ''
    word, cls, amount = ('Unlucky', 'buy', 'fewer') if c < 0 else ('Lucky', 'sell', 'more')
    did = f'won about {abs(c):.1f} {amount} games' if unit == 'games' else f'earned about {abs(c):.1f} {amount} standings points'
    tip = (f'{word}: this team has {did} than its play supports. Luck like this is largely priced into the line already, '
           f'so it is not a reason to bet on its own, but it helps you judge how good the team really has been so far.')
    return (f'<span class="pill {cls}{" strong" if abs(c) > strong else ""}" role="button" tabindex="0" aria-expanded="false" '
            f'data-tip="{esc(tip)}">{word}</span>')


def diff_td(v, mild, spec='{:+.2f}'):
    """W − xW cell: green when the team is under its metrics (buy side), red when over."""
    cls = '' if _isnan(v) else 'pos' if v < -mild else 'neg' if v > mild else ''
    return f'<td class="num {cls}" data-v="{"" if _isnan(v) else v}">{fmt(v, spec)}</td>'


def num_td(v, spec='{:+.1f}', cls='num'):
    return f'<td class="{cls}" data-v="{"" if _isnan(v) else v}">{fmt(v, spec)}</td>'


def summary_card(title, items, note='', empty='None this week.'):
    """items: list of (name, logo, value_html, sub). logo=False for stat rows with no team badge."""
    lis = ''.join(
        f'<li><span class="rk">{i}</span>{"" if lg is False else logo_img(n, lg, "sm")}'
        f'<span class="nm">{esc(n)}{f"<small>{esc(s)}</small>" if s else ""}</span>{val}</li>'
        for i, (n, lg, val, s) in enumerate(items, 1))
    body = f'<ol>{lis}</ol>' if items else f'<p class="empty">{esc(empty)}</p>'
    note_html = f'<p class="cardnote">{note}</p>' if note else ''
    return f'<section class="card summary"><h3>{esc(title)}{tip(title)}</h3>{body}{note_html}</section>'


def table(table_id, headers, rows_html, sortable=True):
    """headers: list of (label, css_class). Rows are pre-rendered <tr> strings."""
    ths = ''.join(f'<th class="{c}" scope="col">{esc(h)}{tip(h)}</th>' for h, c in headers)
    cls = 'data sortable' if sortable else 'data'
    return (f'<div class="card tablecard"><div class="scroll"><table class="{cls}" id="{table_id}">'
            f'<thead><tr>{ths}</tr></thead><tbody>{rows_html}</tbody></table></div></div>')


def filter_bar(select_id, table_id, label, options, note='', default=''):
    """options: list of (value, label); default = the value selected (and applied) when the page opens."""
    opts = ''.join(f'<option value="{esc(v)}"{" selected" if v == default else ""}>{esc(l)}</option>' for v, l in options)
    note_html = f'<span class="hint">{note}</span>' if note else ''
    return (f'<div class="toolbar"><label for="{select_id}">{esc(label)}</label>'
            f'<select id="{select_id}" class="filter" data-table="{table_id}">'
            f'<option value="">All</option>{opts}</select>{note_html}</div>')


def round_half(x):
    """Round a projected margin to the nearest half point, like a posted spread."""
    return x if _isnan(x) else round(x * 2) / 2


def spread_num(pts):
    """Spread-style number: 3 → '3', 3.5 → '3.5'."""
    return f'{pts:.1f}'.rstrip('0').rstrip('.')


EDGE_MIN    = 0.5   # gaps smaller than this show as "Even"
EDGE_STRONG = 3.0   # gaps at least this big are highlighted
# weak_points review (2026-11-24): our gaps with the current / closing line have been about a coin flip in all three
# sports; the tested edges are against the opener. Said wherever Edge is explained.
EDGE_NOTE   = ('On its own, a gap with the current or closing line has been close to a coin flip in past seasons: the '
               "market usually knows something our ratings don't. The tested strategies on Best spots measure against "
               'the opening line instead.')


def edge_text(proj_margin, market_margin, home, away):
    """
    Edge = our projected home margin − the market's home margin, in points, shown as the
    side we like at the market number (e.g. 'Georgia 5.3'). Both margins include home field.
    """
    if _isnan(proj_margin) or _isnan(market_margin):
        return '—'
    e = proj_margin - market_margin
    if abs(e) < EDGE_MIN:
        return '<span class="edge none">Even</span>'
    cls = 'edge strong' if abs(e) >= EDGE_STRONG and abs(market_margin) < 20 else 'edge'      # no highlight in a blowout: the market has been better there
    return f'<span class="{cls}">{esc(home if e > 0 else away)} {spread_num(abs(e))}</span>'


def short_text(text, words=26):
    """The first whole sentences of a note, up to about this many words (always at least one): the card front's one-liner."""
    out = []
    for p in re.split(r'(?<!\bSt\.)(?<!\bNo\.)(?<!\bJr\.)(?<!\bSr\.)(?<!\bvs\.)(?<!\b[A-Z]\.)(?<!\b(?:Jan|Feb|Mar|Apr|Aug|Sep|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun)\.)(?<!\bSept\.)(?<=[.!?])\s+(?=[A-Z0-9])', str(text or '').strip()):
        if out and len(' '.join(out + [p]).split()) > words:
            break
        out.append(p)
    return ' '.join(out)


def _rows(h):
    """The top-level <div>s of a piece of card HTML, one string each."""
    out, depth, start = [], 0, 0
    for m in re.finditer(r'<(/?)div\b[^>]*>', h or ''):
        if m.group(1):
            depth -= 1
            if depth == 0:
                out.append(h[start:m.end()])
        else:
            start = m.start() if depth == 0 else start
            depth += 1
    return out


def _words(h):
    h = re.sub(r'<button.*?</button>|<span class="(?:k|newsflag)">.*?</span>', ' ', re.sub(r'(<button[^>]*class="tip".*?</button>)', '', h, flags=re.S), flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', h))).strip()


def why_line(label, text):
    return f'<div class="gwhy"><b>{esc(label)}:</b> {esc(text)}</div>'


def _front_rows(facts, researched):
    """Short card-front lines from the fact rows: a line move, and (when no research note covers it) who might be missing."""
    out = []
    for row in _rows(facts):
        t = _words(row)
        m = re.match(r'(?:Opened |First seen )?(.+?) → (?:now )?(.+?)(?: · (.*))?$', t) if '>Line<' in row else None
        if m:
            note = f', {m.group(3)}' if 'our number' in (m.group(3) or '') else ''
            out.append(why_line('Line', f'{m.group(1)} to {m.group(2)}{note}'))
        elif researched:
            continue
        elif 'bowlnews' in row and 'No opt-out' not in row:
            n = row.count('<div><b>')
            out.append(why_line('News', f'{n} bowl {"update" if n == 1 else "updates"} on opt-outs, transfers or coaches'))
        elif 'qbrow' in row:
            out.append(why_line('News', 'A change or question at quarterback'))
        elif 'whorow' in row or 'injrow' in row:
            n = len(re.findall(r'<span class="inj[ "]', row))
            if n:
                out.append(why_line('Injuries', f'{n} {"player" if n == 1 else "players"} out or in question'))
    return ''.join(out)


AXIS_PER = 8        # % of the number line per point (or per 1% win chance): the same on every card


def _number_line(nums, away, home):
    """Our line (blue dot) and the market (open circle) between the two badges. nums = (ours, market), home margins."""
    if not nums or any(_isnan(v) for v in nums):
        return ''
    mid = sum(nums) / 2
    a, b = (max(5.0, min(95.0, 50 + (v - mid) * AXIS_PER)) for v in nums)
    return (f'<span class="axis" aria-hidden="true">{logo_img(away["name"], away["logo"], "sm")}<span class="track">'
            f'<i class="seg" style="left:{min(a, b):.1f}%;width:{abs(a - b):.1f}%"></i><i class="mdot" style="left:{b:.1f}%"></i>'
            f'<i class="odot" style="left:{a:.1f}%"></i></span>{logo_img(home["name"], home["logo"], "sm")}</span>')


def _gap_words(edge):
    """The gap spelled out: 'Patriots 5' -> '5 points toward Patriots'. NBA / NHL gaps give no side (market_rating.gap_html)."""
    m = re.fullmatch(r'<span class="([^"]*)">(.*)</span>', edge or '', re.S)
    if not m:
        return '<span class="edge none">—</span>'
    cls, t = m.groups()
    pts = lambda n: f'<b>{n} {"point" if n == "1" else "points"}</b>'
    if t == 'Even':
        return f'<span class="{cls}">In line with the market</span>'
    if (x := re.fullmatch(r'([\d.]+)%', t)):
        return f'<span class="{cls}"><b>{x.group(1)}%</b> apart</span>'
    if (x := re.fullmatch(r'([\d.]+) pts?', t)):
        return f'<span class="{cls}">{pts(x.group(1))} apart</span>'
    if (x := re.fullmatch(r'(.+) ([\d.]+)', t)):
        return f'<span class="{cls}">{pts(x.group(2))} toward {x.group(1)}</span>'
    return edge


def game_card(when, venue, away, home, projected, market, final='', edge='', tags='', move='', labels=('A', 'H'), gid=None,
              group=None, popup=False, blurb='', facts='', edge_label='Edge', nums=None):
    """
    away / home: dict(name, logo, rating, sd, signal, color, key). key makes the name open the team page.
    projected / market / edge: already-formatted strings. tags: situational tag pills (extras.tag);
    move: line-movement row (extras.line_move).
    popup (Dylan, 2026-11-30: cards too full; 2026-12-15: still too wordy): the front shows the teams, our line and the
    market on a number line (nums = both as home margins) and one or two short reasons. 'Full details' opens everything
    else in a pop-up: ratings, luck, facts, notes and all of `move`.
    """
    if popup:
        return _short_card(when, venue, away, home, projected, market, final, edge, tags, move, labels, gid, group, blurb, facts,
                           edge_label, nums)
    def side(t, label):
        stripe = f' style="--team:{t["color"]}"' if t.get('color') else ''
        return (f'<div class="side"{stripe}><span class="ha">{label}</span>{logo_img(t["name"], t["logo"])}'
                f'<span class="gname">{team_name(t["name"], t.get("key"))}{t.get("signal", "")}</span>'
                f'{rating_chip(t["rating"], t["sd"], t.get("fmt", "{:+.1f}"))}</div>')
    final_html = f'<div><span class="k">Final</span><b>{esc(final)}</b></div>' if final else ''
    tags_html = f'<div class="gtags">{tags}</div>' if tags else ''
    chips = []
    m = re.search(r'class="conf (high|med|low)"', move or '')
    if m:
        chips.append(f'<span class="gchip c-{m.group(1)}">{ {"high": "High", "med": "Medium", "low": "Low"}[m.group(1)]} confidence</span>')
    if 'Big move' in (move or ''):
        chips.append('<span class="gchip warnc">Big line move</span>')
    n_inj = len(re.findall(r'<span class="inj[ "]', move or ''))
    if n_inj:
        chips.append(f'<span class="gchip">Injuries ({n_inj})</span>')
    if 'Lopsided (' in (move or ''):
        chips.append('<span class="gchip warnc">Lopsided liquidity</span>')
    if 'BIG ADVANTAGE' in (move or '').upper() and 'Matchup' in (move or ''):
        chips.append('<span class="gchip">Matchup advantage</span>')
    toggle = ('<div class="gchips">' + ''.join(chips)
              + '<button type="button" class="gmore" onclick="this.closest(\'.card\').classList.toggle(\'open\')">'
                'Details</button></div>') if move else ''
    gattr = f' data-gid="{esc(str(gid))}"' if gid is not None else ''      # Best spots links open this card
    gattr += f' data-group="{esc(group)}"' if group else ''                    # conference filter ('P4 SEC|G5 Sun Belt')
    return (f'<article class="card game{" final" if final else ""}"{gattr}><header><span>{esc(when)}</span><span>{esc(venue)}</span></header>'
            f'{tags_html}{side(away, labels[0])}{side(home, labels[1])}'
            f'<footer><div>{k("Projected")}<b>{projected}</b></div>'
            f'<div>{k("Market")}<span>{market}</span></div>'
            f'<div>{k(edge_label)}{edge or "—"}</div>{final_html}</footer>{toggle}{move}</article>')


def _short_card(when, venue, away, home, projected, market, final, edge, tags, move, labels, gid, group, blurb, facts, edge_label, nums):
    """The popup=True card (see game_card). The footer's labels and order are read by the page script and site_check.py."""
    city = lambda t: t['name'][:-len(t['short'])] if t.get('short') and t['name'] != t['short'] and t['name'].endswith(' ' + t['short']) else ''
    cut = lambda t, s: (s or '').replace(esc(t['name']), f'<i class="fcity">{esc(city(t))}</i>{esc(t["short"])}') if city(t) else s
    # a fair price or the sportsbook's name, '(−161)' or '(DraftKings)', goes on its own small line under the number
    both = lambda s: re.sub(r' (\([^()]+\)(?: \([^()]+\))*)$', r' <small>\1</small>', cut(home, cut(away, s)) or '')

    def side(t):
        stripe = f' style="--team:{t["color"]}"' if t.get('color') else ''
        return f'<div class="side"{stripe}>{logo_img(t["name"], t["logo"])}<span class="gname">{cut(t, team_name(t["name"], t.get("key")))}</span></div>'

    def full(t, label):
        return (f'<div><span class="ha">{label}</span>{logo_img(t["name"], t["logo"], "sm")}<span class="gfull">{team_name(t["name"], t.get("key"))}'
                f'{t.get("signal", "")}</span>{rating_chip(t["rating"], t["sd"], t.get("fmt", "{:+.1f}"))}</div>')

    notes = _rows(blurb)
    front = [r for r in notes if r.startswith(('<div class="gra">', '<div class="gsoon"'))]
    if any('No Research Assistant notes' in r for r in notes) and not front:
        front = ['<div class="gwhen"><b>Research Assistant:</b> no notes for this game.</div>']
    later = ''.join(r for r in notes if r not in front)
    researched = any(r.startswith('<div class="gra">') for r in front)
    title = f'{esc(away["name"])} {"vs" if (venue or "").startswith("Neutral") else "at"} {esc(home["name"])}'
    extra = ''.join(r for r in _rows(facts) if r not in (move or ''))
    spot = [x for x in (venue or '').split(' · ') if x]          # crowd and travel notes go to Full details
    later = ''.join(f'<div class="gwhen">{esc(x)}</div>' for x in [' · '.join(x for x in spot if not x.startswith('Neutral'))] if x) + later
    venue_front = ' · '.join(x for x in spot if x.startswith('Neutral'))
    gattr = f' data-gid="{esc(str(gid))}"' if gid is not None else ''      # Best spots links open this card
    gattr += f' data-group="{esc(group)}"' if group else ''                    # conference filter ('P4 SEC|G5 Sun Belt')
    tags_html = f'<div class="gtags">{tags}</div>' if tags else ''
    has_gap = bool(edge) and edge != '—' and not edge.startswith('—')
    final_html = f'<div class="gfin"><span class="k">Final</span><b>{esc(final)}</b></div>' if final else ''
    return (f'<article class="card game gx{" final" if final else ""}"{gattr}><header><span>{esc(when)}</span><span>{esc(venue_front)}</span></header>'
            f'{tags_html}{side(away)}{side(home)}'
            f'<footer><div class="gours">{k("Our line")}<b>{both(projected)}</b></div><div class="gmkt">{k("Market")}<span>{both(market)}</span></div>'
            f'{_number_line(nums, away, home)}<div class="ggap{"" if has_gap else " none"}"><span class="k">{esc(edge_label)}{tip(edge_label)}</span>'
            f'{_gap_words(edge)}</div>{final_html}</footer>'
            f'<div class="gfront">{"".join(front)}{"" if final else _front_rows(facts, researched)}</div>'
            '<div class="gacts"><button type="button" class="gpop" onclick="apDetails(this.closest(\'.card\').querySelector(\'dialog.gmodal\'))">Full details</button></div>'
            f'<dialog class="tmodal gmodal" aria-label="{title}" onclick="if (event.target === this) this.close()">'
            '<button type="button" class="tclose" aria-label="Close" onclick="this.closest(\'dialog\').close()">×</button>'
            f'<div class="tbody"><div class="gmhead">{title}<span>{esc(when)}</span></div>'
            f'<div class="gteams">{full(away, labels[0])}{full(home, labels[1])}</div>{later}{extra}{move}</div></dialog></article>')


WIRE_TAGS  = {'QB': ('qb', 'QB'), 'CLUSTER': ('cluster', 'Cluster'), 'RETURNING': ('ret', 'Returning'),
              'KEY': ('key', 'Key starter'), 'NEWS': ('news', 'News')}
WIRE_ORDER = {'QB': 0, 'CLUSTER': 1, 'RETURNING': 2, 'KEY': 3, 'NEWS': 4}


def wire_item(it, team_name, logo):
    cls, label = WIRE_TAGS.get(it.get('tag'), ('news', it.get('tag', 'News')))
    url, src, date = it.get('url', ''), esc(it.get('source', '')), esc(it.get('date', ''))
    link = f'<a href="{esc(url)}" target="_blank" rel="noopener">{src or "Source"}</a>' if url else src
    meta = ' · '.join(x for x in (link, date) if x)
    return (f'<li class="wi"><span class="wtag {cls}">{esc(label)}</span>'
            f'<div class="wtext"><div class="wteam">{logo_img(team_name, logo, "sm")}<b>{esc(team_name)}</b></div>'
            f'<p>{esc(it.get("text", ""))}</p>{impact_text(it)}<span class="wsrc">{meta}</span></div></li>')


def impact_text(it):
    """CBB: estimated value of the player named in an Injury Wire item (cbb_players.annotate)."""
    imp = it.get('impact')
    if not imp:
        return ''
    played = (' · from last season (no games yet this season)' if imp.get('last_season') else
              f" · played {imp['games']} of {imp['team_games']} games" if imp['team_games'] and imp['games'] < imp['team_games'] else '')
    return (f'<span class="wimp">{k("Impact")}≈{imp["value"]:g} pts per game to his team · '
            f'{imp["mpg"]:g} min/game{played}</span>')


def injury_tab(games, wire, team_info, note, empty='No impactful injury news this week.'):
    """
    games: list of dict(away, home, when) with team keys; wire: injury_wire.load_wire() result;
    team_info(key) → (display name, logo class). note: one line on the sources for this sport.
    """
    items = wire['items']
    def sorted_items(*keys):
        its = [i for k in keys for i in items.get(k, [])]
        return sorted(its, key=lambda i: WIRE_ORDER.get(i.get('tag'), 9))

    movers = ''.join(wire_item(i, *team_info(i['team'])) for i in wire['movers'][:5])
    movers_html = (f'<section class="card wirecard"><h3>Biggest movers this week</h3><ul class="wlist">{movers}</ul></section>'
                   if movers else '')

    blocks, quiet = '', []
    for g in games:
        its = sorted_items(g['away'], g['home'])
        a_name, a_logo = team_info(g['away'])
        h_name, h_logo = team_info(g['home'])
        if not its:
            quiet.append(f'{esc(a_name)} @ {esc(h_name)}')
            continue
        lis = ''.join(wire_item(i, *team_info(i['team'])) for i in its)
        blocks += (f'<article class="card wgame"><header><span class="wmatch">{logo_img(a_name, a_logo, "sm")}'
                   f'{esc(a_name)} <i>@</i> {logo_img(h_name, h_logo, "sm")}{esc(h_name)}</span>'
                   f'<span>{esc(g["when"])}</span></header><ul class="wlist">{lis}</ul></article>')

    if wire['mode'] == 'curated':
        status = f'Curated for betting impact · updated {esc(wire["as_of"])}'
    else:
        status = (f'Automatic scan, rules only · updated {esc(wire["as_of"])}. A reviewed version '
                  f'replaces it after our daily research.')
    quiet_html = (f'<p class="hint wquiet"><b>No impactful injury news:</b> {"; ".join(quiet)}</p>' if quiet else '')
    return (f'<div class="sechead"><h2>Injury Wire</h2><span class="hint">{status}</span></div>'
            f'{movers_html}<div class="wgrid">{blocks or f"<p class=hint>{esc(empty)}</p>"}</div>'
            f'{quiet_html}'
            + method_note(
                'Only injury news that could move a line: <b>QB</b> status changes, <b>clusters</b> (2+ starters out in '
                'the same unit: offensive line, secondary, receivers, front seven), <b>key starters</b> newly out, and '
                f'starters <b>returning</b> from injury. {note} This is an awareness tool, not an official report; '
                'check final inactives before kickoff.'))


def method_note(html_body):
    return f'<details class="method"><summary>How this is calculated</summary><div>{html_body}</div></details>'


def week_switch(group, panes):
    """
    A segmented switch between weeks ("This week / Next week") above their game lists.
    panes: [(label, sublabel, html)]; the first opens by default. group: unique id on the page.
    """
    buttons = ''.join(f'<button type="button" class="wk{" on" if i == 0 else ""}" data-wkgroup="{esc(group)}" data-wk="{i}" '
                      f'aria-pressed="{"true" if i == 0 else "false"}"><b>{esc(label)}</b><span>{esc(sub)}</span></button>'
                      for i, (label, sub, _) in enumerate(panes))
    bodies = ''.join(f'<div class="wkpane{" on" if i == 0 else ""}" data-wkgroup="{esc(group)}" data-wk="{i}">{body}</div>'
                     for i, (_, _, body) in enumerate(panes))
    return f'<div class="wkswitch" role="group" aria-label="Choose week">{buttons}</div>{bodies}'


# ==========================================
# PAGE
# ==========================================
CSS = """
/* Layout: navy masthead with tabs; summary cards, then the detail table or game grid on a cool grey ground. */
:root {
  --bg: #eef1f5; --surface: #ffffff; --surface-2: #f6f8fb; --ink: #0f1724; --muted: #5b6676; --line: #dde3ea;
  --mast: #0b1a2e; --mast-2: #13263f; --mast-ink: #ffffff; --mast-muted: #a9b7c9;
  --accent: #1a5fd0; --accent-ink: #ffffff;   /* darker blues/greens/oranges: WCAG AA contrast (2026-11-23) */
  --pos: #0f7d45; --pos-bg: #e1f3e8; --neg: #c0352b; --neg-bg: #fbe5e2; --unl-bg: #e3ecfb; --luck: #8a4b0f; --luck-bg: #fbeedd;
  --t5: #0b7a3e; --t4: #2e7d3f; --t3: #66727f; --t2: #b35f1c; --t1: #c0352b; --chip-ink: #ffffff;
  --display: 'Barlow Condensed', 'Arial Narrow', 'Roboto Condensed', sans-serif;
  --body: 'Barlow', 'Segoe UI', system-ui, -apple-system, sans-serif;
  --radius: 10px;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #0a0f17; --surface: #121a26; --surface-2: #172131; --ink: #e6ebf2; --muted: #93a0b2; --line: #223044;
  --mast: #050a12; --mast-2: #0d1828; --mast-ink: #ffffff; --mast-muted: #8fa0b6;
  --accent: #4b8dff; --accent-ink: #050a12;
  --pos: #49c47e; --pos-bg: #10291b; --neg: #f07065; --neg-bg: #33150f; --unl-bg: #12233f; --luck: #f0a860; --luck-bg: #33220f;
  --t5: #187a43; --t4: #2b7f40; --t3: #5d6a7c; --t2: #a85a1f; --t1: #c4443a; --chip-ink: #ffffff;
  color-scheme: dark;
} }
:root[data-theme="dark"] {
  --bg: #0a0f17; --surface: #121a26; --surface-2: #172131; --ink: #e6ebf2; --muted: #93a0b2; --line: #223044;
  --mast: #050a12; --mast-2: #0d1828; --mast-ink: #ffffff; --mast-muted: #8fa0b6;
  --accent: #4b8dff; --accent-ink: #050a12;
  --pos: #49c47e; --pos-bg: #10291b; --neg: #f07065; --neg-bg: #33150f; --unl-bg: #12233f; --luck: #f0a860; --luck-bg: #33220f;
  --t5: #187a43; --t4: #2b7f40; --t3: #5d6a7c; --t2: #a85a1f; --t1: #c4443a; --chip-ink: #ffffff;
  color-scheme: dark;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.55 var(--body); }   /* 16 px body (theme review 2026-12-14) */
.wrap { max-width: 1280px; margin: 0 auto; padding-left: max(16px, env(safe-area-inset-left, 0px));
        padding-right: max(16px, env(safe-area-inset-right, 0px)); }

/* Masthead */
.mast { background: linear-gradient(180deg, var(--mast), var(--mast-2)); color: var(--mast-ink); }
.mast .wrap { padding-block: 18px 0; }
.brandrow { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 20px; }
.brand { display: flex; align-items: baseline; gap: 10px; }
.brand .mark { font: 800 26px/1 var(--display); letter-spacing: .5px; text-transform: uppercase; color: inherit; text-decoration: none; }
.brand .mark .logo-mk { width: 1.2em; height: 1.2em; margin-right: .32em; vertical-align: -.24em; }
a.mark:hover { opacity: .85; }
a.mark:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 2px; }
.brand .mark span { color: var(--accent); }
.brand .league { font: 700 13px/1 var(--display); letter-spacing: 1.5px; text-transform: uppercase;
                 background: var(--accent); color: var(--accent-ink); padding: 4px 8px; border-radius: 4px; }
.meta { font-size: 13px; color: var(--mast-muted); display: flex; flex-wrap: wrap; gap: 4px 14px; }
.meta b { color: var(--mast-ink); font-weight: 600; }
h1.title { font: 700 clamp(26px, 4vw, 38px)/1.05 var(--display); text-transform: uppercase; letter-spacing: .3px;
           margin: 14px 0 12px; text-wrap: balance; }
h1.title.has-sub { margin-bottom: 6px; }
.subtitle { margin: 0 0 14px; max-width: 70ch; color: var(--mast-muted); font-size: 15px; line-height: 1.45; text-wrap: pretty; }
nav.tabs { display: flex; gap: 4px; overflow-x: auto; }
nav.tabs button { font: 600 15px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; color: var(--mast-muted);
                  background: none; border: 0; padding: 12px 14px 13px; border-bottom: 3px solid transparent; cursor: pointer;
                  white-space: nowrap; }
nav.tabs button:hover { color: var(--mast-ink); }
nav.tabs button.on { color: var(--mast-ink); border-bottom-color: var(--accent); }
button:focus-visible, select:focus-visible, th:focus-visible, summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

/* Pages */
main .wrap { padding-block: 20px 8px; }
.page { display: none; } .page.on { display: block; }
.grid3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 178px), 1fr)); gap: 14px; margin-bottom: 18px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); min-width: 0; }
.summary { padding: 14px 16px 10px; }
.summary h3, .sechead h2 { font: 700 14px/1 var(--display); letter-spacing: 1.2px; text-transform: uppercase; color: var(--muted); margin: 0 0 10px; }
.summary ol { list-style: none; margin: 0; padding: 0; }
.summary li { display: flex; align-items: center; gap: 10px; padding: 7px 0; border-top: 1px solid var(--line); }
.summary li:first-child { border-top: 0; }
.summary .rk { width: 14px; font: 700 14px/1 var(--display); color: var(--muted); font-variant-numeric: tabular-nums; }
.summary .nm { flex: 1; min-width: 0; font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.summary .nm small { display: block; font-weight: 500; color: var(--muted); font-size: 12px; }
.summary .empty, .cardnote { color: var(--muted); font-size: 13px; margin: 6px 0 4px; }
.sechead { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 8px 16px; margin: 6px 0 10px; }
.sechead h2 { margin: 0; font-size: 18px; color: var(--ink); letter-spacing: .6px; }
.toolbar { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--muted); }
.toolbar select { font: 500 14px var(--body); color: var(--ink); background: var(--surface); border: 1px solid var(--line);
                  border-radius: 6px; padding: 5px 8px; }
.hint { color: var(--muted); }

/* Tables */
.scroll { overflow-x: auto; }
table.data { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
table.data th { font: 700 12px/1.1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted);
                text-align: center; padding: 11px 10px; background: var(--surface-2); border-bottom: 1px solid var(--line);
                white-space: nowrap; position: sticky; top: 0; }
table.sortable th { cursor: pointer; user-select: none; }
table.sortable th[data-dir="asc"]::after { content: " ▲"; } table.sortable th[data-dir="desc"]::after { content: " ▼"; }
table.data td { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: center; white-space: nowrap; }
table.data tbody tr:hover { background: var(--surface-2); }
table.data tbody tr:last-child td { border-bottom: 0; }
table.data th.l, table.data td.l { text-align: left; }
td.num { font-weight: 500; } td.muted { color: var(--muted); } td.rank { color: var(--muted); font-weight: 600; width: 36px; }
td.pos { color: var(--pos); font-weight: 600; } td.neg { color: var(--neg); font-weight: 600; }
.team { display: flex; align-items: center; gap: 10px; }
.tname b { display: block; font-weight: 600; }
.tname .sub { display: block; font-size: 12px; color: var(--muted); }

/* Logos, chips, pills */
.logo { flex: none; display: inline-grid; place-items: center; }
.logo.img { background-position: center; background-size: contain; background-repeat: no-repeat; }
.logo.md { width: 30px; height: 30px; } .logo.sm { width: 24px; height: 24px; }
.logo.tb { position: relative; border-radius: 50%; container-type: size; overflow: hidden; }
.logo.tb::before { content: ""; position: absolute; inset: 0; border-radius: 50%; border: 8.5cqw solid transparent; }
.logo.tb::after { position: relative; font-family: var(--display); font-weight: 700; line-height: 1;
                  letter-spacing: -.02em; white-space: nowrap; }
.logo.initials { border-radius: 50%; background: var(--surface-2); border: 1px solid var(--line);
                 font: 700 11px/1 var(--display); color: var(--muted); }
.chip { display: inline-block; min-width: 52px; padding: 4px 7px; border-radius: 6px; font: 700 15px/1 var(--display);
        letter-spacing: .3px; color: var(--chip-ink); background: var(--t3); text-align: center; }
.chip.t5 { background: var(--t5); } .chip.t4 { background: var(--t4); } .chip.t3 { background: var(--t3); }
.chip.t2 { background: var(--t2); } .chip.t1 { background: var(--t1); }
.pill { display: inline-block; font: 700 11px/1 var(--display); letter-spacing: 1px; padding: 4px 7px; border-radius: 999px;
        margin-left: 6px; vertical-align: 2px; border: 1px solid currentColor; }
.pill[data-tip] { cursor: help; text-transform: uppercase; white-space: nowrap; }
.pill.buy { color: var(--accent); background: var(--unl-bg); } .pill.sell { color: var(--luck); background: var(--luck-bg); }
.pill.buy.strong { background: var(--accent); color: var(--surface); border-color: var(--accent); }
.pill.sell.strong { background: var(--luck); color: var(--surface); border-color: var(--luck); }

/* Game cards */
.games { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr)); gap: 14px; }
.game header { display: flex; justify-content: space-between; gap: 8px; padding: 10px 14px; font: 600 13px/1 var(--display);
               letter-spacing: .8px; text-transform: uppercase; color: var(--muted); border-bottom: 1px solid var(--line); }
.game .side { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-left: 4px solid var(--team, transparent); }
.game .side + .side { border-top: 1px solid var(--line); }
.game .ha { font: 700 11px/1 var(--display); color: var(--muted); width: 10px; }
.game .gname { flex: 1; min-width: 0; font-weight: 600; }
.game footer { display: grid; grid-template-columns: repeat(auto-fit, minmax(90px, 1fr)); gap: 8px; padding: 10px 14px 12px;
               background: var(--surface-2); border-top: 1px solid var(--line); border-radius: 0 0 var(--radius) var(--radius); }
.game footer .k { display: block; font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); margin-bottom: 4px; }
.game footer b { font: 700 17px/1.1 var(--display); letter-spacing: .3px; }
.fcity { font-style: inherit; }
.edge { font: 700 15px/1.1 var(--display); letter-spacing: .3px; color: var(--accent); }
.edge.strong { display: inline-block; padding: 3px 7px; border-radius: 6px; background: var(--accent); color: var(--accent-ink); }
.edge.none { color: var(--muted); font-weight: 600; }

/* Injury Wire */
.wirecard { padding: 14px 16px 6px; margin-bottom: 16px; }
.wirecard h3 { font: 700 14px/1 var(--display); letter-spacing: 1.2px; text-transform: uppercase; color: var(--muted); margin: 0 0 4px; }
.wgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 420px), 1fr)); gap: 14px; }
.wgame header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px 10px; padding: 10px 14px;
                border-bottom: 1px solid var(--line); font: 600 13px/1.2 var(--display); letter-spacing: .6px;
                text-transform: uppercase; color: var(--muted); }
.wmatch { display: flex; align-items: center; gap: 6px; color: var(--ink); font-size: 15px; }
.wmatch i { font-style: normal; color: var(--muted); padding-inline: 2px; }
.wlist { list-style: none; margin: 0; padding: 0 14px; }
.wi { display: flex; align-items: flex-start; gap: 10px; padding: 10px 0; border-top: 1px solid var(--line); }
.wlist .wi:first-child { border-top: 0; }
.wtag { flex: none; width: 84px; text-align: center; font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase;
        padding: 5px 4px; border-radius: 5px; color: var(--chip-ink); background: var(--t3); margin-top: 2px; }
.wtag.qb { background: var(--neg); } .wtag.cluster { background: var(--t2); } .wtag.ret { background: var(--pos); }
.wtag.key { background: var(--accent); color: var(--accent-ink); } .wtag.news { background: var(--t3); }
.wtext { flex: 1; min-width: 0; }
.wteam { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.wtext p { margin: 3px 0 2px; font-size: 14px; line-height: 1.4; overflow-wrap: anywhere; }
.wsrc { font-size: 12px; color: var(--muted); }
.wimp { display: block; font-size: 12px; margin: 2px 0 4px; }
.wsrc a { color: var(--accent); text-decoration: none; } .wsrc a:hover { text-decoration: underline; }
.wquiet { margin: 14px 2px 0; line-height: 1.6; }

/* Markets cards */
.mgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 400px), 1fr)); gap: 14px; }
.mkt header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px 10px; padding: 10px 14px;
              border-bottom: 1px solid var(--line); font: 600 13px/1.2 var(--display); letter-spacing: .6px;
              text-transform: uppercase; color: var(--muted); }
.mkt .k { display: block; font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); margin-bottom: 5px; }
.mlines { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; padding: 12px 14px; background: var(--surface-2);
          border-bottom: 1px solid var(--line); }
.mlines b { font: 700 17px/1.1 var(--display); letter-spacing: .3px; }
.mkt .sub { display: block; font-size: 12px; color: var(--muted); margin-top: 3px; }
.mrow { padding: 12px 14px; border-bottom: 1px solid var(--line); }
.mrow:last-child { border-bottom: 0; }
.split-labels { display: flex; justify-content: space-between; gap: 10px; font-size: 13.5px; margin-bottom: 5px; font-variant-numeric: tabular-nums; }
.split-bar { height: 10px; border-radius: 999px; background: var(--t2); overflow: hidden; }
.split-bar i { display: block; height: 100%; background: var(--accent); }
.split.thin { opacity: .5; }

/* Freshness strip, movers, situational tags, line movement */
.freshbar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; margin: 0 0 14px; font-size: 12.5px; color: var(--muted); }
.freshbar .fk { font: 700 11px/1 var(--display); letter-spacing: 1.2px; text-transform: uppercase; margin-right: 2px; }
.fresh { padding: 4px 9px; border-radius: 999px; background: var(--surface); border: 1px solid var(--line); }
.fresh b { color: var(--ink); font-weight: 600; }
.fresh.stale { border-color: var(--t2); color: var(--t2); } .fresh.stale b { color: var(--t2); }
.delta { font: 700 15px/1 var(--display); letter-spacing: .3px; white-space: nowrap; }
.delta.up { color: var(--pos); } .delta.down { color: var(--neg); }
.gtags { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 14px 0; }
.gtag { font: 700 11px/1 var(--display); letter-spacing: .9px; text-transform: uppercase; padding: 5px 8px; border-radius: 5px;
        color: var(--chip-ink); background: var(--accent); cursor: help; }
.gtag.bounce { background: #0f766e; }
.gtag.teaser { background: #0f766e; } .gtag.teaser.max { background: #115e59; }
.gtag.system { background: #0f766e; } .gtag.watch { background: #64748b; }
.strats .sgrp { margin-top: 6px; padding-left: 10px; border-left: 3px solid #0f766e; }
.strats .sgrp.trk { border-left-color: #94a3b8; }
.strats .sact { color: var(--ink); font-size: 14px; }
.strats .sverb { font: 700 11px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; color: #fff;
                 background: #0f766e; border-radius: 4px; padding: 3px 6px; margin-right: 6px; vertical-align: 1px; }
.strats .sgrp.trk .sverb { background: #64748b; }
.strats .sitem { font-size: 12.5px; line-height: 1.4; margin-top: 2px; }
.strats .sname { font-weight: 700; color: #0f766e; } .strats .sitem.trk .sname { color: var(--muted); }
.strats .strk { font: 700 9.5px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; color: var(--muted);
                border: 1px solid var(--line); border-radius: 3px; padding: 2px 4px; margin-left: 5px; vertical-align: 1px; }
.strats .swhy { color: var(--muted); display: block; }
.strats .sbet { display: block; font-weight: 600; color: var(--ink); }
.strats .sbet.close, .strats .sbet.teaser { color: #0f766e; }
.strats .sitem { margin-top: 5px; }
.gapwhy div { margin: 2px 0; font-size: 13.5px; line-height: 1.45; } .gapwhy a { color: var(--accent); }
.gapwhy p { margin: 6px 0; font-size: 14px; line-height: 1.55; color: var(--ink); }
.gapwhy .gsub { font: 700 10.5px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; color: var(--ink);
                display: inline-block; margin-top: 6px; }
.gverdict { font: 700 11px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; padding: 3px 6px;
            border-radius: 4px; color: #fff; background: #64748b; }
.gverdict.explained { background: #64748b; } .gverdict.partly { background: #b45309; } .gverdict.unexplained { background: #1d4ed8; }
.lmove { padding: 8px 14px 10px; font-size: 13px; color: var(--muted); border-top: 1px solid var(--line); }
.injlist { display: block; margin-top: 2px; } .inj { display: block; color: var(--ink); line-height: 1.45; }
.injasof { display: block; margin-top: 3px; font-size: 11.5px; }
.inj b { color: var(--muted); font-weight: 600; } .inj.ret { color: var(--pos, #1a7f37); }
.lmove .k { font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; margin-right: 8px; }
.lmove b { color: var(--ink); }
.oddsb .oddsh { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
.oddsb .asof { font-size: 11.5px; color: var(--muted); }
.oddst { width: 100%; border-collapse: collapse; table-layout: fixed; font-variant-numeric: tabular-nums; }
.oddst th, .oddst td { padding: 4px 4px; text-align: left; vertical-align: top; border-top: 1px solid var(--line); }
.oddst tr:first-child th { border-top: 0; font: 700 10.5px/1.2 var(--display); letter-spacing: .6px; text-transform: uppercase; color: var(--muted); padding-bottom: 5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.oddst th:first-child { width: 22%; font: 700 10.5px/1.3 var(--display); letter-spacing: .6px; text-transform: uppercase; color: var(--muted); }
.oddst td { font-size: 13px; color: var(--ink); }
.oddst td b { font-weight: 700; }
.oddst .pr { color: var(--muted); font-size: 12px; }
.oddst .bk { display: block; color: var(--muted); font-size: 11px; line-height: 1.2; }
.oddst .na { color: var(--muted); }
.bookbtn { margin-left: 6px; font: 700 10.5px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; color: var(--muted); background: var(--surface-2); border: 1px solid var(--line); border-radius: 6px; padding: 3px 7px; cursor: pointer; }
.bookpanel { position: fixed; z-index: 60; left: 50%; top: 50%; transform: translate(-50%, -50%); width: min(320px, 92vw); max-height: 80vh; overflow: auto; background: var(--surface); color: var(--ink); border: 1px solid var(--line); border-radius: 12px; box-shadow: 0 12px 40px rgba(0,0,0,.25); padding: 14px 16px; font-size: 14px; }
.bookpanel .bph { display: flex; justify-content: space-between; align-items: center; }
.bookpanel .bpx { background: none; border: 0; font-size: 20px; color: var(--muted); cursor: pointer; }
.bookpanel label { display: block; padding: 5px 0; border-top: 1px solid var(--line); cursor: pointer; }
.bookpanel .bpb { display: flex; gap: 8px; margin-top: 10px; }
.bookpanel .bpb button { flex: 1; padding: 6px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface-2); color: var(--ink); cursor: pointer; }
.bookpanel .bpg { margin-top: 10px; font: 700 10.5px/1.3 var(--display); letter-spacing: .6px; text-transform: uppercase; color: var(--muted); }
.bookbar { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; margin: 0 0 12px; padding: 9px 12px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); font-size: 13px; color: var(--ink); }
.bookbar .bbl { font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); }
.bookbar .bbn { flex: 1; min-width: 0; }
.bookbar .bookbtn { margin-left: 0; color: var(--ink); }
.card.game.flash { outline: 3px solid var(--accent); outline-offset: 2px; transition: outline-color .4s; }
.card.game { scroll-margin-top: 64px; }
.whychart { display: block; max-width: 420px; margin-top: 6px; overflow: visible; }
.whychart .wl { font: 600 10px var(--display); fill: var(--muted); letter-spacing: .3px; }
.whychart .wol { fill: var(--ink); }
.whychart .wz { stroke: var(--muted); stroke-width: 1; opacity: .6; }
.whychart .wg { fill: #e3a008; opacity: .45; }
.whychart .wo { fill: var(--accent); }
.whychart .wmk { fill: var(--surface); stroke: var(--ink); stroke-width: 2; }
.lmove.pricing .pline { display: block; margin-top: 2px; } .lmove.pricing .k + .pline { display: inline; margin-top: 0; }
.lmove .pline .tag { font: 700 10.5px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; color: var(--muted); margin-right: 6px; }
.newsflag { display: block; margin-top: 4px; padding: 5px 8px; border-radius: 6px; background: var(--neg-bg); color: var(--neg);
            font-weight: 600; font-size: 12.5px; }
.conf { display: inline-block; margin-right: 6px; padding: 2px 8px; border-radius: 999px; font: 700 12px/1.3 var(--display);
        letter-spacing: .8px; text-transform: uppercase; color: var(--chip-ink); }
.conf.high { background: var(--pos); } .conf.med { background: var(--t3); } .conf.low { background: var(--neg); } .lmove .pos { color: var(--pos); font-weight: 600; } .lmove .neg { color: var(--neg); font-weight: 600; }
.game footer { border-radius: 0; }
.game footer:last-child { border-radius: 0 0 var(--radius) var(--radius); }

/* Team pages (pop-up) */
.tlink { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; text-align: left;
         text-decoration: underline; text-decoration-color: transparent; text-underline-offset: 3px; }
.tlink:hover { text-decoration-color: currentColor; color: var(--accent); }
.tlink:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
dialog.tmodal { width: min(720px, calc(100vw - 24px)); max-height: calc(100vh - 32px); padding: 0; border: 1px solid var(--line);
                border-radius: 14px; background: var(--surface); color: var(--ink); box-shadow: 0 24px 60px rgba(0, 0, 0, .35); }
dialog.tmodal::backdrop { background: rgba(5, 10, 18, .6); }
dialog.tmodal[open] { display: flex; flex-direction: column; overflow: hidden; }      /* only .tbody scrolls: the X stays in view */
dialog.tmodal > .tbody { overflow: auto; min-height: 0; overscroll-behavior: contain; }
.tclose { position: absolute; top: 10px; right: 12px; z-index: 3; width: 34px; height: 34px; border: 0; border-radius: 8px; cursor: pointer;
          font-size: 24px; line-height: 1; color: var(--muted); background: var(--surface-2); }
.tclose:hover { color: var(--ink); }
.tbody { padding: 20px 20px 18px; }
.thead { display: flex; align-items: center; gap: 12px; padding-right: 40px; }
.thead .logo { width: 44px; height: 44px; }
.thead h2 { margin: 0; font: 700 26px/1.05 var(--display); text-transform: uppercase; letter-spacing: .3px; }
.thead .sub { color: var(--muted); font-size: 13px; }
.tstats { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; margin: 16px 0 4px; }
.tstats div { background: var(--surface-2); border: 1px solid var(--line); border-radius: 8px; padding: 9px 11px; }
.tstats .k, .tsec h3 { display: block; font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); margin: 0 0 6px; }
.tstats b { font: 700 18px/1 var(--display); }
.tstats .pill { margin-left: 0; }
.tsec { margin-top: 16px; }
.tsec h3 { font-size: 12.5px; margin-bottom: 8px; }
.trend { width: 100%; height: 90px; display: block; }
.trend .ln { fill: none; stroke: var(--accent); stroke-width: 2.5; }
.trend .zero { stroke: var(--muted); stroke-opacity: .5; stroke-dasharray: 4 4; }
.trend .gl { stroke: var(--muted); stroke-opacity: .2; }
.trendbox { display: grid; grid-template-columns: 18px 42px 1fr; font-size: 12px; line-height: 1; color: var(--muted); }
.trendbox .trend { height: 120px; grid-column: 3; }
.trendbox .ty, .trendbox .tx { position: relative; font-variant-numeric: tabular-nums; }
.trendbox .ty span { position: absolute; right: 6px; transform: translateY(-50%); }
.trendbox .tx { grid-column: 3; height: 20px; }
.trendbox .tx span { position: absolute; top: 6px; transform: translateX(-50%); white-space: nowrap; }
.trendbox .tx span:last-child { transform: translateX(-85%); }
.trendbox .tt { text-align: center; font-weight: 600; }
.trendbox .tt.v { writing-mode: vertical-rl; transform: rotate(180deg); }
.trendbox .tt.h { grid-column: 3; padding: 4px 0 8px; }
.tmet { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 6px 14px; font-size: 14px; }
.tmet > span { display: flex; justify-content: space-between; gap: 8px; border-bottom: 1px solid var(--line); padding: 4px 0; }
.tmet .pos { color: var(--pos); font-weight: 600; } .tmet .neg { color: var(--neg); font-weight: 600; }
.tlog { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.tlog th { font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); text-align: left;
           padding: 6px; border-bottom: 1px solid var(--line); }
.tlog td { padding: 6px; border-bottom: 1px solid var(--line); white-space: nowrap; }
.tlog .W { color: var(--pos); font-weight: 700; } .tlog .L { color: var(--neg); font-weight: 700; }
.tnote { color: var(--muted); font-size: 13px; margin: 4px 0 0; }

/* Explainer buttons ("?") and their bubble */
.tip { display: inline-grid; place-items: center; width: 15px; height: 15px; margin-left: 5px; padding: 0; vertical-align: 1px;
       border: 1px solid currentColor; border-radius: 50%; background: none; color: var(--muted); cursor: pointer;
       font: 700 10px/1 var(--body); letter-spacing: 0; text-transform: none; opacity: .75; }
.tip:hover, .tip[aria-expanded="true"] { opacity: 1; color: var(--accent); }
.tipbox { position: absolute; z-index: 50; max-width: min(300px, calc(100vw - 32px)); padding: 9px 11px; border-radius: 8px;
          background: var(--mast); color: var(--mast-ink); font: 400 13px/1.45 var(--body); letter-spacing: 0; text-transform: none;
          box-shadow: 0 10px 28px rgba(0, 0, 0, .3); }
.navlink { margin-left: 4px; align-self: center; padding: 4px 4px; white-space: nowrap; color: var(--mast-muted);
           font: 600 13px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; text-decoration: none; }
.navlink:hover { color: var(--mast-ink); }
.navs { white-space: nowrap; }
.tourbtn { background: none; border: 0; cursor: pointer; }
.tour-on { outline: 3px solid var(--accent); outline-offset: 3px; border-radius: 6px; position: relative; z-index: 2; }
.tourpop { position: fixed; left: 50%; bottom: 16px; transform: translateX(-50%); z-index: 60; width: min(440px, calc(100vw - 24px));
  padding: 12px 14px; background: var(--surface, #fff); color: var(--ink, #111); border: 1px solid var(--accent); border-radius: 10px;
  box-shadow: 0 8px 28px rgba(0, 0, 0, .35); }
.tourpop.inline { position: static; transform: none; width: auto; margin: 8px 0; z-index: auto; box-shadow: none; }
.tourpop p { margin: 4px 0 10px; font-size: 14px; line-height: 1.45; }
.tourh { font: 700 11px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); }
.tourb { display: flex; gap: 8px; justify-content: flex-end; }
.tourb button { font: 700 12px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; padding: 8px 12px; border-radius: 6px;
  border: 1px solid var(--line, #8886); background: none; color: inherit; cursor: pointer; }
.tourb button.go { background: var(--accent); color: #fff; border-color: var(--accent); }
.tourb button[data-a="skip"] { margin-right: auto; border-color: transparent; color: var(--muted); }

/* Pop-up game cards (popup=True): Research Assistant blurb, a few short facts, and 'Full details' in a dialog */
.card.game .gra { margin: 10px 14px 0; padding: 7px 10px; font-size: 13.5px; line-height: 1.45; border-left: 3px solid var(--accent);
                  border-radius: 0 6px 6px 0; background: var(--surface-2, #f8fafc); }
.card.game .gsoon { margin: 10px 14px 0; padding: 7px 10px; font-size: 13.5px; line-height: 1.45; border-left: 3px solid var(--accent);
                    border-radius: 0 6px 6px 0; background: var(--surface-2, #f8fafc); }
.card.game .gwhen { margin: 8px 14px 0; font-size: 12.5px; line-height: 1.4; color: var(--muted); }
.card.game .gra .grh { display: flex; align-items: center; gap: 8px; margin-bottom: 3px; }
.card.game .gfacts { margin: 8px 14px 0; padding-top: 4px; border-top: 1px dashed var(--line); }
.card.game .gfacts > .lmove { display: block; margin: 0; padding: 3px 0; border: 0; font-size: 13px; background: none; }
.card.game .gfacts .newsflag { display: none; }
.card.game .gpop { display: block; margin: 10px 14px 12px; font: 700 12px/1 var(--display); letter-spacing: .8px; text-transform: uppercase;
                   color: var(--accent); background: none; border: 1px solid var(--accent); border-radius: 6px; padding: 8px 12px; cursor: pointer; }
.card.game .gpop:hover { background: var(--surface-2); }
dialog.gmodal .gmhead { font: 700 20px/1.2 var(--display); margin: 0 40px 8px 0; }
dialog.gmodal .gmhead span { margin-left: 8px; font: 500 13px/1 var(--body); color: var(--muted); }
dialog.gmodal .lmove { display: block; }

/* Phones: summary cards swipe sideways in one row and the data strip is one scrolling line,
   so the main table or game list starts near the top instead of below a stack of cards */
.gchips { display: none; }
@media (max-width: 560px) {
  .card.game > .lmove { display: none; }
  .card.game.open > .lmove { display: block; }
  .gchips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 8px 14px 10px; border-top: 1px solid var(--line); }
  .gchip { font-size: 11.5px; padding: 3px 8px; border-radius: 999px; background: var(--surface-2); color: var(--muted); }
  .gchip.c-high { color: var(--pos, #1a7f37); } .gchip.c-low { color: var(--neg, #c62828); } .gchip.warnc { color: var(--neg, #c62828); }
  .gmore { margin-left: auto; font: 700 12px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--accent);
           background: none; border: 1px solid var(--line); border-radius: 6px; padding: 6px 10px; }
  .card.game.open .gmore { color: var(--muted); }
  /* 3. compact header: the brand and title scroll away, the tab bar stays pinned at the top (top set by JS) */
  .mast { position: sticky; top: var(--mast-top, 0px); z-index: 30; }
  .mast .wrap { padding-block: 12px 0; }
  .brand .mark { font-size: 22px; }
  .brandrow .meta { font-size: 12px; }
  h1.title { font-size: 24px; margin: 8px 0 4px; }
  .card.game, .page { scroll-margin-top: 56px; }
  /* 5. wide tables: the name column stays put while the numbers scroll */
  table.data .stick { position: sticky; z-index: 1; background: var(--surface); }
  table.data th.stick { background: var(--surface-2, var(--surface)); }
  /* golf: secondary columns hidden on phones until "Show all columns" */
  table.data .opt { display: none; }
  .showall table.data .opt { display: table-cell; }
  /* headers wrap so long labels don't make every column wide */
  table.data th { white-space: normal; min-width: 30px; vertical-align: bottom; padding: 9px 5px; font-size: 11px; letter-spacing: .6px; }
  table.data td { padding: 8px 5px; }
  table.data td.rank { width: 24px; }
  /* long names wrap to two lines so the numbers stay on screen */
  table.data td.l { white-space: normal; min-width: 90px; max-width: 120px; }
  table.data .mwhen { display: block; font-size: 11.5px; color: var(--muted); }
  .sl { display: block; height: 0; overflow: hidden; }        /* home / draw / away stack on three lines */
  table.data[id^="perf"] td { white-space: normal; min-width: 64px; }
  table.data td.l .team { gap: 7px; }
  /* bigger tap targets: the ? tips and team-name links */
  .tip { position: relative; } .tip::after { content: ''; position: absolute; inset: -10px; }
  .tlink { padding: 4px 0; }
  .favbtn { position: relative; } .favbtn::after { content: ''; position: absolute; inset: -12px -12px -12px -3px; }
  .navs { flex-basis: 100%; margin-left: -8px; }
  .gmore { padding: 9px 12px; }
}
.colbtn, .mwhen { display: none; }
/* Tab bar hint (Dylan, 2026-11-23: tabs past the edge looked like they weren't there): when the bar scrolls, fade its
   right edge and show a > button that scrolls it; both go away at the end of the bar */
.mast .wrap { position: relative; }
.tabmore { display: none; position: absolute; right: 0; bottom: 3px; height: 38px; width: 44px; padding: 0 6px 0 0; border: 0;
           cursor: pointer; text-align: right; font: 700 26px/1 var(--body); color: var(--mast-ink);
           background: linear-gradient(90deg, transparent, var(--mast-2) 55%); }
nav.tabs.more + .tabmore { display: block; }
nav.tabs { scrollbar-width: none; } nav.tabs::-webkit-scrollbar { display: none; }
/* finished games: dimmed and listed after the games still to play */
.card.game.final { filter: grayscale(.85); background: var(--surface-2); }   /* grayed, not faded: text keeps its contrast */
.card.game.final:hover, .card.game.final.open, .card.game.final.flash { filter: none; background: var(--surface); }
@media (max-width: 560px) { .colbtn { display: inline-block; margin: 0 0 8px; font: 700 12px/1 var(--display); letter-spacing: 1px;
  text-transform: uppercase; color: var(--accent); background: none; border: 1px solid var(--line); border-radius: 6px; padding: 6px 10px; } }
@media (max-width: 640px) {
  .grid3 { display: flex; gap: 10px; overflow-x: auto; scroll-snap-type: x mandatory; margin: 0 -16px 14px; padding: 0 16px 6px;
           scrollbar-width: none; }
  .grid3::-webkit-scrollbar { display: none; }
  .grid3 > .card { flex: 0 0 84%; scroll-snap-align: start; scroll-margin-left: 16px; }
  .freshbar { flex-wrap: nowrap; overflow-x: auto; white-space: nowrap; margin: 0 -16px 12px; padding: 0 16px 4px; scrollbar-width: none; }
  .freshbar::-webkit-scrollbar { display: none; }
  .freshbar { -webkit-mask-image: linear-gradient(90deg, #000 88%, transparent); mask-image: linear-gradient(90deg, #000 88%, transparent); }
}


/* Matchup panel */
.mu-line { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; }
.mu-line .k { margin-right: 4px; }
.mubtn { margin-left: auto; font: 700 12px/1 var(--display); letter-spacing: .8px; text-transform: uppercase; color: var(--accent);
         background: none; border: 1px solid var(--accent); border-radius: 6px; padding: 5px 9px; cursor: pointer; }
.mubtn:hover { background: var(--accent); color: var(--accent-ink); }
.mu-pill { display: inline-block; font: 700 11px/1.2 var(--display); letter-spacing: .6px; text-transform: uppercase; padding: 3px 7px;
           border-radius: 5px; background: var(--surface-2); color: var(--ink); border: 1px solid var(--line); white-space: nowrap; }
.mu-pill.big { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
.mu-head { padding-right: 40px; margin-bottom: 8px; }
.mu-head h2 { margin: 0; font: 700 22px/1.1 var(--display); text-transform: uppercase; letter-spacing: .3px; }
.mu-head .sub { color: var(--muted); font-size: 13px; }
.mu-score { margin: 0 0 12px; font: 700 18px/1.25 var(--display); letter-spacing: .2px; }
.mu-pace { margin: -4px 0 12px; padding: 8px 10px; border-radius: 8px; background: var(--surface-2); border: 1px solid var(--line);
           font-size: 13px; line-height: 1.45; }
.mu-pace b { font-weight: 700; }
.mu-grid { display: grid; grid-template-columns: minmax(86px, .75fr) minmax(0, 1fr) minmax(0, 1fr); gap: 6px; margin-bottom: 8px; }
.mg-h { padding: 2px 4px; font: 700 11px/1.2 var(--display); letter-spacing: .8px; text-transform: uppercase; color: var(--muted); }
.mg-l { align-self: center; font-weight: 600; font-size: 13.5px; }
.mg-l small { display: block; margin-top: 2px; font-weight: 400; font-size: 11.5px; line-height: 1.3; color: var(--muted); }
.mu-sec { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 16px 0 6px; font: 700 15px/1.2 var(--display); letter-spacing: .4px; text-transform: uppercase; }
.mu-sec span { font-size: 12.5px; color: var(--muted); letter-spacing: .4px; }
.mg-c { padding: 8px 10px; border-radius: 8px; background: var(--surface-2); border: 1px solid var(--line); font-size: 13px; line-height: 1.3; }
.mg-c b { display: block; font-weight: 600; }
.mg-c span { display: block; margin-top: 2px; font-size: 11.5px; color: var(--muted); }
.mg-c.even b, .mg-c.slight b { font-weight: 500; color: var(--muted); }
.mg-away { background: color-mix(in srgb, var(--accent) 16%, var(--surface)); border-color: transparent; }
.mg-away.big { background: color-mix(in srgb, var(--accent) 34%, var(--surface)); }
.mg-home { background: color-mix(in srgb, var(--t2) 18%, var(--surface)); border-color: transparent; }
.mg-home.big { background: color-mix(in srgb, var(--t2) 38%, var(--surface)); }
.mg-away span, .mg-home span { color: var(--ink); opacity: .75; }
.mg-key { display: inline-block; width: 11px; height: 11px; border-radius: 3px; vertical-align: -1px; }
.mg-key.mg-away { background: color-mix(in srgb, var(--accent) 34%, var(--surface)); }
.mg-key.mg-home { background: color-mix(in srgb, var(--t2) 38%, var(--surface)); }
.mu-card { border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; margin: 12px 0; background: var(--surface); }
.mu-card h3 { margin: 0 0 8px; font: 700 12px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); }
.mu-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.mu-chip { font-size: 12.5px; line-height: 1.35; padding: 7px 10px; border-radius: 8px; background: var(--surface-2); border: 1px solid var(--line); }
.mu-chip b { display: block; font-weight: 600; }
.mu-chip.pos { background: var(--pos-bg); border-color: transparent; } .mu-chip.pos b { color: var(--pos); }
.mu-chip.neg { background: var(--neg-bg); border-color: transparent; } .mu-chip.neg b { color: var(--neg); }
.mu-note { margin: 6px 0 0; color: var(--muted); font-size: 12.5px; }
@media (max-width: 560px) { .mu-grid { grid-template-columns: minmax(92px, .8fr) minmax(0, 1fr) minmax(0, 1fr); gap: 5px; }
                            .mg-c { padding: 7px 8px; font-size: 12.5px; } .mg-l { font-size: 12.5px; } }

/* Featured games */
.fx { margin-bottom: 18px; overflow: hidden; }
.fx-top { display: flex; flex-wrap: wrap; gap: 6px; padding: 12px 16px 0; }
.fx-reason { font: 700 12px/1.2 var(--display); letter-spacing: .8px; text-transform: uppercase; padding: 5px 9px; border-radius: 6px;
             background: var(--accent); color: var(--accent-ink); }
.fx-body { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 16px; padding: 10px 16px 14px; align-items: start; }
.fx-text h3 { margin: 4px 0 2px; font: 700 26px/1.1 var(--display); text-transform: uppercase; letter-spacing: .3px; }
.fx-when { margin: 0 0 10px; color: var(--muted); font-size: 13px; }
.fx-text p { margin: 0 0 10px; font-size: 15px; line-height: 1.6; max-width: 70ch; }
.fx-text .fx-bottom { padding: 10px 12px; border-left: 4px solid var(--accent); background: var(--surface-2); border-radius: 0; }
.fx-side .card.game { margin: 0; }
.fx-notes { display: grid; gap: 8px; margin-top: 10px; }
.fx-note { padding: 9px 11px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface-2); font-size: 13px; }
.fx-note b { display: block; margin-bottom: 2px; }
.fx-note span { display: block; color: var(--muted); line-height: 1.4; }
.fx-matchup { padding: 4px 16px 16px; border-top: 1px solid var(--line); }
.fx-mu-title { margin: 12px 0 6px; font: 700 13px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--muted); }
@media (max-width: 860px) { .fx-body { grid-template-columns: 1fr; } }

/* Week switch (This week / Next week) */
.wkswitch { display: inline-flex; gap: 4px; padding: 4px; margin: 2px 0 12px; border-radius: 10px; background: var(--surface);
            border: 1px solid var(--line); }
.wk { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: 7px 14px; border: 0; border-radius: 7px;
      background: none; color: var(--muted); cursor: pointer; text-align: left; }
.wk b { font: 700 15px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; }
.wk span { font-size: 12px; }
.wk:hover { color: var(--ink); }
.wk.on { background: var(--accent); color: var(--accent-ink); }
.wkpane { display: none; } .wkpane.on { display: block; }

/* Method + footer */
details.method { margin: 16px 0 4px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); }
details.method summary { cursor: pointer; padding: 11px 14px; font: 700 13px/1 var(--display); letter-spacing: 1px;
                         text-transform: uppercase; color: var(--muted); }
details.method div { padding: 0 14px 12px; font-size: 13.5px; color: var(--muted); max-width: 90ch; }
details.method b { color: var(--ink); }
.foot { color: var(--muted); font-size: 12px; text-align: center; padding-block: 18px 26px; }
.foot .legal { max-width: 760px; margin: 10px auto 0; font-size: 11.5px; line-height: 1.5; }
.foot .legal a { color: inherit; text-decoration: underline; }
@media (max-width: 560px) { table.data td, table.data th { padding: 7px 4px; } table.data .pill { font-size: 10px; letter-spacing: .4px; padding: 4px 5px; } .logo.md { width: 26px; height: 26px; } }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; } }
/* What changed since your last visit (this browser only) */
.sincebar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 0 0 14px; padding: 10px 14px;
            background: color-mix(in srgb, var(--accent) 12%, var(--surface)); border: 1px solid var(--line);
            border-radius: var(--radius); font-size: 13.5px; color: var(--ink); }
.sincebar b { font-family: var(--display); letter-spacing: .3px; }
.sincebar button { margin-left: auto; font: 700 12px/1 var(--display); letter-spacing: .6px; text-transform: uppercase;
                   padding: 7px 10px; border-radius: 6px; border: 1px solid var(--line); background: var(--surface);
                   color: var(--ink); cursor: pointer; }
.since { margin: 8px 14px 0; padding: 6px 9px; border-radius: 6px; font-size: 12.5px; line-height: 1.4;
         background: color-mix(in srgb, var(--accent) 12%, var(--surface)); color: var(--ink); }
.since b { font-weight: 700; }
body.onlychg article.card.game:not(.haschg) { display: none; }
.gshare { font: 700 12px/1 var(--display); letter-spacing: 1px; text-transform: uppercase; color: var(--accent);
          background: none; border: 1px solid var(--line); border-radius: 6px; padding: 6px 10px; cursor: pointer; }
.gchips .gshare + .gmore, .gchips .gmore + .gshare { margin-left: 0; }
.favbtn { background: none; border: 0; padding: 0 2px; margin-left: 4px; cursor: pointer; font-size: 15px; line-height: 1;
          color: var(--muted); vertical-align: 1px; }
.favbtn.on { color: #e3a008; }
article.card.game.favgame { box-shadow: inset 4px 0 0 #e3a008; }
.favnote { font-size: 12.5px; color: var(--muted); margin: -6px 0 12px; }
.sharetoast { position: fixed; left: 50%; bottom: 22px; transform: translateX(-50%); z-index: 50; padding: 10px 14px;
              border-radius: 8px; background: var(--ink); color: var(--surface); font-size: 13.5px; box-shadow: 0 6px 20px rgba(0,0,0,.25); }

/* Theme review (Dylan, 2026-12-14): 16 px body text; data tables stay compact; long headings in sentence case
   (capitals stay for short labels and the brand); tag colours have four jobs: blue = our numbers, teal = tested
   strategies, amber = timing and caution, slate = tracking only. Green and red are only for up / down numbers. */
table.data { font-size: 15px; line-height: 1.45; }
.fx-text h3, .thead h2, .mu-head h2 { text-transform: none; letter-spacing: 0; }

/* Phone polish (2026-12-14): phones only, the desktop look is unchanged */
@media (max-width: 560px) {
  /* card line row: a little smaller so long team names wrap less; a final score drops to its own row */
  .game footer { grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) auto; gap: 6px 10px; }
  .game footer .edge { white-space: nowrap; }
  .game footer b { font-size: 15.5px; line-height: 1.15; }
  .game footer > div > span:not(.k):not(.tip) { font-size: 14px; line-height: 1.25; }
  .game footer .edge { font-size: 14px; }
  .game footer .fcity { display: none; }      /* short team names in the line row */
  /* card header: a long venue or rest note wraps under the time instead of squeezing it */
  .game header { flex-wrap: wrap; row-gap: 4px; line-height: 1.25; }
  /* Full details and Share sit side by side, with thumb-sized buttons */
  .card.game > .gpop { display: inline-block; min-height: 38px; padding: 0 16px; margin-right: 4px; }
  .card.game > .gpop ~ .gchips { display: inline-flex; vertical-align: top; border-top: 0; padding: 0; margin: 10px 0 12px; }
  .gshare, .gmore { min-height: 36px; padding: 0 14px; }
  /* pop-ups use nearly the whole screen */
  dialog.tmodal { width: calc(100vw - 16px); max-height: calc(100dvh - 24px); border-radius: 12px; }
  .tbody { padding: 16px 14px 14px; }
  dialog.gmodal .gmhead { font-size: 18px; margin-right: 44px; }
  dialog.gmodal .gmhead span { display: block; margin: 4px 0 0; }
  .tclose { width: 38px; height: 38px; top: 8px; right: 8px; }
  /* filters: the note goes under the menu instead of squeezing beside it */
  .toolbar { flex-wrap: wrap; row-gap: 4px; }
  .toolbar .hint { flex-basis: 100%; }
  .toolbar select { min-height: 38px; padding: 6px 10px; }
  .colbtn { min-height: 36px; padding: 0 12px; }
  /* tables: a pill alone in its cell needs no left gap, and the last header's ? tap area stays inside the table,
     so tables like NHL Value metrics fit a 375 px screen without a sideways nudge */
  table.data td:not(.l) > .pill:first-child { margin-left: 0; }
  table.data .pill { padding: 4px; }
  table.data th:last-child .tip::after { right: 0; }
  /* header links: bigger tap area, same look */
  .navlink { position: relative; } .navlink::after { content: ''; position: absolute; inset: -9px -4px; }
  .wk { padding: 8px 14px; }
}
/* Short game cards (Dylan, 2026-12-15: readers said the site is wordy) */
.gx { display: flex; flex-direction: column; align-items: stretch; }
.card.game.gx header { border-bottom: 0; padding-bottom: 4px; }
.gx .side { border: 0 !important; padding: 5px 14px; } .gx .gname { font-size: 17px; } .gx .side .fcity { display: none; }
.gx .favbtn { margin: 0; font-size: 18px; }
.card.game.gx footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; margin: 4px 14px 0; padding: 8px 0 10px; border: 0; border-bottom: 1px solid var(--line);
  border-radius: 0; background: none; }
.card.game.gx footer .k { margin: 0 0 2px; font: 500 14px/1.3 var(--body); letter-spacing: 0; text-transform: none; }
.card.game.gx footer b, .card.game.gx footer .gmkt > span:not(.k) { font: 700 20px/1.15 var(--display); letter-spacing: 0; }
.card.game.gx footer small { display: block; font: 500 14px/1.3 var(--body); color: var(--muted); } .gx footer > div { min-width: 0; }
.gx .gours, .card.game.gx .gours .k { color: var(--accent); } .gx .gmkt { text-align: right; } .gx footer .fcity { display: none; }
.gx .axis { flex: 1 0 100%; display: flex; align-items: center; gap: 10px; margin: 8px 0 4px; } .gx .axis .logo { width: 22px; height: 22px; }
.track { position: relative; flex: 1; height: 20px; } .track::before { content: ""; position: absolute; inset: 9px 0; background: var(--line); border-radius: 1px; }
.track i { position: absolute; top: 50%; transform: translateY(-50%); } .track .seg { height: 8px; background: color-mix(in srgb, var(--accent) 38%, var(--surface)); }
.track .mdot, .track .odot { border-radius: 50%; translate: -50% 0; } .track .mdot { box-sizing: border-box; width: 18px; height: 18px; background: var(--surface); border: 2.5px solid var(--ink); }
.track .odot { width: 11px; height: 11px; background: var(--accent); }
.gx .ggap { flex: 1 0 100%; display: flex; flex-direction: row-reverse; justify-content: center; align-items: center; gap: 2px; } .gx .ggap.none { display: none; }
.card.game.gx .ggap .k { font-size: 0; margin: 0; } .card.game.gx .ggap .edge, .card.game.gx .ggap .edge b { font: 400 15px/1.3 var(--body); letter-spacing: 0; }
.gx .ggap .edge { color: var(--ink); } .card.game.gx .ggap .edge b { font-weight: 700; }
.card.game.gx .ggap .edge.strong { padding: 2px 8px; background: color-mix(in srgb, var(--accent) 14%, var(--surface)); color: var(--ink); }
.gx .gfin { flex: 1 0 100%; display: flex; justify-content: center; align-items: baseline; gap: 8px; margin-top: 4px; }
.gfront { flex: 1; padding: 10px 14px 0; font-size: 15px; line-height: 1.45; } .gfront:empty { padding: 0; }
.card.game .gfront > div { margin: 0 0 6px; padding: 0; border: 0; background: none; font-size: 15px; line-height: 1.45; } .card.game .gfront > .gwhen { font-size: 14px; }
.card.game .gfront > .gra, .card.game .gfront > .gsoon { margin: 0 0 9px; padding: 8px 11px 9px; border-left: 3px solid var(--accent); border-radius: 0 7px 7px 0;
  background: color-mix(in srgb, var(--accent) 8%, var(--surface)); }
.gfront .members { margin: 0 0 9px !important; padding: 9px 11px !important; border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--surface)) !important;
  background: color-mix(in srgb, var(--accent) 8%, var(--surface)); font-size: 15px !important; } .gfront .members a { color: var(--accent); font-weight: 600; }
.gfront .grh { display: block; margin: 0 0 1px; font: 600 14px/1.35 var(--body); color: var(--accent); }
.gacts { display: flex; gap: 8px; padding: 6px 14px 14px; }
.card.game .gacts .gpop, .card.game .gacts .gshare { margin: 0; box-sizing: border-box; height: 40px; min-height: 40px; padding: 0 14px; font: 600 15px/1 var(--body); letter-spacing: 0; text-transform: none; border-radius: 7px; }
.gteams { margin: 0 0 10px; border: 1px solid var(--line); border-radius: 8px; } .gteams > div { display: flex; align-items: center; gap: 10px; padding: 8px 12px; }
.gteams > div + div { border-top: 1px solid var(--line); } .gteams .gfull { flex: 1; min-width: 0; font-weight: 600; } .gteams .ha { font: 700 11px/1 var(--display); color: var(--muted); width: 10px; }
dialog.gmodal .gra, dialog.gmodal .gwhen { margin: 0 0 8px !important; }
dialog.gmodal { padding-bottom: 0; } .gstep { position: sticky; bottom: 0; display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 16px;
  border-top: 1px solid var(--line); background: var(--surface); font-size: 14px; color: var(--muted); }
.gstep button { min-height: 40px; padding: 0 16px; font: 600 15px/1 var(--body); color: var(--accent); background: none; border: 1px solid var(--line); border-radius: 7px; cursor: pointer; }
.gstep button:disabled { opacity: .4; cursor: default; }
/* Sport links on every page */
nav.sports { display: flex; gap: 4px; margin: 8px -10px 0; overflow-x: auto; scrollbar-width: none; } nav.sports::-webkit-scrollbar { display: none; }
nav.sports a { padding: 9px 10px; border-radius: 7px; font: 600 16px/1 var(--display); letter-spacing: .4px; color: var(--mast-muted); text-decoration: none; white-space: nowrap; }
nav.sports a:hover { color: var(--mast-ink); } nav.sports a[aria-current] { color: var(--mast-ink); background: rgba(255, 255, 255, .13); }
nav.tabs button:only-child { display: none; }
/* Featured page */
.fxgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr)); gap: 14px; margin-bottom: 20px; }
.card.fx { display: flex; flex-direction: column; margin: 0; padding: 0; border: 0; background: none; overflow: visible; } .card.fx[hidden] { display: none; }
.fx .card.game { flex: 1; border-top-left-radius: 0; border-top-right-radius: 0; border-top: 0; margin: 0; }
.fx .fx-top { align-items: center; padding: 12px 14px 0; background: var(--surface); border: 1px solid var(--line); border-bottom: 0; border-radius: var(--radius) var(--radius) 0 0; }
.fx .fx-top .fsport { font: 700 13px/1 var(--display); letter-spacing: .4px; padding: 4px 7px; margin: 0; border-radius: 4px; background: var(--mast); color: #fff; }
.fx .fx-reason { padding: 0; background: none; color: var(--ink); font: 600 15px/1.3 var(--body); letter-spacing: 0; text-transform: none; }
h3.fxday { margin: 0 0 10px; font: 600 18px/1.2 var(--body); } .fxfilter { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 18px; }
.fxfilter button { min-height: 40px; padding: 0 16px; border-radius: 20px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: 600 15px/1 var(--body); cursor: pointer; }
.fxfilter button[aria-pressed="true"] { background: var(--accent); border-color: var(--accent); color: var(--accent-ink); }
.lmove.fx-words p { margin: 6px 0 0; font-size: 15px; line-height: 1.55; }

"""

JS = """
// Finished games go after the games still to play in each day / week list (they stay on the page, dimmed)
document.querySelectorAll('.games').forEach(box => {
  box.querySelectorAll(':scope > .card.game.final').forEach(c => box.appendChild(c));
});
// Tab bar: show the > hint while there are tabs past the right edge; the button scrolls the bar
(function () {
  const nav = document.querySelector('nav.tabs'), more = document.querySelector('.tabmore');
  if (!nav || !more) return;
  const check = () => nav.classList.toggle('more', nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 4);
  nav.addEventListener('scroll', check, {passive: true});
  window.addEventListener('resize', check);
  more.addEventListener('click', () => nav.scrollBy({left: nav.clientWidth * 0.7, behavior: 'smooth'}));
  check();
  // keep the open tab visible in the bar
  window.addEventListener('load', () => { const on = nav.querySelector('button.on'); if (on) on.scrollIntoView({block: 'nearest', inline: 'nearest'}); check(); });
})();
// Phones: the header is sticky with a negative top, so the brand and title scroll away and only the tab bar stays
(function () {
  const mast = document.querySelector('.mast'), nav = document.querySelector('nav.tabs');
  if (!mast || !nav) return;
  const set = () => mast.style.setProperty('--mast-top', -(mast.offsetHeight - nav.offsetHeight - 3) + 'px');
  set(); window.addEventListener('resize', set); window.addEventListener('load', set);
})();
function showTab(id) {
  const b = document.querySelector('nav.tabs button[data-page="' + id + '"]');
  if (!b) return false;
  document.querySelectorAll('nav.tabs button, .page').forEach(e => e.classList.remove('on'));
  b.classList.add('on'); b.setAttribute('aria-selected', 'true');
  document.getElementById(id).classList.add('on');
  return true;
}
document.querySelectorAll('nav.tabs button').forEach(b => b.onclick = () => {
  showTab(b.dataset.page);
  try { history.replaceState(null, '', '#' + b.dataset.page); } catch (e) {}
});
// Open the tab named in the link (#value, #info…), otherwise the first tab. A link like #sched~g-401 (from Best
// spots) also opens that game's card: switches to its week if needed, scrolls to it, expands it and highlights it.
(function () {
  const [tab, card] = location.hash.slice(1).split('~');
  // Featured moved to its own page (2026-12-15): old links to a sport's Featured tab still work
  if (tab === 'featured' && !document.getElementById('featured')) { location.replace('featured.html#' + (location.pathname.split('/').pop() || '').replace('.html', '')); return; }
  if (!showTab(tab)) showTab(document.querySelector('nav.tabs button').dataset.page);
  if (!card || !card.startsWith('g-')) return;
  const page = document.getElementById(tab);
  const el = page && page.querySelector('.card.game[data-gid="' + CSS.escape(card.slice(2)) + '"]');
  if (!el) return;
  // after the rest of this script has run (the week switch's click handler is set up further down)
  window.addEventListener('load', () => {
    // a default filter (CBB opens on Power 4 + Big East) may hide the linked card: reset that filter to All
    if (el.hidden) document.querySelectorAll('select.filter').forEach(s => {
      const r = document.getElementById(s.dataset.table);
      if (r && r.contains(el) && s.value) { s.value = ''; s.onchange(); }
    });
    const pane = el.closest('.wkpane');
    if (pane && !pane.classList.contains('on')) {
      const b = document.querySelector('.wk[data-wkgroup="' + pane.dataset.wkgroup + '"][data-wk="' + pane.dataset.wk + '"]');
      if (b) b.click();
    }
    el.classList.add('open', 'flash');
    const dlg = el.querySelector('dialog.gmodal');          // pop-up cards: open the full details too
    if (dlg) setTimeout(() => { try { apDetails(dlg); } catch (e) {} }, 700);
    try { history.scrollRestoration = 'manual'; } catch (e) {}
    // once quickly, then keep it in place while late layout (logos loading above it, phone column tweaks) settles:
    // re-anchor for a few seconds unless the reader starts scrolling or tapping
    let user = false;
    ['wheel', 'touchstart', 'keydown', 'mousedown'].forEach(ev => window.addEventListener(ev, () => { user = true; }, {once: true, passive: true}));
    setTimeout(() => el.scrollIntoView({block: 'start'}), 150);
    [600, 1200, 2000, 3000, 4500].forEach(t => setTimeout(() => {
      if (!user && Math.abs(el.getBoundingClientRect().top) > 80) el.scrollIntoView({block: 'start'});
    }, t));
    setTimeout(() => el.classList.remove('flash'), 3000);
  });
})();
// Full details with Previous / Next (2026-12-15: less clicking): steps through the games showing on the page, in order
function apDetails(dlg) {
  const here = dlg.closest('section.page') || document;
  const all = Array.from(here.querySelectorAll('article.card.game dialog.gmodal')).filter(d => d.parentNode.offsetParent);
  const i = all.indexOf(dlg), go = n => { dlg.close(); apDetails(all[n]); all[n].parentNode.scrollIntoView({block: 'center'}); };
  let bar = dlg.querySelector('.gstep');
  if (bar) bar.remove();
  if (all.length > 1 && i >= 0) {
    bar = document.createElement('div'); bar.className = 'gstep';
    const mk = (t, n) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = t; b.disabled = n < 0 || n >= all.length; b.onclick = () => go(n); return b; };
    const at = document.createElement('span'); at.textContent = (i + 1) + ' of ' + all.length;
    bar.append(mk('‹ Previous', i - 1), at, mk('Next ›', i + 1));
    dlg.appendChild(bar);
    dlg.onkeydown = e => { if (e.target.matches('input, select, textarea')) return;
      if (e.key === 'ArrowRight' && i + 1 < all.length) go(i + 1); else if (e.key === 'ArrowLeft' && i > 0) go(i - 1); };
  }
  if (!dlg.open) dlg.showModal();
  const body = dlg.querySelector('.tbody'); if (body) body.scrollTop = 0;
}
function stickCols() {
  if (window.innerWidth > 560) return;
  document.querySelectorAll('table.data').forEach(t => {
    const hs = [...t.querySelectorAll('thead th')];
    const idx = hs.findIndex(h => h.classList.contains('l') && h.offsetWidth);
    if (idx < 0 || idx > 1) return;
    const lefts = []; let x = 0;
    for (let i = 0; i <= idx; i++) { lefts.push(x); x += hs[i].getBoundingClientRect().width; }
    t.querySelectorAll('tr').forEach(r => { [...r.children].slice(0, idx + 1).forEach((c, i) => { c.classList.add('stick'); c.style.left = lefts[i] + 'px'; }); });
  });
}
function phoneCols() {
  document.querySelectorAll('table.data').forEach(t => {
    const hs = [...t.querySelectorAll('thead th')];
    const idx = hs.map((h, i) => h.classList.contains('opt') ? i : -1).filter(i => i >= 0);
    if (!idx.length || t.dataset.optDone) return;
    t.dataset.optDone = '1';
    t.querySelectorAll('tbody tr').forEach(r => {
      const cells = [...r.children];
      if (cells.length !== hs.length) return;          // rows with a colspan note stay as they are
      idx.forEach(i => cells[i].classList.add('opt'));
    });
    if (t.closest('.golfweek')) return;                // golf's This Week has its own button
    const card = t.closest('.tablecard') || t.parentNode;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'colbtn'; b.textContent = 'Show all columns';
    b.onclick = () => { card.classList.toggle('showall'); b.textContent = card.classList.contains('showall') ? 'Fewer columns' : 'Show all columns'; setTimeout(stickCols, 30); };
    card.parentNode.insertBefore(b, card);
  });
}
phoneCols();
window.addEventListener('load', stickCols);
document.querySelectorAll('nav.tabs button').forEach(b => b.addEventListener('click', () => setTimeout(stickCols, 50)));

// Filter: value matches a row's (or game card's) group exactly, or as a prefix ("AFC" matches "AFC East"); a card can
// carry two groups ("P4 SEC|G5 Sun Belt") and shows if either matches. Day headings with no cards left are hidden.
document.querySelectorAll('select.filter').forEach(sel => sel.onchange = () => {
  const want = sel.value, root = document.getElementById(sel.dataset.table);
  if (!root) return;
  root.querySelectorAll('tbody tr, .card.game[data-group]').forEach(el => {
    const gs = (el.dataset.group || '').split('|');
    el.hidden = !(!want || gs.some(g => g === want || g.startsWith(want + ' ')));
  });
  root.querySelectorAll('.games').forEach(box => {
    const any = [...box.querySelectorAll('.card.game')].some(c => !c.hidden);
    box.hidden = !any;
    const head = box.previousElementSibling;
    if (head && head.classList.contains('sechead')) head.hidden = !any;
  });
});
document.querySelectorAll('select.filter').forEach(sel => { if (sel.value) sel.onchange(); });   // apply defaults

// Team pages: any element with data-team opens that team's pop-up (data embedded as JSON by extras.team_modal; on the
// website build_site moves it to a file named in data-src, fetched on the first tap to keep the page light)
(function () {
  const dlg = document.getElementById('team-modal'), blob = document.getElementById('team-data');
  if (!dlg || !blob || !dlg.showModal) return;
  let data = blob.dataset.src ? null : JSON.parse(blob.textContent);
  const own = data, cache = {};                          // a card on the Featured page names its sport's own file
  const body = dlg.querySelector('.tbody');
  const load = src => cache[src] ? Promise.resolve(data = cache[src]) : src ? fetch(src).then(r => r.json()).then(d => (data = cache[src] = d)) : Promise.resolve(data = own);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls;
                                   if (text != null) e.textContent = text; return e; };
  const sign = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(2);
  const md = d => /^[0-9]{4}-[0-9]{2}-[0-9]{2}/.test(d) ? d.slice(5).replace('-', '/') : d;   // dates → 10/31; "Wk 9" as is
  // NHL ratings are in goals: no team in the league is anywhere near 4
  const inGoals = () => Object.values(data).every(t => (t.hist || []).every(h => Math.abs(h[1]) < 4));
  function trend(hist) {
    if (hist.length < 2) return null;
    const W = 640, H = 120, P = 8, vals = hist.map(h => h[1]);
    let lo = Math.min(...vals), hi = Math.max(...vals); const pad = inGoals() ? 0.2 : 1; if (hi - lo < 2 * pad) { hi += pad; lo -= pad; }
    const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50].find(k => (hi - lo) / k <= 4) || 100, ticks = [];      // round numbers on the rating axis
    lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
    for (let v = lo; v <= hi + step / 2; v += step) ticks.push(v);
    // spaced by date when the points are dates (older ones are kept every third day), else evenly
    const at = hist.map((h, i) => /^[0-9]{4}-/.test(h[0]) ? Date.parse(h[0]) : i), span = at[at.length - 1] - at[0] || 1;
    const x = i => P + (at[i] - at[0]) / span * (W - 2 * P), y = v => P + (hi - v) * (H - 2 * P) / (hi - lo);
    const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'trend'); svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Rating trend');
    ticks.forEach(v => { const g = document.createElementNS(ns, 'line'); g.setAttribute('class', 'gl');
      g.setAttribute('x1', 0); g.setAttribute('x2', W); g.setAttribute('y1', y(v)); g.setAttribute('y2', y(v));
      g.setAttribute('vector-effect', 'non-scaling-stroke'); svg.appendChild(g); });
    if (lo < 0 && hi > 0) { const z = document.createElementNS(ns, 'line'); z.setAttribute('class', 'zero');
      z.setAttribute('x1', 0); z.setAttribute('x2', W); z.setAttribute('y1', y(0)); z.setAttribute('y2', y(0));
      z.setAttribute('vector-effect', 'non-scaling-stroke'); svg.appendChild(z); }
    const p = document.createElementNS(ns, 'polyline'); p.setAttribute('class', 'ln'); p.setAttribute('vector-effect', 'non-scaling-stroke');
    p.setAttribute('points', hist.map((h, i) => x(i) + ',' + y(h[1])).join(' ')); svg.appendChild(p);
    // axis labels are HTML around the chart: the SVG stretches to fit, which would distort text inside it
    const box = el('div', 'trendbox'), ty = el('div', 'ty'), tx = el('div', 'tx'), n = Math.min(5, hist.length), last = hist.length - 1;
    ticks.forEach(v => { const t = el('span', null, (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(step < 1 ? 1 : 0));
      t.style.top = y(v) / H * 100 + '%'; ty.append(t); });
    for (let k = 0; k < n; k++) { const want = at[0] + k * span / (n - 1), i = at.reduce((b, v, j) => Math.abs(v - want) < Math.abs(at[b] - want) ? j : b, 0), t = el('span', null, md(hist[i][0]));
      t.style.left = x(i) / W * 100 + '%'; tx.append(t); }
    box.append(el('div', 'tt v', 'Rating'), ty, svg, tx, el('div', 'tt h', /^[0-9]{4}-/.test(hist[last][0]) ? 'Date' : 'Week'));
    return box;
  }
  function open(key, src) { load(src || blob.dataset.src).then(() => show(key)).catch(() => {}); }
  function show(key) {
    const t = data[key]; if (!t) return;
    body.replaceChildren();
    const head = el('div', 'thead'), nm = el('div'), h = el('h2', null, t.name);
    h.id = 'tm-name'; nm.append(h, el('span', 'sub', t.sub));
    if (t.logo) { const lg = el('span', 'logo img ' + (t.logo.startsWith('tb-') ? 'tb ' : '') + t.logo); lg.setAttribute('aria-hidden', 'true'); head.append(lg); }
    head.append(nm); body.append(head);
    const stats = el('div', 'tstats');
    const stat = (k, html, text) => { const d = el('div'), b = el('b'); d.append(el('span', 'k', k));
      if (html) b.innerHTML = html; else b.textContent = text || '—'; d.append(b); stats.append(d); };
    stat('Rating', t.chip); stat('Rank', null, t.rank ? '#' + t.rank : ''); stat('Record', null, t.record);
    stat('ATS', null, t.ats); stat('Luck', t.signal || null, 'None');
    body.append(stats);
    const sec = title => { const s = el('section', 'tsec'); s.append(el('h3', null, title)); body.append(s); return s; };
    const tr = sec('Rating trend'), svg = trend(t.hist);
    if (svg) { const a = t.hist[0], b = t.hist[t.hist.length - 1];
               tr.append(svg, el('p', 'tnote', `${md(a[0])} ${sign(a[1])} → ${md(b[0])} ${sign(b[1])} (${sign(b[1] - a[1])} ${inGoals() ? 'goals' : 'points'})`)); }
    else tr.append(el('p', 'tnote', t.hist.length ? `Tracking since ${md(t.hist[0][0])}; the trend line appears once the ratings update.` : 'No history yet.'));
    if (t.metrics.length) {
      const m = sec('Value metrics (W − xW)'), g = el('div', 'tmet');
      t.metrics.forEach(([k, v]) => { const s = el('span');
        s.append(el('span', null, k), el('b', v == null ? '' : v < -0.5 ? 'pos' : v > 0.5 ? 'neg' : '', v == null ? '—' : sign(v)));
        g.append(s); });
      m.append(g, el('p', 'tnote', 'Below 0 = fewer wins than the play supports (unlucky).'));
    }
    const lg = sec('Game log');
    if (t.log.length) {
      const tb = el('table', 'tlog'), thead = el('thead'), hr = el('tr'), tbody = el('tbody');
      ['Date', 'Opponent', 'Result', 'Line', 'ATS'].forEach(c => hr.append(el('th', null, c)));
      thead.append(hr); tb.append(thead);
      t.log.slice().reverse().forEach(g => { const r = el('tr');
        r.append(el('td', null, md(g.d)), el('td', null, (g.w === '@' ? '@ ' : 'vs ') + g.opp + (g.w === 'n' ? ' (N)' : '')),
                 el('td', g.r[0], g.r), el('td', null, g.line || '—'), el('td', g.ats, g.ats || '—'));
        tbody.append(r); });
      tb.append(tbody); const wrap = el('div', 'scroll'); wrap.append(tb); lg.append(wrap);
      lg.append(el('p', 'tnote', "Line = the team's closing spread (− = favored). ATS = result against that spread."));
    } else lg.append(el('p', 'tnote', 'No completed games yet.'));
    dlg.showModal(); dlg.querySelector('.tclose').focus();
  }
  document.addEventListener('click', e => { const b = e.target.closest('[data-team]'); const fx = b && b.closest('article.fx'); if (b) open(b.dataset.team, fx && fx.dataset.teams); });
  dlg.querySelector('.tclose').onclick = () => dlg.close();
  dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
})();

// Explainer buttons: tap a "?" to show its note; tap anywhere else (or press Escape) to close it
(function () {
  let box = null, owner = null;
  const close = () => { if (box) box.remove(); if (owner) owner.setAttribute('aria-expanded', 'false'); box = owner = null; };
  let hov = false;                                        // opened by the mouse resting on it: a click keeps it open
  const TIP = '.tip, .pill[data-tip]';
  document.addEventListener('click', e => {
    const b = e.target.closest(TIP);
    if (!b) { if (box && !e.target.closest('.tipbox')) close(); return; }
    e.stopPropagation(); e.preventDefault();
    if (b === owner && hov) { hov = false; return; }
    const same = b === owner; close(); if (!same) { hov = false; show(b); }
  }, true);
  document.addEventListener('pointerover', e => {
    const b = e.pointerType === 'mouse' && e.target.closest('.pill[data-tip]');
    if (b && b !== owner) { close(); hov = true; show(b); }
  });
  document.addEventListener('pointerout', e => { if (hov && owner && e.target.closest('.pill[data-tip]') === owner) close(); });
  document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.pill[data-tip]')) { e.preventDefault(); e.target.click(); } });
  function show(b) {
    box = document.createElement('div'); box.className = 'tipbox'; box.setAttribute('role', 'tooltip');
    box.textContent = b.dataset.tip;
    const dlg = b.closest('dialog'), r = b.getBoundingClientRect();      // a pop-up covers the page, so its tips open inside it
    (dlg || document.body).appendChild(box);
    const w = box.offsetWidth;
    if (dlg) {
      box.style.position = 'fixed';
      box.style.left = Math.max(12, Math.min(r.left - w / 2 + r.width / 2, innerWidth - w - 12)) + 'px';
      const h = box.offsetHeight;
      box.style.top = (r.bottom + 6 + h > innerHeight - 8 ? r.top - 6 - h : r.bottom + 6) + 'px';
      owner = b; b.setAttribute('aria-expanded', 'true'); return;
    }
    box.style.left = Math.max(12, Math.min(window.scrollX + r.left - w / 2 + r.width / 2, window.scrollX + innerWidth - w - 12)) + 'px';
    box.style.top = (window.scrollY + r.bottom + 6) + 'px';
    owner = b; b.setAttribute('aria-expanded', 'true');
  }
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  window.addEventListener('scroll', close, {passive: true, capture: true});
})();

// Matchup panels: a [data-matchup] button opens that game's hidden <template> in the matchup dialog. On the website
// build_site moves the templates to a file (#mu-src data-src), fetched on the first tap.
(function () {
  const dlg = document.getElementById('mu-modal');
  if (!dlg || !dlg.showModal) return;
  const body = dlg.querySelector('.tbody'), src = document.getElementById('mu-src');
  const got = {};
  const load = url => !url ? Promise.resolve() : got[url] || (got[url] = fetch(url).then(r => { if (!r.ok) throw r.status; return r.text(); })
                                         .then(h => dlg.insertAdjacentHTML('beforebegin', h)).catch(() => { delete got[url]; }));
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-matchup]'); if (!b) return;
    const fx = b.closest('article.fx');
    load(fx ? fx.dataset.mu : src && src.dataset.src).then(() => {
      const t = document.getElementById('mu-' + b.dataset.matchup); if (!t) return;
      body.replaceChildren(t.content.cloneNode(true)); dlg.showModal(); dlg.querySelector('.tclose').focus();
    });
  });
  dlg.querySelector('.tclose').onclick = () => dlg.close();
  dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
})();

// Week switch: show the chosen week's games
document.addEventListener('click', e => {
  const b = e.target.closest('.wk[data-wkgroup]'); if (!b) return;
  const g = b.dataset.wkgroup;
  document.querySelectorAll('[data-wkgroup="' + g + '"]').forEach(el => {
    const on = el.dataset.wk === b.dataset.wk; el.classList.toggle('on', on);
    if (el.classList.contains('wk')) el.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
});

// Sort: click a header; numbers sort by data-v when present
document.querySelectorAll('table.sortable').forEach(t => {
  t.querySelectorAll('thead th').forEach((th, i) => th.onclick = () => {
    const body = t.tBodies[0], rows = [...body.rows];
    const key = r => { const c = r.cells[i]; const raw = c.dataset.v ?? c.textContent.trim();
                       const n = parseFloat(String(raw).replace('−', '-')); return isNaN(n) ? String(raw) : n; };
    const dir = th.dataset.dir === 'desc' ? 'asc' : 'desc';
    t.querySelectorAll('thead th').forEach(h => delete h.dataset.dir); th.dataset.dir = dir;
    const s = dir === 'asc' ? 1 : -1;
    rows.sort((a, b) => { const x = key(a), y = key(b);
      if (typeof x === 'number' && typeof y === 'number') return (x - y) * s;
      if (typeof x === 'number') return -1; if (typeof y === 'number') return 1;
      return x.localeCompare(y) * s; });
    rows.forEach(r => body.appendChild(r));
  });
});

// What changed since your last visit (Dylan, 2026-11-24). Everything stays in this browser: a small snapshot of each
// upcoming game (market line, our line, injury row, Research Assistant note without its 'last verified' time, QB line)
// is saved on each visit; the first page load of a new browser session compares against it and keeps that comparison
// for the rest of the session, so reloading doesn't wipe it.
(function () {
  const page = location.pathname.split('/').pop() || 'index.html';
  if (page === 'index.html') return;                     // home shows copies of a few cards
  const KEY = 'ap_seen_' + page, SKEY = 'ap_base_' + page;
  const cards = Array.from(document.querySelectorAll('article.card.game[data-gid]:not(.final)'));
  if (!cards.length) return;
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
  const hash = s => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return s ? String(h) : ''; };
  const foot = (c, label) => { const d = Array.from(c.querySelectorAll('footer > div')).find(x => x.textContent.indexOf(label) === 0);
                               return d ? clean(d.textContent.slice(label.length)).replace(/^[?] */, '') : ''; };
  const line = s => /^(Not posted|Updates )/.test(s || '') ? '' : (s || '').replace(/ [(][A-Za-z]+[)]$/, '');
  const fp = c => {
    let r = '';
    const ra = c.querySelector('.gapwhy');
    if (ra) { const cl = ra.cloneNode(true); cl.querySelectorAll('.hint, .ranum').forEach(h => h.remove()); r = hash(clean(cl.textContent)); }
    const inj = c.querySelector('.injrow .injlist'), qb = c.querySelector('.qbrow');
    return { m: line(foot(c, 'Market')), p: (foot(c, 'Projected') || foot(c, 'Our line')), i: hash(clean(inj ? inj.textContent : '')), r: r,
             q: hash(clean(qb ? qb.textContent : '')) };
  };
  let base = null;
  try { base = JSON.parse(sessionStorage.getItem(SKEY) || 'null'); } catch (e) {}
  if (!base) {
    try { base = JSON.parse(localStorage.getItem(KEY) || 'null') || { t: 0, g: {} }; } catch (e) { base = { t: 0, g: {} }; }
    try { sessionStorage.setItem(SKEY, JSON.stringify(base)); } catch (e) {}
  }
  const now = { t: Date.now(), g: {} };
  cards.forEach(c => { now.g[c.dataset.gid] = fp(c); });
  try { localStorage.setItem(KEY, JSON.stringify(now)); } catch (e) {}
  if (!base.t) return;                                   // first visit: nothing to compare yet
  const G = new Set(), L = new Set(), I = new Set(), N = new Set();   // unique games (a game can show on two tabs)
  cards.forEach(c => {
    const was = base.g[c.dataset.gid], is = now.g[c.dataset.gid];
    if (!was) return;
    was.m = line(was.m);                                 // saved by an older version of this page
    const bits = [];
    if (was.m && is.m && was.m !== is.m) { bits.push('Market <b>' + was.m + '</b> → <b>' + is.m + '</b>'); L.add(c.dataset.gid); }
    else if (!was.m && is.m) { bits.push('Market line posted: <b>' + is.m + '</b>'); L.add(c.dataset.gid); }
    if (was.p && is.p && was.p !== is.p) bits.push('our line ' + was.p + ' → ' + is.p);
    if (was.i !== is.i && is.i) { bits.push(was.i ? 'injury news updated' : 'new injury news'); I.add(c.dataset.gid); }
    if (was.r !== is.r && is.r) { bits.push(was.r ? 'Research Assistant note updated' : 'new Research Assistant note'); N.add(c.dataset.gid); }
    if (was.q && was.q !== is.q) bits.push('QB update');
    if (!bits.length) return;
    G.add(c.dataset.gid);
    c.classList.add('haschg');
    const d = document.createElement('div');
    d.className = 'since';
    d.innerHTML = 'Since your last visit: ' + bits.join(' · ');
    const h = c.querySelector('header');
    if (h) h.insertAdjacentElement('afterend', d);
  });
  const n = G.size, lines = L.size, inj = I.size, notes = N.size;
  const when = new Date(base.t).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
  const bar = document.createElement('div');
  bar.className = 'sincebar';
  const parts = [lines && (lines + (lines === 1 ? ' line moved' : ' lines moved')),
                 inj && (inj + ' injury update' + (inj === 1 ? '' : 's')),
                 notes && (notes + ' research note' + (notes === 1 ? '' : 's'))].filter(Boolean);
  bar.innerHTML = n ? '<span><b>Since your last visit</b> (' + when + '): ' + n + (n === 1 ? ' game' : ' games') + ' changed' +
                      (parts.length ? ' (' + parts.join(', ') + ')' : '') + '.</span>' +
                      '<button type="button">Show only changed</button>'
                    : '<span><b>Since your last visit</b> (' + when + '): no line moves or new notes.</span>';
  const btn = bar.querySelector('button');
  if (btn) btn.addEventListener('click', () => { const on = document.body.classList.toggle('onlychg');
                                               btn.textContent = on ? 'Show all games' : 'Show only changed'; });
  const sec = cards[0].closest('section.page');
  if (sec) sec.insertBefore(bar, sec.firstChild);
})();

// Shareable game image (Dylan, 2026-11-24). Drawn in the browser from the card itself: our number vs the market,
// never a pick. Phones get the share sheet (image + link to this game's card); desktops download the image and
// copy the link.
(function () {
  const cards = Array.from(document.querySelectorAll('article.card.game[data-gid]:not(.final)'));
  if (!cards.length || !document.createElement('canvas').getContext) return;
  const css = getComputedStyle(document.documentElement);
  const DISPLAY = (css.getPropertyValue('--display') || 'sans-serif').trim();
  const SPORT = (document.title.match(/AlphaPoint (.+?) Dashboard/) || [, ''])[1], fxOf = c => c.closest('article.fx[data-sport]');
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
  const foot = (c, label) => { const d = Array.from(c.querySelectorAll('footer > div')).find(x => x.textContent.indexOf(label) === 0);
                               return d ? clean(d.textContent.slice(label.length)).replace(/^[?] */, '') : ''; };
  const toast = msg => { const t = document.createElement('div'); t.className = 'sharetoast'; t.textContent = msg;
                         document.body.appendChild(t); setTimeout(() => t.remove(), 2600); };
  const badge = side => {
    const lg = side.querySelector('.logo');
    let abbr = '', fill = '#334155', ring = '#94a3b8', ink = '#ffffff';
    if (lg) {
      const st = getComputedStyle(lg), af = getComputedStyle(lg, '::after'), bf = getComputedStyle(lg, '::before');
      abbr = (af.content || '').replace(/^["']|["']$/g, '');
      if (!abbr || abbr === 'none' || abbr === 'normal') abbr = clean(lg.textContent);
      fill = st.backgroundColor || fill; ring = bf.borderTopColor || ring; ink = af.color || st.color || ink;
    }
    const tl = side.querySelector('.gname .tlink'), gn = side.querySelector('.gname');
    return { abbr: abbr, fill: fill, ring: ring, ink: ink, name: clean(tl ? tl.textContent : gn && gn.firstChild ? gn.firstChild.textContent : side.textContent) };
  };
  const fit = (ctx, text, max, size, weight) => {
    let s = size;
    do { ctx.font = weight + ' ' + s + 'px ' + DISPLAY; s -= 2; } while (ctx.measureText(text).width > max && s > 14);
    return ctx.font;
  };
  function draw(c) {
    const W = 1200, H = 675, cv = document.createElement('canvas');
    cv.width = W; cv.height = H;
    const x = cv.getContext('2d');
    const g = x.createLinearGradient(0, 0, W, H); g.addColorStop(0, '#0b1424'); g.addColorStop(1, '#14233d');
    x.fillStyle = g; x.fillRect(0, 0, W, H);
    x.fillStyle = '#4b8dff'; x.fillRect(0, 0, W, 8);
    x.textBaseline = 'alphabetic';
    x.fillStyle = '#ffffff'; x.font = '700 34px ' + DISPLAY; x.fillText('ALPHAPOINT', 60, 78);
    const aw = x.measureText('ALPHAPOINT').width;
    x.fillStyle = '#4b8dff'; x.fillText(' SPORTS', 60 + aw, 78);
    const when = clean((c.querySelector('header span') || {}).textContent);
    x.fillStyle = '#93a0b2'; x.font = '600 26px ' + DISPLAY; x.textAlign = 'right';
    const sp = fxOf(c) ? fxOf(c).dataset.sport : SPORT;
    x.fillText((sp ? sp.toUpperCase() + '  ·  ' : '') + when.toUpperCase(), W - 60, 78); x.textAlign = 'left';
    const sides = Array.from(c.querySelectorAll(':scope > .side')).map(badge);
    sides.forEach((t, i) => {
      const cy = 170 + i * 104, cx = 104, r = 40;
      x.beginPath(); x.arc(cx, cy, r, 0, 2 * Math.PI); x.fillStyle = t.fill; x.fill();
      x.lineWidth = 7; x.strokeStyle = t.ring; x.beginPath(); x.arc(cx, cy, r - 3.5, 0, 2 * Math.PI); x.stroke();
      x.fillStyle = t.ink; x.textAlign = 'center'; x.font = fit(x, t.abbr, 58, 30, '700'); x.fillText(t.abbr, cx, cy + 10);
      x.textAlign = 'left'; x.fillStyle = '#ffffff'; x.font = fit(x, t.name, 900, 52, '700');
      x.fillText(t.name, 168, cy + 17);
      x.fillStyle = '#93a0b2'; x.font = '600 22px ' + DISPLAY; x.fillText(i === 0 ? 'AWAY' : 'HOME', 168, cy - 30);
    });
    const edge = foot(c, 'Edge') || foot(c, 'Gap'), gm = edge.match(/^([0-9.]+) points? toward (.+)$/), em = gm ? [0, gm[2], gm[1]] : null;
    const lm = Array.from(c.querySelectorAll('.lmove')).find(d => { const k = d.querySelector('.k'); return k && clean(k.textContent).indexOf('Line') === 0; });
    if (lm) {
      const lc = lm.cloneNode(true); lc.querySelectorAll('.newsflag').forEach(n => n.remove());
      const t = clean(lc.textContent).replace(/^Line[?]? */, '');
      x.fillStyle = '#93a0b2'; x.font = '700 22px ' + DISPLAY; x.fillText('LINE', 60, 352);
      x.fillStyle = '#e6ebf2'; x.font = fit(x, t, W - 190, 30, '600'); x.fillText(t, 130, 352);
    }
    const boxes = [['OUR NUMBER', (foot(c, 'Projected') || foot(c, 'Our line')), '#4b8dff'], ['MARKET', foot(c, 'Market'), '#e6ebf2'],
                   ['GAP', em ? em[2] + (em[2] === '1' ? ' pt · ' : ' pts · ') + em[1] : (edge || '—'), '#f5b942']];
    const bw = (W - 120 - 2 * 24) / 3;
    boxes.forEach((b, i) => {
      const bx = 60 + i * (bw + 24), by = 405;
      x.fillStyle = 'rgba(255,255,255,0.06)'; x.fillRect(bx, by, bw, 150);
      x.fillStyle = b[2]; x.fillRect(bx, by, 6, 150);
      x.fillStyle = '#93a0b2'; x.font = '700 22px ' + DISPLAY; x.fillText(b[0], bx + 26, by + 40);
      x.fillStyle = '#ffffff'; x.font = fit(x, b[1], bw - 48, 46, '700'); x.fillText(b[1], bx + 26, by + 108);
    });
    x.fillStyle = '#93a0b2'; x.font = '500 21px ' + DISPLAY;
    x.fillText('Research, not a pick: our model\\'s number next to the market. Lines move; check your sportsbook.', 60, 604);
    x.fillText('21+ · Gambling problem? Call or text 1-800-GAMBLER', 60, 636);
    x.textAlign = 'right'; x.fillStyle = '#ffffff'; x.font = '700 24px ' + DISPLAY;
    x.fillText(location.host || 'alphapoint', W - 60, 636); x.textAlign = 'left';
    return cv;
  }
  function link(c) {
    const sec = c.closest('section.page'), fx = fxOf(c);
    if (fx && fx.dataset.href) return new URL(fx.dataset.href + '~g-' + c.dataset.gid, location.href).href;    // Featured: link to its sport's page
    return location.origin + location.pathname + '#' + (sec ? sec.id : 'games') + '~g-' + c.dataset.gid;
  }
  async function share(c) {
    const cv = draw(c);
    const url = link(c);
    const names = Array.from(c.querySelectorAll(':scope > .side')).map(s => badge(s).name);
    const title = names.join(/Neutral/.test((c.querySelector('header') || c).textContent) ? ' vs ' : ' at ') + ': our number vs the market';
    const blob = await new Promise(r => cv.toBlob(r, 'image/png'));
    const file = new File([blob], 'alphapoint-' + c.dataset.gid + '.png', { type: 'image/png' });
    try {
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: title, text: title + ' (AlphaPoint Sports research) ' + url });
        return;
      }
    } catch (e) { if (e && e.name === 'AbortError') return; }
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = file.name; document.body.appendChild(a); a.click(); a.remove();
    try { await navigator.clipboard.writeText(url); toast('Image saved · link to this game copied'); } catch (e) { toast('Image saved'); }
  }
  cards.forEach(c => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'gshare'; b.textContent = 'Share';
    b.addEventListener('click', e => { e.stopPropagation(); share(c); });
    const chips = c.querySelector('.gchips'), acts = c.querySelector('.gacts');
    if (acts) acts.appendChild(b);
    else if (chips) chips.insertBefore(b, chips.querySelector('.gmore'));
    else { const d = document.createElement('div'); d.className = 'gchips'; d.appendChild(b); c.appendChild(d); }
  });
  window.apShareDraw = draw;            // for testing
})();

// Favorite teams (Dylan, 2026-11-24): a star next to each team name on the cards; games with a starred team move to
// the top of each day / week list. Saved per sport in this browser only.
(function () {
  const page = location.pathname.split('/').pop() || 'index.html';
  const cards = Array.from(document.querySelectorAll('article.card.game'));
  if (!cards.length) return;
  // saved per sport page; the Featured page and the home page show cards from several sports
  const keyOf = c => { const fx = c.closest('article.fx[data-sport]'); return 'ap_fav_' + (fx ? fx.dataset.sport + '.html' : page); };
  const favs = {};
  cards.forEach(c => { const k = keyOf(c); if (!favs[k]) { try { favs[k] = JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { favs[k] = []; } } });
  const isFav = (k, t) => (favs[k] || []).indexOf(t) >= 0;
  const nameOf = side => { const n = side.querySelector('.gname'); if (!n) return '';
                           const b = n.querySelector('button'); return (b ? b.textContent : n.firstChild ? n.firstChild.textContent : '').trim(); };
  const order = new Map(cards.map((c, i) => [c, i]));
  function apply() {
    document.querySelectorAll('.favbtn').forEach(b => { const on = isFav(b.dataset.fav, b.dataset.favteam);
      b.classList.toggle('on', on); b.textContent = on ? '★' : '☆';
      b.title = on ? 'Unpin ' + b.dataset.favteam : 'Pin ' + b.dataset.favteam + ': their games go first'; b.setAttribute('aria-label', b.title); });
    cards.forEach(c => c.classList.toggle('favgame', Array.from(c.querySelectorAll(':scope > .side')).some(s => isFav(keyOf(c), nameOf(s)))));
    document.querySelectorAll('.games').forEach(box => {
      const kids = Array.from(box.querySelectorAll(':scope > article.card.game'));
      const rank = c => (c.classList.contains('final') ? 2 : c.classList.contains('favgame') ? 0 : 1);
      kids.sort((a, b) => rank(a) - rank(b) || order.get(a) - order.get(b)).forEach(c => box.appendChild(c));
    });
  }
  cards.forEach(c => c.querySelectorAll(':scope > .side').forEach(s => {
    const t = nameOf(s), n = s.querySelector('.gname');
    if (!t || !n) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'favbtn'; b.dataset.favteam = t; b.dataset.fav = keyOf(c);
    b.addEventListener('click', e => { e.stopPropagation();
      const k = keyOf(c), v = favs[k]; favs[k] = v.indexOf(t) >= 0 ? v.filter(x => x !== t) : v.concat([t]);
      try { localStorage.setItem(k, JSON.stringify(favs[k])); } catch (e) {} apply(); });
    s.appendChild(b);
  }));
  apply();
})();

// Sharp & best lines: readers pick their sportsbooks (Dylan, 2026-11-29: books differ by state). Each card carries
// every book's offer with its expected value; 'Best' is the highest-value offer among the chosen books. Saved in
// this browser only; default = the state-regulated books. A bar at the top of the games list shows the choice.
(function () {
  const blocks = Array.from(document.querySelectorAll('.oddsb[data-offers]'));
  if (!blocks.length) return;
  const KEY = 'ap_books';
  const info = {}; let reg = [];
  blocks.forEach(b => { try { Object.assign(info, JSON.parse(b.dataset.books || '{}')); reg = JSON.parse(b.dataset.reg || '[]'); } catch (e) {} });
  const nm = k => (info[k] ? info[k][0] : k), grp = k => (info[k] ? info[k][1] : 'off');
  let mine = null;
  try { mine = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { mine = null; }
  const chosen = () => mine || reg;
  const fmtPt = (p, pre) => pre ? pre + p : (p === 0 ? 'PK' : (p > 0 ? '+' : '−') + Math.abs(p));
  const fmtPr = p => (p > 0 ? '+' : '−') + Math.abs(p);
  const bars = [];
  function render() {
    const on = chosen();
    blocks.forEach(b => {
      let offers = {}; try { offers = JSON.parse(b.dataset.offers); } catch (e) { return; }
      b.querySelectorAll('td[data-r]').forEach(td => {
        const r = td.dataset.r, xs = (offers[r] || []).filter(x => on.indexOf(x[2]) >= 0);
        if (!xs.length) { td.className = 'na'; td.textContent = '—'; return; }
        const x = xs.reduce((m, y) => (y[3] > m[3] ? y : m));
        const pre = r === 'o' ? 'o' : r === 'u' ? 'u' : '';
        td.className = '';
        td.innerHTML = '<b>' + fmtPt(x[0], pre) + '</b> <span class="pr">' + fmtPr(x[1]) + '</span><span class="bk">' + nm(x[2]) + '</span>';
      });
    });
    const list = on.filter(k => info[k]).map(nm);
    bars.forEach(s => { s.textContent = list.length ? list.join(', ') : 'none selected'; });
  }
  const GROUPS = [['reg', 'State-regulated sportsbooks'], ['ex', 'Exchanges & prediction markets'], ['off', 'Offshore sportsbooks']];
  function panel() {
    let p = document.getElementById('bookpanel');
    if (p) { p.remove(); return; }
    p = document.createElement('div'); p.id = 'bookpanel'; p.className = 'bookpanel';
    const on = chosen();
    const box = k => '<label><input type="checkbox" value="' + k + '"' + (on.indexOf(k) >= 0 ? ' checked' : '') + '> ' + nm(k) + '</label>';
    p.innerHTML = '<div class="bph"><b>Your sportsbooks</b><button type="button" class="bpx" aria-label="Close">×</button></div>'
      + '<p class="hint">Check the books you can bet at. Best shows the best-value line among them. Saved in this browser.</p>'
      + GROUPS.map(([g, label]) => { const ks = Object.keys(info).filter(k => grp(k) === g).sort((a, b) => nm(a).localeCompare(nm(b)));
                                     return ks.length ? '<div class="bpg">' + label + '</div>' + ks.map(box).join('') : ''; }).join('')
      + '<div class="bpb"><button type="button" data-set="reg">State-regulated only</button><button type="button" data-set="all">All</button></div>';
    document.body.appendChild(p);
    const save = () => { mine = Array.from(p.querySelectorAll('input:checked')).map(i => i.value);
                         try { localStorage.setItem(KEY, JSON.stringify(mine)); } catch (e) {} render(); };
    p.querySelectorAll('input').forEach(i => i.addEventListener('change', save));
    p.querySelectorAll('[data-set]').forEach(btn => btn.addEventListener('click', () => {
      p.querySelectorAll('input').forEach(i => { i.checked = btn.dataset.set === 'all' || reg.indexOf(i.value) >= 0; }); save(); }));
    p.querySelector('.bpx').addEventListener('click', () => p.remove());
  }
  // the bar: top of each tab that has game cards with lines
  const pages = new Set(blocks.map(b => b.closest('section.page') || document.body));
  pages.forEach(pg => {
    const bar = document.createElement('div'); bar.className = 'bookbar';
    bar.innerHTML = '<span class="bbl">Your sportsbooks</span> <span class="bbn"></span> <button type="button" class="bookbtn">Change</button>';
    const first = pg.querySelector('.sechead') || pg.firstChild;
    pg.insertBefore(bar, first);
    bars.push(bar.querySelector('.bbn'));
  });
  document.querySelectorAll('.bookbtn').forEach(b => b.addEventListener('click', e => { e.stopPropagation(); panel(); }));
  render();
})();

// How to read a card (Dylan, 2026-11-24 banner; 2026-12-03 walkthrough on one real card). Starts by itself on the first
// visit (once per browser), Skip or Done ends it for good, and the 'How to read a card' link in the header replays it.
(function () {
  const SEEN = 'ap_tip_seen';
  const pick = () => {
    const cards = Array.from(document.querySelectorAll('section.page.on article.card.game:not(.final)')).filter(c => c.offsetParent);
    const has = (c, t) => { const d = c.querySelector('dialog'); return d && d.textContent.indexOf(t) >= 0; };
    return cards.find(c => c.querySelector('.gra') && has(c, 'Sharp market')) || cards.find(c => c.querySelector('.gra')) || cards[0];
  };
  let stepNo = 0, steps = [], card = null, pop = null, on = null, note = null;
  const clear = () => {
    if (on) on.classList.remove('tour-on'); on = null;
    if (note) note.remove(); note = null;
    const d = card && card.querySelector('dialog'); if (d && d.open) d.close();
  };
  const end = () => { clear(); if (pop) pop.remove(); pop = null; try { localStorage.setItem(SEEN, '1'); } catch (e) {} };
  const show = () => {
    clear();
    const s = steps[stepNo];
    if (s.modal) { const d = card.querySelector('dialog'); if (d && !d.open) apDetails(d); }
    on = s.el(); if (on) { on.classList.add('tour-on'); on.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
    pop.innerHTML = '<div class="tourh">' + (stepNo + 1) + ' of ' + steps.length + ' · ' + s.t + '</div><p>' + s.b + '</p>' +
      '<div class="tourb"><button type="button" data-a="skip">Skip</button>' + (stepNo ? '<button type="button" data-a="back">Back</button>' : '') +
      '<button type="button" data-a="next" class="go">' + (stepNo === steps.length - 1 ? 'Done' : 'Next') + '</button></div>';
    if (s.modal) {       // the pop-up covers the page: put the explanation inside it, above the highlighted row
      note = pop; pop.classList.add('inline');
      if (on) on.parentNode.insertBefore(pop, on);
    } else { pop.classList.remove('inline'); document.body.appendChild(pop); }
  };
  const start = () => {
    card = pick(); if (!card) return;
    const f = card.querySelectorAll('footer > div');
    const dlg = card.querySelector('dialog');
    const sharp = dlg && Array.from(dlg.querySelectorAll('.lmove')).find(x => x.textContent.indexOf('Sharp market') >= 0);
    steps = [
      { t: 'Our line', b: 'This is the number our ratings project for this game: the favorite and by how many points.', el: () => f[0] },
      { t: 'The market', b: 'The posted line from the sportsbooks. On the line below, the blue dot is ours and the open circle is the market.', el: () => f[1] },
      { t: 'The gap', b: 'How far apart the two numbers are, and which side our number likes. 3+ points is highlighted. It is a reason to look closer, not a bet.', el: () => f[2] }
    ];
    if (f[2] && f[2].textContent.indexOf('Gap') === 0) {      // NBA / NHL: market-based ratings, a gap is not an edge
      const pct = f[0].textContent.indexOf('%') >= 0;
      steps[0].b = 'This is where the line would be going by how the market has rated these teams lately' + (pct ? ': the favorite, its chance to win and the fair price.' : ': the favorite and by how many points.');
      steps[2].b = 'How far apart the two numbers are. ' + (pct ? '5%' : '3 points') + ' or more is highlighted. It usually means something changed, like an injury' + (pct ? ' or the goalie' : '') + '. It is something to explain, not a bet.';
    }
    const ra = card.querySelector('.gra');
    if (ra) steps.push({ t: 'Research Assistant', b: 'A one-line read on why the gap exists: news, injuries, matchup or a stale number. Researched only when a gap is big enough to matter.', el: () => ra });
    if (sharp) steps.push({ t: 'Pinnacle move', modal: true, b: 'Pinnacle is a sharp sportsbook. This row shows its line when we first saw the game and now. If it has moved toward our number, informed money may agree; if away, ask what it knows.', el: () => sharp });
    stepNo = 0;
    try { localStorage.setItem(SEEN, '1'); } catch (e) {}
    if (pop) pop.remove();
    pop = document.createElement('div'); pop.className = 'tourpop'; pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', 'How to read a card');
    pop.addEventListener('click', e => {
      const a = e.target.getAttribute && e.target.getAttribute('data-a'); if (!a) return;
      if (a === 'skip' || (a === 'next' && stepNo === steps.length - 1)) end();
      else { stepNo += a === 'next' ? 1 : -1; show(); }
    });
    show();
  };
  document.querySelectorAll('.tourbtn').forEach(b => b.addEventListener('click', () => { end(); start(); }));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && pop && pop.isConnected) end(); });
  let seen = true;
  try { seen = !!localStorage.getItem(SEEN); } catch (e) {}
  if (!seen) start();
})();
"""


# On every page (Dylan, 2026-11-22: disclaimers before the site goes public). The full text is legal.html (build_site).
LEGAL = ('Research and education only: not betting, financial or legal advice, and no result is guaranteed. 21+ '
         '(or the legal age where you live); bet only where it is legal. Research Assistant and Injury Wire notes '
         'are written with AI from the linked sources and can contain errors. Gambling problem? Call or text '
         '<a href="tel:18004262537">1-800-GAMBLER</a>. Not affiliated with any league, team, sportsbook or data provider; '
         'team names and logos belong to their owners. <a href="legal.html">Disclaimer &amp; responsible gaming</a><br>'
         f'© {date.today().year} AlphaPoint Sports. All rights reserved. Our ratings, projections, '
         'fair lines and research may not be copied, scraped, republished or resold without our written permission. '
         '<a href="legal.html#copyright">Copyright &amp; use</a> · '
         'Contact: <a href="mailto:hello@alphapointsports.com">hello@alphapointsports.com</a>')


def _clock(v):
    """'Nov 23, 01:43 PM' -> 'Nov 23, 1:43 PM ET' (one format on every page; the build runs on Eastern time)."""
    v = re.sub(r'(\D)0(\d:\d\d)', r'\1\2', str(v))
    return v if v.endswith(' ET') else v + ' ET'


# Logo B, "Peak point" (Dylan, 2026-12-14): the same drawing as make_brand.icon(), on a 160-unit grid
LOGO_SVG = ('<svg class="logo-mk" viewBox="0 0 160 160" aria-hidden="true"><rect x="4" y="4" width="152" height="152" rx="32" '
            'fill="#0b1a2e" stroke="#2a3d57" stroke-width="6"/><polyline points="40,124 80,58 120,124" fill="none" '
            'stroke="#fff" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>'
            '<circle cx="80" cy="34" r="14" fill="#4b8dff"/></svg>')


# One row of sport links on every page (2026-12-15: move between sports without going back to the home page)
SITE_NAV = [('featured.html', 'Featured'), ('nfl.html', 'NFL'), ('cfb.html', 'CFB'), ('cbb.html', 'CBB'), ('nba.html', 'NBA'), ('nhl.html', 'NHL')]


def site_nav(league):
    return '<nav class="sports" aria-label="Sports">' + ''.join(
        f'<a href="{p}"{" aria-current=page" if n.lower() == str(league).lower() else ""}>{n}</a>' for p, n in SITE_NAV) + '</nav>'


def render_page(*, title, league, headline, meta_items, tabs, footer, extra='', subtitle=''):
    """
    tabs: list of (id, label, html). The first tab opens by default (or the one in the link's #hash).
    meta_items: list of (label, value) shown in the masthead. extra: markup after the page (team pop-up).
    subtitle: optional line under the headline.
    Returns the page as a fragment (title, fonts, style, markup, script).
    """
    first = [t for t in tabs if t[0] in ('games', 'sched', 'week')]   # Dylan, 2026-11-23: open on today's games
    tabs = first + [t for t in tabs if t not in first]
    meta_items = [(k_, _clock(v) if k_ == 'Updated' else v) for k_, v in meta_items]
    meta = ''.join(f'<span>{esc(k)} <b>{esc(v)}</b></span>' for k, v in meta_items)
    if league != 'Home':   # outside the tab bar: a role="tablist" may only contain tabs (screen readers)
        meta += '<span class="navs"><a class="navlink" href="index.html#guide">How to use</a>'
        meta += '<button type="button" class="navlink tourbtn">How to read a card</button></span>'
    nav = ''.join(f'<button data-page="{tid}" role="tab">{esc(lbl)}</button>' for tid, lbl, _ in tabs)
    pages = ''.join(f'<section class="page" id="{tid}">{body}</section>' for tid, _, body in tabs)
    logo_css = badge_css()
    return f"""<title>{esc(title)}</title>
<meta name="claude:viewport-fit-sides" content="cover">
{FONTS}
<style>{CSS}</style>
<style>{logo_css}</style>
<header class="mast"><div class="wrap">
  <div class="brandrow">
    <div class="brand"><a class="mark" href="index.html" title="AlphaPoint Sports home">{LOGO_SVG}Alpha<span>Point</span> Sports</a><span class="league">{esc(league)}</span></div>
    <div class="meta">{meta}</div>
  </div>
  {site_nav(league)}
  <h1 class="title{' has-sub' if subtitle else ''}">{esc(headline)}</h1>{f'<p class="subtitle">{esc(subtitle)}</p>' if subtitle else ''}
  <nav class="tabs" role="tablist">{nav}</nav>
  <button type="button" class="tabmore" aria-label="More tabs" tabindex="-1">&rsaquo;</button>
</div></header>
<main><div class="wrap">{pages}</div></main>
<footer class="foot"><div class="wrap">{footer}<p class="legal">{LEGAL}</p></div></footer>
{extra}
<script>{JS}</script>"""


def write_outputs(page, html_path, share_path, no_browser_env):
    """Write the shareable fragment and a full local page; open the local page unless the env var is set."""
    share = page
    with open(share_path, 'w', encoding='utf-8') as f:
        f.write(share)
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
                f'</head>\n<body>\n{page}\n</body>\n</html>')
    print(f'\n  Dashboard saved → {os.path.abspath(html_path)}')
    print(f'  Shareable copy  → {os.path.abspath(share_path)}')
    if not os.environ.get(no_browser_env):
        webbrowser.open('file://' + os.path.abspath(html_path))
