"""
odds_api.py
AlphaPoint Sports: sportsbook lines from The Odds API (the-odds-api.com), licensed for display on a website.
Dylan Kelly

Trial since 2026-11-29 (free plan, 500 credits a month), NFL only. One fetch = spreads + totals from the US books
plus Pinnacle (only in the 'eu' region) = 4 credits. The hourly builds call the API at most three times a day and
reuse the saved copy otherwise:
  am    10:00-11:59 ET, the day's lines
  pm    17:00-18:59 ET, after practice and injury reports
  pre   within 90 minutes before a day's first kickoff (the nearest thing to a closing line)
With the exchanges region (us_ex) a fetch costs 6 credits: about 460 a month. Each response reports the credits left; below CREDIT_FLOOR the build stops
calling and keeps showing the last fetch. On the paid plan, set SLOTS = None to fetch every build.

Shown on game cards (derived values, which the terms allow): the sharp line (Pinnacle, a market-making book known for
taking the largest bets) and the best price on each side among the US books.
Key: the ODDS_API_KEY environment variable (a GitHub Actions secret; never commit it).
"""

import json
import os
from datetime import datetime, timedelta

import pandas as pd
import requests

BASE = 'https://api.the-odds-api.com/v4/sports'
SPORT_KEYS = {'nfl': 'americanfootball_nfl'}
CREDIT_FLOOR = 40
SLOTS = True              # trial: three fetch windows a day (see above); None = every build
SHARP = 'pinnacle'
PRICE_RANGE = (-200, 170)   # 'best' ignores prices outside this: misquotes or alternate numbers, not main lines
US_BOOKS = {'betonlineag': 'BetOnline', 'betmgm': 'BetMGM', 'betrivers': 'BetRivers', 'betus': 'BetUS',
            'bovada': 'Bovada', 'williamhill_us': 'Caesars', 'draftkings': 'DraftKings', 'fanatics': 'Fanatics',
            'fanduel': 'FanDuel', 'lowvig': 'LowVig', 'mybookie': 'MyBookie'}
ET = 'America/New_York'
# Readers choose their books on the page (Dylan, 2026-11-29: a reader in CT has different books than one in NY); the
# choice is saved in their browser. Default: the state-regulated books; the offshore ones can be switched on.
REGULATED = ('draftkings', 'fanduel', 'betmgm', 'williamhill_us', 'betrivers', 'fanatics')
# Exchanges and prediction markets (The Odds API's us_ex region), matched by key or title; listed in their own group,
# off until the reader picks them.
EXCHANGES = ('novig', 'prophetx', 'kalshi', 'polymarket', 'betopenly', 'limitless')


def _book(bk):
    """(our key, display name, group) for a US book or exchange, else None (EU books, Pinnacle)."""
    k, title = bk.get('key') or '', bk.get('title') or ''
    if k in US_BOOKS:
        return k, US_BOOKS[k], 'reg' if k in REGULATED else 'off'
    low = (k + ' ' + title).lower().replace(' ', '')
    if any(x in low for x in EXCHANGES):
        return k, title or k, 'ex'
    return None


BOOK_NAMES = dict(US_BOOKS)      # filled with exchange titles as they are seen
BOOK_GROUP = {}


def _key():
    k = os.environ.get('ODDS_API_KEY')
    if not k and os.name == 'nt':                 # local Windows runs: the key saved with setx
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as h:
                k = winreg.QueryValueEx(h, 'ODDS_API_KEY')[0]
        except OSError:
            k = None
    return k


def _slot(now, kicks):
    """The fetch window this build is in, or None. kicks: upcoming kickoffs (tz-aware)."""
    if SLOTS is None:
        return now.strftime('%Y-%m-%dT%H')
    day = now.strftime('%Y-%m-%d')
    first = min((k for k in kicks if k.tz_convert(ET).strftime('%Y-%m-%d') == day and k > now), default=None)
    if first is not None and first - now <= timedelta(minutes=90):
        return day + ' pre'
    if 10 <= now.hour < 12:
        return day + ' am'
    if 17 <= now.hour < 19:
        return day + ' pm'
    return None


