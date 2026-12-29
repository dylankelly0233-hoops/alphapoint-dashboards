"""
nfl_playoffs.py: nfl-playoffs.html, one address for the whole NFL postseason (Dylan, 2026-12-29).

Before the bracket is set it shows the playoff picture: the seeds if the season ended today (nfl_seeds.py) and where our line
would start for each first-round game. Once the games are scheduled it shows them round by round, with the same line and
market as the game cards, then the final scores. Scores only: nothing here says how our number did.

nfl_dashboard.py calls save(); build_site.py calls page().
"""
import json
import os
from datetime import datetime

import dashboard_theme as theme
import game_pages as gp
import nfl_seeds

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, 'nfl_playoffs.json')
MIN_GAMES = 176            # of 272: before about week 12 a playoff picture says little
DATES = {2026: [('Wild Card', 'January 16\u201318'), ('Divisional Round', 'January 23\u201324'), ('Conference Championship', 'January 31'),
                ('Super Bowl', 'February 14, SoFi Stadium')]}
CSS = """
.pop { max-width: 1000px; } .pop > p { max-width: 72ch; font-size: 16px; line-height: 1.55; } .pop a { color: var(--accent); }
.pop h2 { margin: 30px 0 10px; font: 700 24px/1.15 var(--display); } .pop h3 { margin: 0 0 4px; font: 700 18px/1.2 var(--display); }
.pocols { display: grid; grid-template-columns: 1fr 1fr; gap: 26px 40px; }
.poseeds { width: 100%; border-collapse: collapse; font-size: 15px; }
.poseeds th { padding: 8px 6px; font: 600 13px/1.2 var(--body); color: var(--muted); text-align: right; border-bottom: 3px solid var(--rule); }
.poseeds td { padding: 7px 6px; text-align: right; border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; }
.poseeds .tl { text-align: left; } .poseeds .pot { display: flex; align-items: center; gap: 9px; font-weight: 700; } .poseeds .pocut td { border-bottom: 3px solid var(--rule); }
.poseeds .poout td, .poseeds .ponext td { color: var(--muted); } .poseeds .ponext .pot { font-weight: 500; }
.pogame { padding: 13px 0; border-bottom: 1px solid var(--line); } .pogame:first-of-type { border-top: 3px solid var(--rule); }
.potm { display: flex; align-items: center; gap: 9px; padding: 3px 0; font: 700 18px/1.2 var(--display); }
.potm i { font: 600 13px/1 var(--body); color: var(--muted); min-width: 10px; } .potm b { margin-left: auto; } .potm.lost { color: var(--muted); font-weight: 500; }
.poline { margin: 6px 0 0; font-size: 15px; } .poline span { color: var(--muted); } .poline > * + * { margin-left: 14px; }
.podate { margin: 0 0 6px; font-size: 14px; color: var(--muted); }
@media (max-width: 760px) { .poline > a { display: block; width: fit-content; margin: 5px 0 0; } .pocols { grid-template-columns: 1fr; } .pop h2 { margin-top: 24px; } }
"""


def _num(x):
    return None if x is None or x != x else float(x)


def save(full, power, divisions, hfa, name, colors):
    """What the page needs from the NFL build. full: this season's schedule; power: our ratings; colors: abbr -> [main, second]."""
    try:
        reg = full[full['game_type'] == 'REG']
        done = reg[reg['result'].notna()]
        if len(done) < MIN_GAMES:
            if os.path.exists(FILE):
                os.remove(FILE)
            return
        played = list(zip(done['home_team'], done['away_team'], done['home_score'], done['away_score']))
        t, conf = nfl_seeds.standings(played, divisions)
        todo = reg[reg['result'].isna()]
        still = nfl_seeds.alive(played, zip(todo['home_team'], todo['away_team']), divisions)
        order = power.sort_values('composite', ascending=False)
        rank = {a: i for i, a in enumerate(order['abbr'], 1)}
        rating = {a: _num(v) for a, v in zip(power['abbr'], power['composite'])}
        season = int(str(full['game_id'].iloc[0])[:4])
        post = full[(full['game_type'] != 'REG')]
        out = {'season': season, 'hfa': hfa, 'left': int(len(reg) - len(done)),
               'teams': {a: {'name': name(a), 'colors': colors(a), 'rating': rating.get(a), 'rank': rank.get(a), 'record': t.record(a)} for a in t.div},
               'seeds': {c: {'in': (w + r)[:7], 'next': still[c]} for c, (w, r) in conf.items()},
               'games': [{'gid': g.game_id, 'week': int(g.week), 'away': g.away_team, 'home': g.home_team, 'neutral': bool(g.neutral),
                          'kick': f'{g.gameday} {g.gametime}' if isinstance(g.gametime, str) else f'{g.gameday}',
                          'score': [int(g.away_score), int(g.home_score)] if g.result == g.result else None}
                         for g in post.sort_values(['week', 'gameday', 'gametime']).itertuples()]}
        with open(FILE, 'w', encoding='utf-8') as f:
            json.dump(out, f)
    except Exception as e:                                  # never stop the NFL page
        print(f'  ! playoff page data: {type(e).__name__}: {e}')


