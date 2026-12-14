"""
odds_api.py
AlphaPoint Sports: sportsbook lines from The Odds API (the-odds-api.com), licensed for display on a website.
Dylan Kelly

Since 2026-11-30 (Dylan: "the idea of this site isn't to be an oddsboard"; this replaces the Kalshi row as a quick
view of what the sharp market is doing, at low or no cost): each card shows Pinnacle's line when we first saw it and
now, spread and total. Only Pinnacle is requested (college: plus BACKUP books at no extra cost): spreads + totals = 2 credits a fetch.
Fetches (free plan, 500 credits a month):
  am    10:00-11:59 ET, once a day
  pre   within 90 minutes before a day's first kickoff (the nearest thing to a closing line)
About 90 credits a month for NFL. A budget guard keeps enough credits for every remaining day's pre-kickoff fetch
(the am fetch is skipped first), and below CREDIT_FLOOR nothing is called; the last fetch keeps showing.
The best-available-line grid and the reader's book picker (2026-11-29) are kept but off: SHOW_BEST = True brings
them back (US books + exchanges, 6 credits a fetch) once there is a user base to justify it.

Key: the ODDS_API_KEY environment variable (a GitHub Actions secret; never commit it).
"""

import json
import os
from datetime import datetime, timedelta

import pandas as pd
import requests

BASE = 'https://api.the-odds-api.com/v4/sports'
SPORT_KEYS = {'nfl': 'americanfootball_nfl', 'cbb': 'basketball_ncaab', 'cfb': 'americanfootball_ncaaf',
              'nba': 'basketball_nba', 'nhl': 'icehockey_nhl'}
# NBA / NHL (2026-12-06, market_rating.py): Pinnacle is the market line on their cards. One market each (1 credit), a
# morning fetch (10:00-11:59 AM ET, the 10:17 build; Dylan, 2026-12-07: was midday, lines showed up too late) and a pre-game one ('early pre' = before a matinee), only
# from credits the football and college pre-game fetches don't need. About 130 credits a month for both.
PRE_ONLY = ('nba', 'nhl')
PRO_AM_HOUR = 10
MARKETS = {'nba': 'spreads', 'nhl': 'h2h'}       # everything else: spreads,totals
# Sports whose fetch also asks for totals today (+1 credit): nba_dashboard adds 'nba' on days with a Cold Snap Over game
# (Dylan, 2026-12-06), about 15 credits a month.
ADD_TOTALS = set()
# Sport calendar (Dylan, 2026-11-30: keep calls low): months each sport is fetched in, how far ahead its lines matter,
# and the hour (ET) the 'pre' fetch aims at: NFL the day's first kickoff; CBB the evening slate (first tip 6 PM+).
SEASON_MONTHS = {'nfl': (9, 10, 11, 12, 1, 2), 'cbb': (11, 12, 1, 2, 3, 4), 'cfb': (8, 9, 10, 11, 12, 1),
                 'nba': (10, 11, 12, 1, 2, 3, 4, 5, 6), 'nhl': (10, 11, 12, 1, 2, 3, 4, 5, 6)}
AHEAD_H = {'nfl': 24 * 7, 'cbb': 36, 'cfb': 24 * 7, 'nba': 36, 'nhl': 36}
PRE_FROM_HOUR = {'nfl': 0, 'cbb': 18, 'cfb': 0, 'nba': 18, 'nhl': 18}
CREDIT_FLOOR = 40
SLOTS = True              # the am + pre windows (see above); None = every build (paid plan)
SHOW_BEST = False         # best available line + book picker: off since 2026-11-30 (see above)
FETCH_COST = 2            # credits per fetch: Pinnacle only, spreads + totals
SHARP = 'pinnacle'
# College fetches also ask for these (Dylan, 2026-12-07): the card's market when neither our usual source nor Pinnacle
# has the game (36 bowls). Up to 10 named books cost the same as one, so no extra credits.
BACKUP = {'cfb': ('draftkings', 'fanduel'), 'cbb': ('draftkings', 'fanduel'),
          # NBA / NHL too (Dylan, 2026-12-14, after Pinnacle vanished from the feed): card market only, labeled; ratings stay Pinnacle
          'nba': ('draftkings', 'fanduel'), 'nhl': ('draftkings', 'fanduel')}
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


