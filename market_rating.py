"""
market_rating.py
AlphaPoint Sports: NBA and NHL power ratings from past market lines + final scores (Dylan, 2026-12-06: a full NHL data
feed is $40 a month; "if that can get close anyways, maybe we can explain gaps and that can be enough").

Each team's rating is fitted to the closing lines of its earlier games, nudged SCORE_W of the way toward the final
score, newer games counting more (half-life HALF_LIFE days). Home edge is fitted too. Settings were chosen on 2019-20
to 2022-23 and then scored once on 2025-26 and 2026-27. RMSE vs the close on the same 104 live games:
  NHL 0.23 goals (Sagarin 0.31, our xG model 0.30)   NBA 2.84 points (Sagarin 2.83, TeamRankings 2.91)
Its gaps with the market did NOT predict results (about 1,000 games per league), so a gap is something to explain
(injury, goalie, rest, a changed opinion), never an edge.

NBA lines have back-to-backs taken out before the fit and added back for the game (holdout RMSE 3.28 -> 3.07).

The NBA and NHL cards use this line since 2026-12-06 (pages still private). It is also logged as 'Market rating (shadow)'
next to Sagarin, TeamRankings and our old models, which are logged only, so the Sunday review can compare them.
Final scores: pro_feeds.py (free plans).
Lines: our own Pinnacle fetches (odds_api.py), kept in odds_api_lines_{sport}.json (Actions cache + data branch).
Until SEED_UNTIL the lines already logged in projections_{sport}.csv fill in, so it works from day one.
"""
import json

import numpy as np
import pandas as pd

import odds_api as oa

LABEL = 'Market rating (shadow)'
HALF_LIFE = 10.0
RIDGE = 0.1
SCORE_W = {'nba': 0.2, 'nhl': 0.1}
MIN_GAMES = 60
SEASON_DAYS = 200                # lines older than this belong to last season
SEED_UNTIL = '2027-01-15'        # by then our own lines carry ~90% of the weight
ET = 'America/New_York'
GAP_STRONG = {'nba': 3.0, 'nhl': 5.0}    # highlighted from here: points / win-probability points
NICK = {
    'nba': {'Hawks': 'ATL', 'Celtics': 'BOS', 'Nets': 'BKN', 'Hornets': 'CHA', 'Bulls': 'CHI', 'Cavaliers': 'CLE',
            'Mavericks': 'DAL', 'Nuggets': 'DEN', 'Pistons': 'DET', 'Warriors': 'GS', 'Rockets': 'HOU', 'Pacers': 'IND',
            'Clippers': 'LAC', 'Lakers': 'LAL', 'Grizzlies': 'MEM', 'Heat': 'MIA', 'Bucks': 'MIL', 'Timberwolves': 'MIN',
            'Pelicans': 'NO', 'Knicks': 'NY', 'Thunder': 'OKC', 'Magic': 'ORL', '76ers': 'PHI', 'Suns': 'PHX',
            'Trail Blazers': 'POR', 'Kings': 'SAC', 'Spurs': 'SA', 'Raptors': 'TOR', 'Jazz': 'UTAH', 'Wizards': 'WSH'},
    'nhl': {'Ducks': 'ANA', 'Bruins': 'BOS', 'Sabres': 'BUF', 'Flames': 'CGY', 'Hurricanes': 'CAR', 'Blackhawks': 'CHI',
            'Avalanche': 'COL', 'Blue Jackets': 'CBJ', 'Stars': 'DAL', 'Red Wings': 'DET', 'Oilers': 'EDM',
            'Panthers': 'FLA', 'Kings': 'LA', 'Wild': 'MIN', 'Canadiens': 'MTL', 'Predators': 'NSH', 'Devils': 'NJ',
            'Islanders': 'NYI', 'Rangers': 'NYR', 'Senators': 'OTT', 'Flyers': 'PHI', 'Penguins': 'PIT', 'Sharks': 'SJ',
            'Kraken': 'SEA', 'Blues': 'STL', 'Lightning': 'TB', 'Maple Leafs': 'TOR', 'Mammoth': 'UTAH',
            'Hockey Club': 'UTAH', 'Canucks': 'VAN', 'Golden Knights': 'VGK', 'Capitals': 'WSH', 'Jets': 'WPG'},
}


def _abbr(sport, name):
    return next((a for n, a in NICK[sport].items() if str(name).endswith(n)), None)


def _store(sport):
    return f'odds_api_lines_{sport}.json'