def load():
    try:
        with open(FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def nick(n):
    return n.split()[-1]


def _when(k):
    fmt = '%Y-%m-%d %H:%M' if ' ' in k else '%Y-%m-%d'
    try:
        d = datetime.strptime(k, fmt)
    except ValueError:
        return ''
    day = f'{d:%A, %B} {d.day}'
    return day + (f' \u00b7 {d.hour % 12 or 12}:{d:%M} {d:%p} ET' if ' ' in k else '')


def _team(T, a, seed, score=None, lost=False):
    x = T[a]
    return (f'<div class="potm{" lost" if lost else ""}"><i>{seed}</i>{theme.logo_img(x["name"], x["badge"], "sm")}<span>{theme.esc(nick(x["name"]))}</span>'
            + (f'<b>{score}</b>' if score is not None else '') + '</div>')


def our_line(T, away, home, hfa):
    """Where our line starts: the rating gap plus home field, written as on the cards."""
    m = theme.round_half(T[home]['rating'] - T[away]['rating'] + hfa)
    return 'Pick' if abs(m) < .25 else f'{theme.esc(nick(T[home if m > 0 else away]["name"]))} \u2212{theme.spread_num(abs(m))}'


def picture(d):
    """The first round if the season ended today."""
    T, cols = d['teams'], ''
    for c in ('AFC', 'NFC'):
        s = d['seeds'][c]['in']
        games = ''.join(f'<div class="pogame">{_team(T, s[8 - i], 9 - i)}{_team(T, s[i - 1], i)}'
                        f'<p class="poline"><span>Our line would start at</span> <b>{our_line(T, s[8 - i], s[i - 1], d["hfa"])}</b></p></div>' for i in (2, 3, 4))
        cols += f'<section><h3>{c}</h3><p class="podate">{theme.esc(nick(T[s[0]]["name"]))} would have the week off as the No. 1 seed</p>{games}</section>'
    return cols


def rounds(d, cards, site):
    """Every scheduled playoff game, the round being played first. cards: {game id: the card's lines} for games still to come."""
    T, seed = d['teams'], {a: i for c in d['seeds'].values() for i, a in enumerate(c['in'], 1)}
    by = {}
    for g in d['games']:
        by.setdefault(g['week'], []).append(g)
    live = [w for w in by if any(g['score'] is None for g in by[w])]
    out = ''
    for w in sorted(live) + sorted((w for w in by if w not in live), reverse=True):
        games = ''
        for g in by[w]:
            sc, c = g['score'], cards.get(g['gid'])
            a, h = g['away'], g['home']
            url = f'nfl-{gp.slug(nick(T[a]["name"]))}-{gp.slug(nick(T[h]["name"]))}-{gp.slug(gp.ROUNDS.get(w, f"Week {w}"))}-{d["season"]}.html'
            link = f'<a href="{url}">{"See the numbers from before the game" if sc else "Injuries and research"}</a>' if os.path.exists(os.path.join(site, url)) else ''
            if sc:
                line = f'<span>Final</span>{link}'
            elif c:
                line = (f'<span>Our line</span> <b>{theme.esc(c["ours"])}</b> ' if c['ours'] else '') + (
                    f'<span>Market</span> <b>{theme.esc(c["market"])}</b> ' if c['market'] else '<span>No market line yet</span> ') + link
            else:
                line = link
            games += (f'<div class="pogame"><p class="podate">{_when(g["kick"])}</p>{_team(T, a, seed.get(a, ""), sc and sc[0], bool(sc) and sc[0] < sc[1])}'
                      f'{_team(T, h, seed.get(h, ""), sc and sc[1], bool(sc) and sc[1] < sc[0])}<p class="poline">{line}</p></div>')
        out += f'<h2>{gp.ROUNDS.get(w, "Playoffs")}</h2><div class="pocols pogames">{_columns(by[w], games, d)}</div>'
    return out


def _columns(games, html_, d):
    """AFC on the left, NFC on the right; the Super Bowl stands alone."""
    parts = ['<div class="pogame">' + x for x in html_.split('<div class="pogame">')[1:]]
    side = {a: c for c, s in d['seeds'].items() for a in s['in']}
    if any(side.get(g['home']) != side.get(g['away']) for g in games):
        return f'<section>{"".join(parts)}</section>'
    bye = lambda c: f'<p class="podate">{theme.esc(nick(d["teams"][d["seeds"][c]["in"][0]]["name"]))} have the week off as the No. 1 seed</p>' if games[0]['week'] == 19 else ''
    return ''.join(f'<section><h3>{c}</h3>{bye(c)}{"".join(p for p, g in zip(parts, games) if side.get(g["home"]) == c)}</section>' for c in ('AFC', 'NFC'))


def seeds_html(d):
    T, cols = d['teams'], ''
    out = {g['away'] if g['score'][0] < g['score'][1] else g['home'] for g in d['games'] if g['score']}
    for c in ('AFC', 'NFC'):
        s = d['seeds'][c]
        rows = ''
        for i, a in enumerate(s['in'] + ([] if d['games'] else s['next']), 1):
            x, r = T[a], T[a]['rating']
            cls = ' '.join(k for k, on in (('pocut', i == 7 and s['next'] and not d['games']), ('ponext', i > 7), ('poout', a in out)) if on)
            rows += (f'<tr{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}><td class="tl">{i if i < 8 else ""}</td><td class="tl"><span class="pot">{theme.logo_img(x["name"], x["badge"], "sm")}{theme.esc(nick(x["name"]))}</span></td>'
                     f'<td>{x["record"]}</td><td><b>{"" if r is None else f"{r:+.1f}".replace("-", chr(8722))}</b></td><td>{x["rank"] or ""}</td></tr>')
        cols += (f'<section><h3>{c}</h3><table class="poseeds"><thead><tr><th class="tl" scope="col">Seed</th><th class="tl" scope="col">Team</th><th scope="col">Record</th>'
                 f'<th scope="col">Our rating</th><th scope="col">NFL rank</th></tr></thead><tbody>{rows}</tbody></table></section>')
    return f'<div class="pocols">{cols}</div>'


def page(site, cards):
    """(search title, description, body), or None when there is nothing to show yet."""
    d = load()
    if not d or any(d['teams'][a]['rating'] is None for c in d['seeds'].values() for a in c['in']):
        return None
    for a, x in d['teams'].items():
        x['badge'] = theme.team_badge(f'nfl_{a}', a, *x['colors']) if x['colors'] else None
    now, yr = datetime.now(), d['season'] + 1
    day = f'{now:%B} {now.day}, {now.year}'
    T, live = d['teams'], bool(d['games'])
    top = [nick(T[d['seeds'][c]['in'][0]]['name']) for c in ('AFC', 'NFC')]
    dates = ''.join(f'<li><b>{r}</b>: {w}</li>' for r, w in DATES.get(d['season'], []))
    how = ('<h2>How the playoffs work</h2><p>Seven teams from each conference get in: the four division winners, then the three best records left. '
           'The No. 1 seed skips the first round. The better seed plays at home until the Super Bowl, and the best seed left always plays the worst seed left. '
           'Ties in the standings are settled by the league\u2019s own tiebreakers, starting with the games between the tied teams.</p>'
           + (f'<ul>{dates}</ul>' if dates else ''))
    more = ('<p><a href="nfl.html">Every NFL game</a> \u00b7 <a href="nfl-power-ratings.html">All 32 teams ranked</a> \u00b7 '
            '<a href="how-to-read-betting-lines.html">How to read a betting line</a></p>')
    note = ('A rating is how many points better or worse than an average team we think a team is. The gap between two teams, plus home field, '
            'is where our line for a game starts.')
    if live:
        title = f'NFL Playoffs {yr}: Bracket, Lines & Scores | AlphaPoint Sports'
        desc = f'Every {yr} NFL playoff game in one place: the bracket, our line next to the market and final scores. Updated {day}.'
        body = (f'<p>Every playoff game, round by round, with our line next to the market. Updated {day}.</p>{rounds(d, cards, site)}'
                f'<h2>The 14 playoff teams</h2><p>{note}</p>{seeds_html(d)}')
    else:
        left = d['left']
        title = f'NFL Playoff Picture {yr}: Seeds & Matchups | AlphaPoint Sports'
        desc = f'The NFL playoff picture as of {day}: AFC and NFC seeds, who would play whom, and our rating for every team. No. 1 seeds: {top[0]} and {top[1]}.'
        first = ('If the season ended today' if left else 'The first round')
        body = (f'<p>The {"seeds if the season ended today" if left else "final seeds"}, who would play whom and how we rate each team. '
                f'Updated {day}{f", with {left} regular-season games left" if left else ""}.</p>'
                f'<h2>{first}</h2><div class="pocols">{picture(d)}</div>'
                f'<h2>{"Seeds right now" if left else "Seeds"}</h2><p>{note}{" Teams under the thick line are out for now but can still get in." if any(s["next"] for s in d["seeds"].values()) else ""}</p>{seeds_html(d)}')
    return title, desc, f'<div class="pop">{body}{how}{more}</div>'