def load(sport, kicks=()):
    """
    The latest saved lines for a sport, fetching new ones when this build is in a fresh fetch window.
    Returns {'fetched': iso time or None, 'remaining': credits left or None, 'events': [...raw events...]}.
    """
    path = f'odds_api_{sport}.json'
    try:
        saved = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        saved = {'fetched': None, 'slot': None, 'remaining': None, 'events': []}
    now = pd.Timestamp.now(tz=ET)
    slot = _slot(now, [pd.Timestamp(k).tz_convert(ET) if pd.Timestamp(k).tzinfo else
                       pd.Timestamp(k).tz_localize(ET) for k in kicks if k is not None and not pd.isna(k)])
    key = _key()
    if not key or slot is None or slot == saved.get('slot'):
        return saved
    if saved.get('remaining') is not None and saved['remaining'] < CREDIT_FLOOR:
        print(f'  ! Odds API: {saved["remaining"]} credits left, below {CREDIT_FLOOR}; showing the last fetch')
        return saved
    try:
        r = requests.get(f'{BASE}/{SPORT_KEYS[sport]}/odds', timeout=30, params={
            'apiKey': key, 'regions': 'us,us_ex,eu', 'markets': 'spreads,totals', 'oddsFormat': 'american'})
        r.raise_for_status()
        events = r.json()
    except Exception as e:
        print(f'  ! Odds API: {str(e).replace(key, "***")}')
        return saved
    out = {'fetched': now.isoformat(timespec='seconds'), 'slot': slot,
           'remaining': int(float(r.headers['x-requests-remaining'])) if r.headers.get('x-requests-remaining') else None,
           'used': r.headers.get('x-requests-used'), 'events': events}
    json.dump(out, open(path, 'w', encoding='utf-8'))
    print(f'  Odds API: {len(events)} {sport.upper()} games ({slot}), {out["remaining"]} credits left this month')
    return out


def _market(book, name):
    return next((m.get('outcomes') or [] for m in book.get('markets') or [] if m.get('key') == name), [])


def _payout(price):
    """Profit per 1 unit risked at American odds."""
    return price / 100 if price > 0 else 100 / -price


def _ev_spread(sport, mu, side_home, point, price):
    """Expected profit per unit on a spread bet when the fair home margin is mu (key numbers and pushes counted)."""
    import valuation as val
    line = -point if side_home else point              # home covers above `line`, away below it
    c = val.cover(sport, mu, line)
    if c is None:
        return None
    win, push, lose = (c[0], c[1], c[2]) if side_home else (c[2], c[1], c[0])
    return win * _payout(price) - lose


TOTAL_KEYS = 'total_keys.json'      # {sport: [weight per final total 0..119]}; build_total_keys() makes it


def build_total_keys(first=2010):
    """How often each final total happens vs a smooth curve (NFL key totals like 37, 41, 44, 47, 51), from
    nflverse results since `first`, lightly shrunk toward 1 for thin counts. Writes TOTAL_KEYS."""
    import numpy as np
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[(g.season >= first) & g.home_score.notna()]
    cnt = (g.home_score + g.away_score).astype(int).value_counts().reindex(range(120), fill_value=0).astype(float)
    smooth = cnt.rolling(7, center=True, min_periods=1).mean()
    w = (cnt / smooth.replace(0, np.nan)).fillna(1.0)
    w = 1 + (w - 1) * cnt / (cnt + 30)
    json.dump({'nfl': [round(float(x), 3) for x in w], 'games': int(len(g)), 'since': first},
              open(TOTAL_KEYS, 'w'), indent=0)


def _total_weights(sport):
    try:
        return json.load(open(TOTAL_KEYS)).get(sport)
    except (OSError, ValueError):
        return None


def _total_probs(sport, fair, point):
    """(P over, P push, P under) at `point` when the fair total is `fair`: a bell curve with the sport's spread of
    totals, reweighted by how often each final total actually happens (key totals), when that table exists."""
    import numpy as np
    import totals as tot
    from math import erf, sqrt
    sd = (tot.table(sport) or {}).get('sigma') or 13.0
    w = _total_weights(sport)
    cdf = np.vectorize(lambda x: 0.5 * (1 + erf(x / sqrt(2))))
    if not w:
        whole = abs(point - round(point)) < 1e-9
        po = float(1 - cdf((point + (0.5 if whole else 0) - fair) / sd))
        pu = float(cdf((point - (0.5 if whole else 0) - fair) / sd))
        return po, 1 - po - pu, pu
    ks = np.arange(len(w))
    p = (cdf((ks + 0.5 - fair) / sd) - cdf((ks - 0.5 - fair) / sd)) * np.array(w)
    p = p / p.sum()
    return float(p[ks > point].sum()), float(p[ks == point].sum()), float(p[ks < point].sum())