def _slot(now, kicks, sport='nfl'):
    """The fetch window this build is in, or None. kicks: upcoming kickoffs (tz-aware). No fetch out of season or
    when no game starts within the sport's look-ahead."""
    if now.month not in SEASON_MONTHS.get(sport, range(1, 13)):
        return None
    if not any(now < k <= now + timedelta(hours=AHEAD_H.get(sport, 168)) for k in kicks):
        return None
    if SLOTS is None:
        return now.strftime('%Y-%m-%dT%H')
    day = now.strftime('%Y-%m-%d')
    first = min((k for k in kicks if k.tz_convert(ET).strftime('%Y-%m-%d') == day and k > now
                 and k.tz_convert(ET).hour >= PRE_FROM_HOUR.get(sport, 0)), default=None)
    if first is not None and first - now <= timedelta(minutes=90):
        return day + ' pre'
    if sport in PRE_ONLY:
        early = [k for k in kicks if now < k <= now + timedelta(minutes=90) and k.tz_convert(ET).hour < PRE_FROM_HOUR[sport]]
        started = any(k <= now and k.tz_convert(ET).strftime('%Y-%m-%d') == day for k in kicks)
        if early and not started:
            return day + ' early pre'
        return day + ' am' if PRO_AM_HOUR <= now.hour < 12 else None
    if 10 <= now.hour < 12:
        return day + ' am'
    if SHOW_BEST and 17 <= now.hour < 19:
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
                       pd.Timestamp(k).tz_localize(ET) for k in kicks if k is not None and not pd.isna(k)], sport)
    key = _key()
    if not key or slot is None or slot == saved.get('slot'):
        return saved
    left = _credits_left(now)                         # account-wide: the newest count across every sport's file
    if left is not None and left < CREDIT_FLOOR:
        print(f'  ! Odds API: {left} credits left, below {CREDIT_FLOOR}; showing the last fetch')
        return saved
    if left is not None and (sport in PRE_ONLY or not slot.endswith('pre')):
        days_left = (now + pd.offsets.MonthEnd(0)).day - now.day + 1
        in_season = sum(1 for s in SPORT_KEYS if s not in PRE_ONLY and now.month in SEASON_MONTHS.get(s, ()))
        if left - (1 + (sport in ADD_TOTALS) if sport in PRE_ONLY else FETCH_COST) < CREDIT_FLOOR + days_left * FETCH_COST * in_season:   # keep every pre-game fetch
            print(f'  Odds API: skipping the {sport.upper()} {slot} fetch to save credits for pre-kickoff ({left} left)')
            return saved
    try:
        where = {'regions': 'us,us_ex,eu'} if SHOW_BEST else {'bookmakers': ','.join((SHARP, *BACKUP.get(sport, ())))}
        r = requests.get(f'{BASE}/{SPORT_KEYS[sport]}/odds', timeout=30, params={
            'apiKey': key, **where, 'markets': MARKETS.get(sport, 'spreads,totals') + (',totals' if sport in ADD_TOTALS else ''), 'oddsFormat': 'american'})
        r.raise_for_status()
        events = r.json()
    except Exception as e:
        print(f'  ! Odds API: {str(e).replace(key, "***")}')
        return saved
    out = {'fetched': now.isoformat(timespec='seconds'), 'slot': slot,
           'remaining': int(float(r.headers['x-requests-remaining'])) if r.headers.get('x-requests-remaining') else None,
           'used': r.headers.get('x-requests-used'), 'events': events,
           'first': _first_seen(saved, events, now), 'moves': _moves(saved, events, now)}
    json.dump(out, open(path, 'w', encoding='utf-8'))
    print(f'  Odds API: {len(events)} {sport.upper()} games ({slot}), {out["remaining"]} credits left this month')
    books = book_counts(events)
    print(f'  Odds API books: ' + (', '.join(f'{b} {n}/{len(events)}' for b, n in books.most_common()) or 'none'))
    if len(events) >= 5 and not books.get(SHARP):          # 2026-12-14: Pinnacle vanished from a whole fetch unnoticed
        print(f'  ! Odds API: Pinnacle missing from all {len(events)} {sport.upper()} games in this fetch')
    return out


def book_counts(events):
    """Counter {bookmaker key: games it has any line for} in one fetch's events."""
    from collections import Counter
    return Counter(b.get('key') for ev in events for b in ev.get('bookmakers') or [] if b.get('markets'))


