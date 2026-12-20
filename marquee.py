"""
marquee.py — AlphaPoint Sports: the biggest upcoming games in every league (Dylan, 2026-12-20: the home page shows
"upcoming marquee games across any of the leagues", picked by how popular they are, not by our gap with the market).

Reads the finished league pages, so every league is judged the same way and nothing extra is downloaded. A game's score:
  league       how many people usually watch: NFL first, then college football, NBA, college basketball, NHL
  stage        College Football Playoff, other bowls, NCAA tournament
  window       NFL prime time / holiday window; for the others the TV network, when we know it
  following    teams with a national fan base (FOLLOWING); this is a judgement call, edit it freely
  teams        how good both teams are (our power ratings), and a Top 25 clash in college
  closeness    a close line adds a little, a lopsided one takes some away
  soon         a little less for every day away
Each extra game from the same league then costs VARIETY points, so one league can't fill the whole list.
"""
import html
import os
import re
from datetime import datetime, timedelta

LEAGUE = {'nfl': 40, 'cfb': 20, 'nba': 17, 'cbb': 13, 'nhl': 8}
DEPTH = {'nfl': 32, 'cfb': 50, 'nba': 30, 'cbb': 60, 'nhl': 32}        # rank at which the quality points reach zero
QUALITY, CLASH, WINDOW, CLOSE, LOPSIDED, PER_DAY, VARIETY = 14, 12, 16, 4, -8, 1.5, 7
STAGE = [(r'playoff|national championship|cfp', 34), (r'final four|elite eight|ncaa tournament', 30), (r'bowl', 4)]
NETWORK = [(r'\b(ABC|CBS|FOX|NBC)\b', 9), (r'\b(ESPN|TNT|Prime|Peacock)\b', 6), (r'.', 2)]
CLOSE_LINE = {'nfl': 3.5, 'cfb': 3.5, 'nba': 4.5, 'cbb': 4.5}
WIDE_LINE = {'nfl': 12, 'cfb': 17, 'nba': 12, 'cbb': 14}

# National fan bases (2 = draws a big audience against anyone, 1 = well above average for the league)
FOLLOWING = {
    'nfl': {2: 'Cowboys Chiefs Steelers Packers Eagles 49ers Bills', 1: 'Patriots Bears Giants Ravens Lions Broncos Rams Raiders Vikings Seahawks'},
    'nba': {2: 'Lakers|Warriors|Celtics|Knicks|Spurs', 1: 'Bulls|Heat|Mavericks|Thunder|Nuggets|76ers|Cavaliers|Bucks|Timberwolves|Rockets'},
    'nhl': {2: 'Maple Leafs|Canadiens|Bruins|Rangers|Blackhawks', 1: 'Red Wings|Penguins|Oilers|Golden Knights|Flyers|Capitals|Avalanche|Panthers'},
    'cfb': {2: 'Alabama|Ohio State|Georgia|Michigan|Notre Dame|Texas|Penn State|LSU|Oklahoma|USC',
            1: 'Tennessee|Florida|Oregon|Auburn|Nebraska|Florida State|Clemson|Miami|Wisconsin|Texas A&M|Indiana|Iowa|Colorado|South Carolina|BYU|Ole Miss'},
    'cbb': {2: 'Duke|North Carolina|Kentucky|Kansas|UConn', 1: "Michigan State|Indiana|Louisville|Syracuse|UCLA|Arizona|Gonzaga|Villanova|Michigan|Purdue|Houston|Illinois|Arkansas|Tennessee|St. John's|Florida|Ohio State"},
}
_FOL = {lg: {t: pts for pts, ts in d.items() for t in (ts.split('|') if '|' in ts else ts.split())} for lg, d in FOLLOWING.items()}

CARD = re.compile(r'<section class="page" id="(\w+)"|<div class="sechead"><h2>([^<]*)</h2>|<article class="card game gx([^"]*)"([^>]*)>(.*?)</article>', re.S)