def _ev_total(sport, fair, over, point, price):
    po, _, pu = _total_probs(sport, fair, point)
    win, lose = (po, pu) if over else (pu, po)
    return win * _payout(price) - lose


def _novig(p1, p2):
    """No-vig chance of side 1 from two American prices."""
    i1, i2 = 1 / (1 + _payout(p1)), 1 / (1 + _payout(p2))
    return i1 / (i1 + i2)


def _fair_mu(sport, home_point, home_price, away_price):
    """Fair home margin implied by Pinnacle's spread and both prices (not just its number)."""
    import valuation as val
    target = _novig(home_price, away_price)            # P(home covers | no push)
    best, err = -home_point, 9.0
    for step in range(-60, 61):
        mu = -home_point + step * 0.05
        c = val.cover(sport, mu, -home_point)
        if c is None:
            return -home_point
        p = c[0] / max(1e-9, c[0] + c[2])
        if abs(p - target) < err:
            best, err = mu, abs(p - target)
    return best


def _fair_total(sport, point, over_price, under_price):
    """Fair total implied by Pinnacle's total and both prices."""
    target = _novig(over_price, under_price)            # P(over | no push)
    best, err = point, 9.0
    for step in range(-60, 61):
        f = point + step * 0.05
        po, _, pu = _total_probs(sport, f, point)
        if abs(po / max(1e-9, po + pu) - target) < err:
            best, err = f, abs(po / max(1e-9, po + pu) - target)
    return best


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def game_lines(data, team_name, sport='nfl'):
    """
    {frozenset(team keys): {'sharp': {team: (point, price)}, 'sharp_total': (point, over price, under price),
     'best': {team: (point, price, book)}, 'best_over': (...), 'best_under': (...)}} from load()'s events.
    'Best' = the US-book offer with the highest expected value at the fair number (Pinnacle's line, else the US
    books' median), counting how often games land on each number and pushes: half a point is worth more at a key
    number (NFL 3, 7) than elsewhere, so -3 -120 can beat -3.5 -105 and vice versa (Dylan, 2026-11-29).
    team_name: the Odds API's full team name -> our key (None if unknown).
    """
    out = {}
    fetched = pd.Timestamp(data['fetched']) if data.get('fetched') else None
    for ev in data.get('events') or []:
        # games already under way when fetched carry live in-game lines: skip them
        if fetched is not None and pd.Timestamp(ev.get('commence_time')) <= fetched:
            continue
        h, a = team_name(ev.get('home_team')), team_name(ev.get('away_team'))
        if not h or not a:
            continue
        names = {ev['home_team']: h, ev['away_team']: a}
        g = {'sharp': {}, 'sharp_total': None, 'best': {}, 'best_over': None, 'best_under': None, 'offers': {}}
        offers = {h: [], a: [], 'Over': [], 'Under': []}
        for bk in ev.get('bookmakers') or []:
            sp, tt = _market(bk, 'spreads'), _market(bk, 'totals')
            if bk.get('key') == SHARP:
                g['sharp'] = {names[o['name']]: (o['point'], o['price']) for o in sp if o.get('name') in names}
                ov = next((o for o in tt if o.get('name') == 'Over'), None)
                un = next((o for o in tt if o.get('name') == 'Under'), None)
                if ov and un:
                    g['sharp_total'] = (ov['point'], ov['price'], un['price'])
            info = _book(bk)
            if not info:
                continue
            title = info[0]
            BOOK_NAMES[info[0]], BOOK_GROUP[info[0]] = info[1], info[2]
            ok = lambda o: o.get('point') is not None and PRICE_RANGE[0] <= o.get('price', 0) <= PRICE_RANGE[1]
            for o in sp:
                t = names.get(o.get('name'))
                if t and ok(o):
                    offers[t].append((o['point'], o['price'], title))
            for o in tt:
                if o.get('name') in ('Over', 'Under') and ok(o):
                    offers[o['name']].append((o['point'], o['price'], title))
        # the fair numbers: Pinnacle's, else the US books' median
        if h in g['sharp'] and a in g['sharp']:
            mu = _fair_mu(sport, g['sharp'][h][0], g['sharp'][h][1], g['sharp'][a][1])
        else:
            mu = -_median([x[0] for x in offers[h]]) if offers[h] else None
        st = g['sharp_total']
        fair_t = (_fair_total(sport, st[0], st[1], st[2]) if st
                  else _median([x[0] for x in offers['Over'] + offers['Under']]))
        # every offer with its expected value; the page picks the best among the reader's books
        scored = {}
        for role, t, home_side in (('h', h, True), ('a', a, False)):
            if offers[t] and mu is not None:
                scored[role] = [(p, pr, bk, _ev_spread(sport, mu, home_side, p, pr)) for p, pr, bk in offers[t]]
        for role, side, over in (('o', 'Over', True), ('u', 'Under', False)):
            if offers[side] and fair_t is not None:
                scored[role] = [(p, pr, bk, _ev_total(sport, fair_t, over, p, pr)) for p, pr, bk in offers[side]]
        g['offers'] = {r: [[x[0], x[1], x[2], round(x[3], 4)] for x in v if x[3] is not None] for r, v in scored.items()}

        def pick(role):
            xs = [x for x in g['offers'].get(role, []) if x[2] in REGULATED]
            x = max(xs, key=lambda x: x[3]) if xs else None
            return (x[0], x[1], BOOK_NAMES.get(x[2], x[2])) if x else None
        for role, t in (('h', h), ('a', a)):
            if (v := pick(role)):
                g['best'][t] = v
        g['best_over'], g['best_under'] = pick('o'), pick('u')
        out[frozenset((h, a))] = g
    return out