def _read(sport):
    try:
        return json.load(open(_store(sport), encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def event_line(sport, ev):
    """Pinnacle's line for one Odds API game as a home margin (points; NHL: goals from the no-vig moneyline), or None."""
    mk = {m['key']: {o['name']: o for o in m.get('outcomes') or []}
          for b in ev.get('bookmakers') or [] if b.get('key') == oa.SHARP for m in b.get('markets') or []}
    home, away = ev.get('home_team'), ev.get('away_team')
    if sport == 'nba':
        pt = (mk.get('spreads') or {}).get(home, {}).get('point')
        return None if pt is None else -float(pt)
    import nhl_model as m
    h2h = mk.get('h2h') or {}
    if home not in h2h or away not in h2h:
        return None
    total = next((o.get('point') for o in (mk.get('totals') or {}).values() if o.get('point')), None) or 6.2
    p = m.no_vig(h2h[home]['price'], h2h[away]['price'])
    return round(float(m.margin_from_prob(p, total)), 3) if p else None


def collect(sport, kicks):
    """Fetch Pinnacle when due (odds_api's schedule) and keep the last line seen before each game starts."""
    data, saved = oa.load(sport, kicks=kicks), _read(sport)
    fetched = pd.Timestamp(data['fetched']) if data.get('fetched') else None
    unknown = set()
    for ev in (data.get('events') or []) if fetched is not None else []:
        kick = pd.Timestamp(ev['commence_time'])
        if not fetched < kick <= fetched + pd.Timedelta(hours=18):        # today's games only: later ones get their own fetch
            continue
        h, a, line = _abbr(sport, ev['home_team']), _abbr(sport, ev['away_team']), event_line(sport, ev)
        unknown |= {n for n, k in ((ev['home_team'], h), (ev['away_team'], a)) if not k}
        if h and a and line is not None:
            saved[ev['id']] = {'kick': kick.isoformat(), 'home': h, 'away': a, 'line': line, 't': data['fetched']}
    cut = pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=SEASON_DAYS)
    saved = {k: v for k, v in saved.items() if pd.Timestamp(v['kick']) > cut}
    if saved:
        json.dump(saved, open(_store(sport), 'w', encoding='utf-8'))
    if unknown:
        print(f'  ! Market rating: team names not matched: {", ".join(sorted(unknown))}')
    return saved


def scores(sport):
    """{(date, home, away): home margin} from the score feeds."""
    import pro_feeds as pf
    df = pf.nba_scores() if sport == 'nba' else pf.nhl_scores()
    if df is None or df.empty:
        return {}
    res = df['result'] if sport == 'nba' else df['home_goals'] - df['away_goals']
    return dict(zip(zip(df['date'].astype(str), df['home'], df['away']), res.astype(float)))


def b2b_adj(d):
    """Points toward the home side from back-to-backs, per played NBA game."""
    import situational as sit
    day = pd.to_datetime(d['kick'], utc=True).dt.tz_convert(ET).dt.normalize().dt.tz_localize(None)
    played, y = set(zip(d['home'], day)) | set(zip(d['away'], day)), pd.Timedelta(days=1)
    return np.array([abs(sit.NBA_B2B['away']) * ((a, t - y) in played) - abs(sit.NBA_B2B['home']) * ((h, t - y) in played)
                     for h, a, t in zip(d['home'], d['away'], day)])


def games(sport, own, now):
    """Games already played: date, home, away, neutral, line (home margin), result (NaN when not in yet)."""
    key = lambda kick, h, a: (pd.Timestamp(kick).tz_convert(ET).strftime('%Y-%m-%d'), h, a)
    log = pd.read_csv(f'projections_{sport}.csv', dtype={'game_id': str})
    try:
        res = pd.read_csv(f'results_{sport}.csv', dtype={'game_id': str}).drop_duplicates('game_id').set_index('game_id')['result']
    except (OSError, ValueError, KeyError):
        res = pd.Series(dtype=float)
    log['result'] = log['game_id'].map(res)
    log[['home', 'away']] = log[['home', 'away']].replace({'UTA': 'UTAH'})      # early NHL rows used the scoreboard's code
    feed = scores(sport)
    print(f'  Score feed: {len(feed)} finished {sport.upper()} games')
    log['kickoff'] = pd.to_datetime(log['kickoff'], utc=True)
    log = log[(log['kickoff'] < now) & (log['kickoff'] > now - pd.Timedelta(days=SEASON_DAYS))]
    rows = {key(r.kickoff, r.home, r.away): {'kick': r.kickoff, 'home': r.home, 'away': r.away, 'neutral': bool(r.neutral),
                                             'result': r.result, 'line': r.market_last, 'own': False}
            for r in log.itertuples()}
    for v in own.values():
        if pd.Timestamp(v['kick']) < now:
            row = rows.setdefault(key(v['kick'], v['home'], v['away']), {'neutral': False, 'result': np.nan})
            row.update(kick=pd.Timestamp(v['kick']), home=v['home'], away=v['away'], line=v['line'], own=True)
    for k, row in rows.items():
        if k in feed:
            row['result'] = feed[k]
    d = pd.DataFrame(list(rows.values()))
    if d.empty:
        return d
    if now >= pd.Timestamp(SEED_UNTIL, tz=ET):
        d = d[d['own']]
    return d[d['line'].notna()].reset_index(drop=True)


def fit(sport, d, now):
    """({team: rating}, home edge) from played games; ({}, None) when there are too few."""
    if len(d) < MIN_GAMES:
        return {}, None
    teams = sorted(set(d['home']) | set(d['away']))
    ix, n = {t: i for i, t in enumerate(teams)}, len(teams)
    X, r = np.zeros((len(d), n + 1)), np.arange(len(d))
    X[r, d['home'].map(ix)], X[r, d['away'].map(ix)] = 1, -1
    X[:, n] = (~d['neutral'].astype(bool)).astype(float)
    line = d['line'].to_numpy(float)
    y = line + SCORE_W[sport] * np.nan_to_num(d['result'].to_numpy(float) - line)      # no score yet: the line alone
    if sport == 'nba':
        y = y - b2b_adj(d)
    age = (now - pd.to_datetime(d['kick'], utc=True)).dt.total_seconds().to_numpy() / 86400
    w = 0.5 ** (age / HALF_LIFE)
    P = np.eye(n + 1) * RIDGE
    P[n, n] = 0.01
    b = np.linalg.solve((X * w[:, None]).T @ X + P, (X * w[:, None]).T @ y)
    return {t: float(b[i] - b[:n].mean()) for t, i in ix.items()}, float(b[n])


def build(sport, kicks):
    """Collect lines, fit, and return a function line(home, away, neutral) -> home margin or None. Never raises."""
    try:
        now = pd.Timestamp.now(tz='UTC')
        d = games(sport, collect(sport, kicks), now)
        rating, hfa = fit(sport, d, now)
        own = int(d['own'].sum()) if len(d) else 0
        print(f'  Market rating: {len(rating)} teams from {len(d)} games ({own} with our own Pinnacle line)'
              + (f', home edge {hfa:.2f}' if hfa is not None else ''))
    except Exception as e:
        print(f'  ! Market rating failed: {e}')
        rating, hfa = {}, None

    def line(home, away, neutral=False):
        if home not in rating or away not in rating:
            return None
        return round(rating[home] - rating[away] + (0.0 if neutral else hfa), 3)
    line.rating, line.hfa = rating, hfa
    return line


def gap_html(sport, gap):
    """The card's Gap: its size only, no side (gaps with this line have not predicted results)."""
    if gap is None or gap != gap:
        return '—'
    nhl, gap = sport == 'nhl', round(abs(gap), 1)
    if gap < (1.5 if nhl else 0.5):
        return '<span class="edge none">Even</span>'
    txt = f'{gap:.1f}%' if nhl else f'{gap:g} pt{"" if gap == 1 else "s"}'
    return f'<span class="edge{" strong" if gap >= GAP_STRONG[sport] else ""}">{txt}</span>'


def preview(sport, away, home, ours, market, gap, extra=()):
    """Short write-up for a featured game: the two numbers, what the gap means, what to check. Never a lean."""
    import dashboard_theme as theme
    out = [f'The {away} visit the {home}. How the market has rated these teams lately makes it {"a pick'em" if ours == "PICK" else ours}.']
    if gap is None or gap != gap:
        out.append('No line is posted yet.')
    elif abs(gap) < GAP_STRONG[sport]:
        out.append(f'The current line is {market}, in step with that.')
    else:
        out.append(f'The current line is {market}. A gap that size usually means something changed: an injury, rest'
                   + (', the starting goalie' if sport == 'nhl' else '') + ' or a new opinion of one of the teams.')
    return ''.join(f'<p>{theme.esc(x)}</p>' for x in out + list(extra))


METHOD = ('This page rates teams from the market itself: the closing lines of each team\'s recent games, nudged toward the '
          'final scores, with newer games counting more (a game loses half its weight every 10 days). So <b>AlphaPoint</b> '
          'is where the line would be if nothing had changed. <b>Gap</b> is how far the current line is from that. It is '
          'something to explain, not an edge: over two past seasons, these gaps did not predict results. ')