def slate(sport):
    """
    Games The Odds API lists, kept until a day after they start: {event id: {'kick', 'home', 'away'}} (its team names).
    The events list costs no credits, so it is read every build.
    """
    path = f'odds_api_slate_{sport}.json'
    try:
        saved = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        saved = {}
    now, key = pd.Timestamp.now(tz='UTC'), _key()
    if key:
        try:
            r = requests.get(f'{BASE}/{SPORT_KEYS[sport]}/events', timeout=30, params={'apiKey': key})
            r.raise_for_status()
            saved = {k: v for k, v in saved.items() if pd.Timestamp(v['kick']) <= now}      # postponed games drop out
            saved.update({e['id']: {'kick': e['commence_time'], 'home': e['home_team'], 'away': e['away_team']} for e in r.json()})
        except Exception as e:
            print(f'  ! Odds API events: {str(e).replace(key, "***")}')
    saved = {k: v for k, v in saved.items() if pd.Timestamp(v['kick']) > now - pd.Timedelta(days=2)}
    json.dump(saved, open(path, 'w', encoding='utf-8'))
    return saved


def _credits_left(now):
    """Credits left this month from the newest saved fetch of any sport (None if unknown or from a past month)."""
    best = None
    for s in SPORT_KEYS:
        try:
            d = json.load(open(f'odds_api_{s}.json', encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if d.get('fetched') and d.get('remaining') is not None and (best is None or d['fetched'] > best[0]):
            best = (d['fetched'], d['remaining'])
    if best is None or pd.Timestamp(best[0]).month != now.month:
        return None
    return best[1]


def name_matcher(variants, mascots=None):
    """variants: {our key: [names it may go by]}; mascots: {our key: mascot}. Returns a function: Odds API team name
    -> our key or None. College names come as 'Duke Blue Devils': matched whole first; otherwise the trailing words
    are dropped only when they are that school's own mascot (so 'Miami (OH) RedHawks' never becomes Miami)."""
    import re
    norm = lambda t: re.sub(r'[^a-z0-9]', '', str(t).lower().replace('&', 'and').replace('state', 'st')
                            .replace('saint', 'st'))
    idx = {}
    for key, names in variants.items():
        for n in names:
            if n:
                idx.setdefault(norm(n), key)
    masc = {k: norm(m) for k, m in (mascots or {}).items() if m}

    def match(name):
        if not name:
            return None
        k = idx.get(norm(name))
        if k:
            return k
        words = str(name).split()
        for cut in range(len(words) - 1, 0, -1):
            k = idx.get(norm(' '.join(words[:cut])))
            if k and masc.get(k) == norm(' '.join(words[cut:])):
                return k
        return _fuzzy(name, variants, masc, idx)
    return match


_ABBR = [(r"\bint'?l\b", 'international'), (r'\bmt\b\.?', 'mount'), (r'\bcsu\b', 'cal state'), (r'\bsaint\b', 'st'),
         (r'\bstate\b', 'st'), (r'\buniv(ersity)?\b', ''), (r'\bst\.', 'st'), (r'&', ' and '), (r'[-/]', ' ')]
_QUAL = {'st', 'north', 'south', 'east', 'west', 'northern', 'southern', 'eastern', 'western', 'central', 'international',
         'tech', 'am', 'oh', 'ohio', 'fl', 'fla', 'ny', 'pa', 'md', 'mo', 'la', 'ca', 'cal', 'mount', 'new', 'old'}


def _words(t):
    import re
    t = str(t).lower()
    for a, b in _ABBR:
        t = re.sub(a, b, t)
    return re.sub(r"[^a-z0-9 ]", '', t).split()


def _fuzzy(name, variants, masc, idx):
    """
    Last resort for names the exact and mascot steps miss ('Grambling St Tigers', 'Tenn-Martin Skyhawks'). Only accepts a
    match that is unambiguous: (1) the trailing words are exactly one school's mascot and, among schools with that mascot,
    one is clearly the closest name (so 'Grambling St' -> Grambling); or (2) a near-identical name whose State / North /
    (OH)-style qualifiers agree, with a clear lead over the runner-up (so 'Miami (OH)' never becomes Miami). Else None.
    """
    from difflib import SequenceMatcher
    import re
    words = str(name).split()
    sq = lambda ws: ''.join(ws)
    best = {}                                              # key -> best score
    for cut in range(len(words), 0, -1):                    # the school part; the rest is a possible mascot
        school, tail = _words(' '.join(words[:cut])), re.sub(r'[^a-z0-9]', '', ' '.join(words[cut:]).lower())
        if not school:
            continue
        for key, names in variants.items():
            m = masc.get(key)
            mascot_ok = bool(m and tail and (tail == m or tail.endswith(m) or m.endswith(tail)))   # 'Golden Panthers'
            for n in names:
                cw = _words(n)
                if not cw:
                    continue
                r = SequenceMatcher(None, sq(school), sq(cw)).ratio()
                if mascot_ok:                                        # (1) mascot confirmed
                    need = 0.7
                elif cut == len(words) and set(school) & _QUAL == set(cw) & _QUAL:      # (2) the whole name, qualifiers agree
                    need = 0.93
                else:
                    continue
                if r >= need and r > best.get(key, 0):
                    best[key] = r
    if not best:
        return None
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    top = ranked[0]
    if len(ranked) > 1 and top[1] - ranked[1][1] < 0.1:
        return None                                         # not clearly the best
    return top[0]


def report_unmatched(odds, match, sport):
    """Print Odds API team names we could not settle ('  ! ' lines reach the build log's warnings and the daily digest)."""
    miss = sorted({n for ev in odds.get('events') or [] for n in (ev.get('home_team'), ev.get('away_team')) if n and not match(n)})
    if miss:
        print(f"  ! Sharp market ({sport}): {len(miss)} Odds API names not matched: {'; '.join(miss[:40])}")
    return miss


def _pinnacle(ev, book=SHARP):
    """(home point, total) from Pinnacle (or another book) in one event, either may be None."""
    bk = next((b for b in ev.get('bookmakers') or [] if b.get('key') == book), None)
    if not bk:
        return None, None
    hp = next((o.get('point') for o in _market(bk, 'spreads') if o.get('name') == ev.get('home_team')), None)
    tp = next((o.get('point') for o in _market(bk, 'totals') if o.get('name') == 'Over'), None)
    return hp, tp


def _first_seen(saved, events, now):
    """{event id: {'t': time, 'spread': home point, 'total': points}}: Pinnacle's line the first time we saw each
    game (kept across fetches; spread and total each filled the first time Pinnacle posts it). Past games dropped."""
    first = dict(saved.get('first') or {})
    for ev in saved.get('events') or []:              # games seen before first-seen tracking began
        hp, tp = _pinnacle(ev)
        if ev.get('id') and ev['id'] not in first and (hp is not None or tp is not None):
            first[ev['id']] = {'t': saved.get('fetched'), 'spread': hp, 'total': tp}
    live = set()
    for ev in events:
        live.add(ev.get('id'))
        hp, tp = _pinnacle(ev)
        f = first.setdefault(ev['id'], {'t': now.isoformat(timespec='seconds'), 'spread': None, 'total': None})
        if f.get('spread') is None and hp is not None:
            f['spread'] = hp
        if f.get('total') is None and tp is not None:
            f['total'] = tp
    return {k: v for k, v in first.items() if k in live}


def _moves(saved, events, now):
    """{event id: [{'after': previous fetch, 't': this fetch, 'spread': home point, 'total': points}, ...]}: each time
    Pinnacle's spread or total differs from the last one we saw, so a move can be placed between two fetch times
    (Research Assistant, 2026-11-30). The first entry is the first sighting ('after' None). Past games dropped."""
    hist = {k: list(v) for k, v in (saved.get('moves') or {}).items()}
    for ev in saved.get('events') or []:              # games seen before move tracking began: seed from the last fetch
        hp, tp = _pinnacle(ev)
        if ev.get('id') and ev['id'] not in hist and (hp is not None or tp is not None):
            f = (saved.get('first') or {}).get(ev['id']) or {}
            hist[ev['id']] = ([{'after': None, 't': f.get('t'), 'spread': f.get('spread'), 'total': f.get('total')}]
                              if f and (f.get('spread'), f.get('total')) != (hp, tp) else [])
            hist[ev['id']].append({'after': None if not hist[ev['id']] else f.get('t'), 't': saved.get('fetched'),
                                   'spread': hp, 'total': tp})
    live = set()
    for ev in events:
        live.add(ev.get('id'))
        hp, tp = _pinnacle(ev)
        if hp is None and tp is None:
            continue
        h = hist.setdefault(ev['id'], [])
        last = h[-1] if h else None
        if last is None or (hp, tp) != (last.get('spread'), last.get('total')):
            h.append({'after': saved.get('fetched') if last else None, 't': now.isoformat(timespec='seconds'),
                      'spread': hp, 'total': tp})
    return {k: v for k, v in hist.items() if k in live}


def fallback_lines(data, team_name, sport):
    """{frozenset(team keys): {'home': key, 'now': (home spread, total), 'book': name}} for games not yet started:
    Pinnacle's spread, else the first BACKUP book's. Only for cards whose usual source has no line."""
    out = {}
    fetched = pd.Timestamp(data['fetched']) if data.get('fetched') else None
    for ev in data.get('events') or []:
        h, a = team_name(ev.get('home_team')), team_name(ev.get('away_team'))
        if not h or not a or fetched is not None and pd.Timestamp(ev.get('commence_time')) <= fetched:
            continue
        for book in (SHARP, *BACKUP.get(sport, ())):
            now = _pinnacle(ev, book)
            if now[0] is not None:
                out[frozenset((h, a))] = {'home': h, 'now': now, 'book': US_BOOKS.get(book, 'Pinnacle')}
                break
    return out


def sharp_lines(data, team_name):
    """{frozenset(team keys): {'home': key, 'first': (spread, total, time), 'now': (spread, total)}} for games not
    yet started, spreads as the home team's number."""
    out = {}
    fetched = pd.Timestamp(data['fetched']) if data.get('fetched') else None
    first = data.get('first') or {}
    for ev in data.get('events') or []:
        if fetched is not None and pd.Timestamp(ev.get('commence_time')) <= fetched:
            continue
        h, a = team_name(ev.get('home_team')), team_name(ev.get('away_team'))
        hp, tp = _pinnacle(ev)
        if not h or not a or (hp is None and tp is None):
            continue
        f = first.get(ev.get('id')) or {'spread': hp, 'total': tp, 't': data.get('fetched')}   # first sight is now
        out[frozenset((h, a))] = {'home': h, 'away': a, 'now': (hp, tp), 'fetched': data.get('fetched'),
                                  'first': (f.get('spread'), f.get('total'), f.get('t')),
                                  'moves': (data.get('moves') or {}).get(ev.get('id')) or []}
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


def _when(t):
    t = pd.Timestamp(t).tz_convert(ET)
    return t.strftime('%a %#I:%M %p' if os.name == 'nt' else '%a %-I:%M %p')


def sharp_row(g, label, fetched, k, esc):
    """Game-card row: Pinnacle's spread and total, first seen -> now. '' when there's nothing."""
    if not g:
        return ''
    home, (s0, t0, ft), (s1, t1) = g['home'], g['first'], g['now']
    fav = lambda pt: (g['home'], pt) if pt <= 0 else (g['away'], -pt)      # name the favorite
    bits = []
    compared = bool(ft and fetched and _when(ft) != _when(fetched))      # two different fetches to compare
    if s1 is not None:
        team, now = fav(s1)
        if s0 is not None and s0 != s1:
            t_first, was = fav(s0)
            start = f'{esc(label(t_first))} {_pt(was)}' if t_first != team else _pt(was)
            bits.append(f'{start} → <b>{esc(label(team))} {_pt(now)}</b>')
        else:
            bits.append(f'<b>{esc(label(team))} {_pt(now)}</b>' + (' <span class="muted">no move</span>' if s0 is not None and compared else ''))
    if t1 is not None:
        bits.append(f'total {t0:g} → <b>{t1:g}</b>' if t0 is not None and t0 != t1 else f'total <b>{t1:g}</b>')
    if not bits:
        return ''
    if ft and fetched and _when(ft) != _when(fetched):
        when = f' <span class="muted">· first seen {_when(ft)}, now {_when(fetched)}</span>'
    elif fetched or ft:
        when = f' <span class="muted">· as of {_when(fetched or ft)}</span>'
    else:
        when = ''
    return f'<div class="lmove">{k("Sharp market")}Pinnacle {" · ".join(bits)}{when}</div>'
