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
That is about 300 credits a month. Each response reports the credits left; below CREDIT_FLOOR the build stops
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
PRICE_RANGE = (-140, 120)   # 'best' ignores prices outside this: odd or alternate numbers, not the book's main line
US_BOOKS = {'betonlineag': 'BetOnline', 'betmgm': 'BetMGM', 'betrivers': 'BetRivers', 'betus': 'BetUS',
            'bovada': 'Bovada', 'williamhill_us': 'Caesars', 'draftkings': 'DraftKings', 'fanatics': 'Fanatics',
            'fanduel': 'FanDuel', 'lowvig': 'LowVig', 'mybookie': 'MyBookie'}
ET = 'America/New_York'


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
            'apiKey': key, 'regions': 'us,eu', 'markets': 'spreads,totals', 'oddsFormat': 'american'})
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


def _better(a, b, more_points=True):
    """Is outcome a a better bet than b? More points for spreads / unders, fewer for overs; then the better price."""
    if b is None:
        return True
    if a['point'] != b['point']:
        return (a['point'] > b['point']) if more_points else (a['point'] < b['point'])
    return a['price'] > b['price']


def game_lines(data, team_name):
    """
    {frozenset(team keys): {'sharp': {team: (point, price)}, 'sharp_total': (point, over price, under price),
     'best': {team: (point, price, book)}, 'best_over': (...), 'best_under': (...)}} from load()'s events.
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
        g = {'sharp': {}, 'sharp_total': None, 'best': {}, 'best_over': None, 'best_under': None}
        for bk in ev.get('bookmakers') or []:
            sp, tot = _market(bk, 'spreads'), _market(bk, 'totals')
            if bk.get('key') == SHARP:
                g['sharp'] = {names[o['name']]: (o['point'], o['price']) for o in sp if o.get('name') in names}
                ov = next((o for o in tot if o.get('name') == 'Over'), None)
                un = next((o for o in tot if o.get('name') == 'Under'), None)
                if ov and un:
                    g['sharp_total'] = (ov['point'], ov['price'], un['price'])
            title = US_BOOKS.get(bk.get('key'))
            if not title:
                continue
            ok = lambda o: o.get('point') is not None and PRICE_RANGE[0] <= o.get('price', 0) <= PRICE_RANGE[1]
            for o in sp:
                t = names.get(o.get('name'))
                if t and ok(o):
                    cur = g['best'].get(t)
                    if _better(o, cur and {'point': cur[0], 'price': cur[1]}):
                        g['best'][t] = (o['point'], o['price'], title)
            for o in tot:
                if not ok(o):
                    continue
                side = 'best_over' if o.get('name') == 'Over' else 'best_under' if o.get('name') == 'Under' else None
                if side:
                    cur = g[side]
                    if _better(o, cur and {'point': cur[0], 'price': cur[1]}, more_points=(side == 'best_under')):
                        g[side] = (o['point'], o['price'], title)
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

    def best(t):
        v = g['best'].get(t)
        return cell(*v) if v else cell(None, None)

    rows = ''
    if g['sharp'] or st:
        rows += ('<tr><th>Pinnacle</th>' + sharp(away) + sharp(home)
                 + (cell(st[0], st[1], prefix='o') + cell(st[0], st[2], prefix='u') if st else cell(None, None) * 2)
                 + '</tr>')
    bo, bu = g['best_over'], g['best_under']
    rows += ('<tr><th>Best</th>' + best(away) + best(home)
             + (cell(bo[0], bo[1], bo[2], 'o') if bo else cell(None, None))
             + (cell(bu[0], bu[1], bu[2], 'u') if bu else cell(None, None)) + '</tr>')
    when = ''
    if fetched:
        t = pd.Timestamp(fetched).tz_convert(ET)
        when = f'<span class="asof">as of {t.strftime("%a %#I:%M %p" if os.name == "nt" else "%a %-I:%M %p")} ET</span>'
    head = (f'<tr><th></th><th>{esc(label(away))}</th><th>{esc(label(home))}</th><th>Over</th><th>Under</th></tr>')
    return (f'<div class="lmove oddsb"><div class="oddsh">{k("Sharp & best lines")}{when}</div>'
            f'<table class="oddst">{head}{rows}</table></div>')