def text(h):
    h = re.sub(r'<button type="button" class="tip".*?</button>|<i class="fcity">.*?</i>|<small>.*?</small>', '', h, flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', h))).strip()


def _when(when, day, now):
    """Kickoff from 'Sun 12/20 · 8:20 PM ET', or '3:00 PM ET' under a 'Sunday, Dec 20' heading; None if not set."""
    t = re.search(r'(\d{1,2}:\d\d [AP]M)', when)
    d = re.search(r'(\d{1,2})/(\d{1,2})', when)
    if not t or 'started' in when:
        return None
    try:
        if d:
            base = datetime(now.year, int(d.group(1)), int(d.group(2)))
        else:
            m = re.search(r'([A-Z][a-z]{2}) (\d{1,2})$', day or '')
            base = datetime.strptime(f'{m.group(1)} {m.group(2)} {now.year}', '%b %d %Y')
    except (AttributeError, ValueError):
        return None
    if base < now - timedelta(days=180):          # a January game read in December
        base = base.replace(year=base.year + 1)
    c = datetime.strptime(t.group(1), '%I:%M %p')
    return base.replace(hour=c.hour, minute=c.minute)


def read_page(league, s, now=None, tv=None):
    """Every game still to start on a finished league page, with what score() needs."""
    now = now or datetime.now()
    abbr = dict(re.findall(r'\.(tb-[\w-]+)::after\{content:"([^"]+)"', s))
    ranks = {}
    table = re.search(r'id="power-table".*?</table>', s, re.S)
    for r in re.findall(r'<tr\b.*?</tr>', table.group(0), re.S) if table else []:
        m = re.search(r'class="rank">(\d+)<.*?(tb-[\w-]+)', r, re.S)
        if m:
            ranks[m.group(2)] = int(m.group(1))
    out, tab, day = [], 'games', ''
    for m in CARD.finditer(s):
        if m.group(1):
            tab = m.group(1)
            continue
        if m.group(2) is not None:
            day = m.group(2)
            continue
        if 'final' in m.group(3) or tab == 'featured':
            continue
        front = m.group(5).split('<dialog')[0]
        gid = re.search(r'data-gid="([^"]+)"', m.group(4))
        head = re.search(r'<header><span>(.*?)</span><span>(.*?)</span>', front, re.S)
        kick = _when(text(head.group(1)), day, now) if head else None
        sides = re.findall(r'<div class="side".*?</div>', front, re.S)
        if not gid or not kick or kick <= now or len(sides) != 2:
            continue
        cls = [(re.search(r'\btb-[\w-]+', x) or [None])[0] for x in sides]
        names = [text(re.search(r'<span class="gname">(.*?)</span>', x, re.S).group(1)) for x in sides]
        vals = {}
        for c in ('gours', 'gmkt', 'ggap'):
            v = re.search(rf'<div class="{c}[^"]*"><span class="k">.*?</span>(.*?)</div>', front, re.S)
            vals[c] = text(v.group(1)) if v else ''
        num = next((x for x in (re.search(r' [−-](\d+(?:\.\d+)?)$', vals[c]) for c in ('gmkt', 'gours')) if x), None)      # ours until a line is up
        tags = ' '.join(re.findall(r'class="gtag[^"]*"[^>]*title="([^"]*)"', front))
        out.append({'league': league, 'gid': gid.group(1), 'href': f'{league}.html#{tab}~g-{gid.group(1)}', 'kick': kick,
                    'names': names, 'cls': cls, 'abbr': [abbr.get(c, n[:3].upper()) for c, n in zip(cls, names)],
                    'ranks': [ranks.get(c) for c in cls], 'ours': vals['gours'], 'market': vals['gmkt'], 'gap': vals['ggap'],
                    'neutral': 'Neutral' in head.group(2), 'line': float(num.group(1)) if num else None,
                    'stage': html.unescape(tags), 'tv': (tv or {}).get(gid.group(1)) or '', 'clash': False})
    return out


def score(g, now=None):
    now, lg = now or datetime.now(), g['league']
    s = LEAGUE[lg]
    s += next((p for rx, p in STAGE if re.search(rx, g['stage'], re.I)), 0)
    if lg == 'nfl':
        import featured
        s += WINDOW if featured.nfl_slot(g['kick'], g['neutral']) else 0
    elif g['tv']:
        s += next(p for rx, p in NETWORK if re.search(rx, g['tv']))
    s += sum(4 * _FOL[lg].get(n, 0) for n in g['names'])
    s += sum(QUALITY / 2 * max(0.0, 1 - (r - 1) / DEPTH[lg]) for r in g['ranks'] if r)
    s += CLASH if g['clash'] else 0
    if g['line'] is not None and lg in CLOSE_LINE:
        wide = g['line'] / WIDE_LINE[lg]
        s += CLOSE if g['line'] <= CLOSE_LINE[lg] else LOPSIDED * min(wide, 3) if wide >= 1 else 0
    return s - PER_DAY * max(0, (g['kick'].date() - now.date()).days)


def pick(games, n=8, days=7, now=None):
    """The n biggest games of the next `days` days, best first, with VARIETY taken off for each repeat of a league."""
    now = now or datetime.now()
    left = [(score(g, now), g) for g in games if g['kick'].date() <= now.date() + timedelta(days=days)]
    out, used = [], {}
    while left and len(out) < n:
        best = max(left, key=lambda x: (x[0] - VARIETY * used.get(x[1]['league'], 0), -x[1]['kick'].timestamp()))
        left.remove(best)
        used[best[1]['league']] = used.get(best[1]['league'], 0) + 1
        out.append(best[1])
    return out


def load(site, leagues, tv=None, clash=(), now=None):
    out = []
    for lg in leagues:
        path = os.path.join(site, f'{lg}.html')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                out += read_page(lg, f.read(), now, tv)
    for g in out:
        g['clash'] = g['gid'] in clash
    return out