def _pt(p):
    return 'PK' if p == 0 else f'{p:+g}'.replace('-', '−')


def _pr(p):
    return f'{p:+d}'.replace('-', '−')


def card_row(g, home, away, label, fetched, k, esc):
    """
    Game-card block: a small grid, one row for the sharp line (Pinnacle) and one for the best US-book price, with
    columns for each team's spread and the over / under; the book sits under each best price. '' when empty.
    """
    if not g or not (g['sharp'] or g['best'] or g['best_over'] or g['best_under']):
        return ''
    st = g['sharp_total']

    def cell(point, price, book=None, prefix=''):
        if point is None:
            return '<td class="na">—</td>'
        num = f'{prefix}{point:g}' if prefix else _pt(point)
        return (f'<td><b>{num}</b> <span class="pr">{_pr(price)}</span>'
                + (f'<span class="bk">{esc(book)}</span>' if book else '') + '</td>')

    def sharp(t):
        v = g['sharp'].get(t)
        return cell(*v) if v else cell(None, None)

    def best(t, role):
        v = g['best'].get(t)
        return (cell(*v) if v else cell(None, None)).replace('<td', f'<td data-r="{role}"', 1)

    rows = ''
    if g['sharp'] or st:
        rows += ('<tr><th>Pinnacle</th>' + sharp(away) + sharp(home)
                 + (cell(st[0], st[1], prefix='o') + cell(st[0], st[2], prefix='u') if st else cell(None, None) * 2)
                 + '</tr>')
    bo, bu = g['best_over'], g['best_under']
    rows += ('<tr><th>Best</th>' + best(away, 'a') + best(home, 'h')
             + (cell(bo[0], bo[1], bo[2], 'o') if bo else cell(None, None)).replace('<td', '<td data-r="o"', 1)
             + (cell(bu[0], bu[1], bu[2], 'u') if bu else cell(None, None)).replace('<td', '<td data-r="u"', 1) + '</tr>')
    when = ''
    if fetched:
        t = pd.Timestamp(fetched).tz_convert(ET)
        when = f'<span class="asof">as of {t.strftime("%a %#I:%M %p" if os.name == "nt" else "%a %-I:%M %p")} ET</span>'
    head = (f'<tr><th></th><th>{esc(label(away))}</th><th>{esc(label(home))}</th><th>Over</th><th>Under</th></tr>')
    data = esc(json.dumps(g.get('offers') or {}, separators=(',', ':')))
    books = {x[2] for v in (g.get('offers') or {}).values() for x in v}
    names = esc(json.dumps({b: [BOOK_NAMES.get(b, b), BOOK_GROUP.get(b, 'reg' if b in REGULATED else 'off')]
                            for b in sorted(books)}, separators=(',', ':')))
    reg = esc(json.dumps(list(REGULATED), separators=(',', ':')))
    return (f'<div class="lmove oddsb" data-offers="{data}" data-books="{names}" data-reg="{reg}"><div class="oddsh">{k("Sharp & best lines")}'
            f'<span>{when} <button type="button" class="bookbtn">Books</button></span></div>'
            f'<table class="oddst">{head}{rows}</table></div>')
