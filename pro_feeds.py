"""
pro_feeds.py
AlphaPoint Sports: free, commercially licensed feeds for the pro leagues (Dylan, 2026-12-06: no paid NHL plan yet).
  NBA scores                       balldontlie free plan (BALLDONTLIE_API_KEY, 5 requests a minute)
  NHL scores, 5v5 xG, goalie GSAx  PuckAPI free plan (PUCKAPI_API_KEY, 500 credits a month)
PuckAPI budget: scores 5 + standings 2 once a day, goalies 10 every other day = about 370 a month.
Their terms don't allow passing the data on as files, and this repo and its 'data' branch are public: the saved copies
(nbav_feed_*.csv, nhl_feed_*.csv) are git-ignored and live only in the Actions cache. Never commit or print them.

Run: python pro_feeds.py   checks both keys (counts and field names only). Uses 17 PuckAPI credits.
"""
import os
import time

import pandas as pd
import requests

ET = 'America/New_York'
PUCK_FLOOR = 25
TO_OURS = {'TBL': 'TB', 'LAK': 'LA', 'NJD': 'NJ', 'SJS': 'SJ', 'UTA': 'UTAH', 'GSW': 'GS', 'NOP': 'NO', 'NYK': 'NY', 'SAS': 'SA', 'UTH': 'UTAH'}
_left = [None]


def _today():
    return pd.Timestamp.now(tz=ET)


def season_start():
    t = _today()
    return f'{t.year if t.month >= 9 else t.year - 1}-09-01'


def _saved(path, hours):
    """(saved frame or None, still fresh?)"""
    try:
        df = pd.read_csv(path)
    except (OSError, ValueError):
        return None, False
    return df, (time.time() - os.path.getmtime(path)) / 3600 < hours


def puck(tool, **args):
    """One PuckAPI call -> its data, or None. Stops near the end of the month's credits."""
    key = os.environ.get('PUCKAPI_API_KEY')
    if not key or (_left[0] is not None and _left[0] < PUCK_FLOOR):
        return None
    try:
        r = requests.post(f'https://mcp.puckapi.com/v1/{tool}', json=args, headers={'x-api-key': key}, timeout=40)
        if r.headers.get('x-credits-remaining'):
            _left[0] = int(float(r.headers['x-credits-remaining']))
        r.raise_for_status()
        return r.json().get('data')
    except Exception as e:
        print(f'  ! PuckAPI {tool}: {type(e).__name__} {getattr(getattr(e, "response", None), "status_code", "")}')
        return None


def bdl_games(start, end):
    """balldontlie NBA games between two dates -> list, or None."""
    key = os.environ.get('BALLDONTLIE_API_KEY')
    if not key:
        return None
    out, cursor = [], None
    for page in range(20):
        try:
            r = requests.get('https://api.balldontlie.io/v1/games', headers={'Authorization': key}, timeout=40, params={
                'start_date': start, 'end_date': end, 'per_page': 100, **({'cursor': cursor} if cursor else {})})
            r.raise_for_status()
            d = r.json()
        except Exception as e:
            print(f'  ! balldontlie games: {type(e).__name__} {getattr(getattr(e, "response", None), "status_code", "")}')
            return None
        out += d.get('data') or []
        cursor = (d.get('meta') or {}).get('next_cursor')
        if not cursor:
            break
        time.sleep(13)                       # 5 requests a minute
    return out


def _merge(path, old, new, key):
    df = pd.concat([x for x in (old, new) if x is not None and len(x)]).drop_duplicates(key, keep='last').sort_values('date')
    df.to_csv(path, index=False)
    return df


def nba_scores():
    """Finished NBA games this season: game_id, date, home, away, result (home margin). None without data."""
    path = 'nbav_feed_scores.csv'
    old, fresh = _saved(path, 3)
    if old is not None and str(old['date'].min()) < season_start():
        old, fresh = None, False                       # last season's file
    if fresh or not os.environ.get('BALLDONTLIE_API_KEY'):
        return old
    start = season_start() if old is None else (pd.Timestamp(old['date'].max()) - pd.Timedelta(days=4)).strftime('%Y-%m-%d')
    got = bdl_games(max(start, season_start()), _today().strftime('%Y-%m-%d'))
    if got is None:
        return old
    code = lambda t: TO_OURS.get(t['abbreviation'], t['abbreviation'])
    rows = [{'game_id': g['id'], 'date': g['date'][:10], 'home': code(g['home_team']), 'away': code(g['visitor_team']),
             'result': g['home_team_score'] - g['visitor_team_score']} for g in got if g.get('status_state') == 'final']
    return _merge(path, old, pd.DataFrame(rows), 'game_id') if rows or old is not None else None


def _ended(v):
    v = str(v or '').upper()
    return 'SO' if 'SO' in v or 'SHOOT' in v else 'OT' if 'OT' in v or 'OVER' in v else 'REG'


def nhl_scores():
    """Finished regular-season NHL games: game_id, date, home, away, home_goals, away_goals, end (REG / OT / SO)."""
    path = 'nhl_feed_scores.csv'
    old, fresh = _saved(path, 20)
    if old is not None and str(old['date'].min()) < season_start():
        old, fresh = None, False                       # last season's file
    if fresh:
        return old
    # 500 games a call: a first load walks the season in 2-month pieces; after that, the last few days
    t0 = pd.Timestamp(season_start()) if old is None else pd.Timestamp(old['date'].max()) - pd.Timedelta(days=4)
    rows, end = [], pd.Timestamp(_today().strftime('%Y-%m-%d'))
    while t0 <= end:
        t1 = min(t0 + pd.Timedelta(days=60), end)
        d = puck('get_games', game_state='FINAL', game_type='regular', limit=500,
                 date_from=t0.strftime('%Y-%m-%d'), date_to=t1.strftime('%Y-%m-%d'))
        if d is None:
            return old
        rows += d.get('games') or []
        t0 = t1 + pd.Timedelta(days=1)
    new = pd.DataFrame([{'game_id': int(g['id']), 'date': g['gameDate'][:10], 'home': TO_OURS.get(g['homeTeam'], g['homeTeam']),
                         'away': TO_OURS.get(g['awayTeam'], g['awayTeam']), 'home_goals': g['homeScore'],
                         'away_goals': g['awayScore'], 'end': _ended(g.get('endedIn'))} for g in rows])
    return _merge(path, old, new, 'game_id') if len(new) or old is not None else None


def nhl_teams():
    """Per team this season: abbr, gp, gf, ga, xgf_raw, xga_raw (expected goals at 5-on-5 only). None without data."""
    path = 'nhl_feed_teams.csv'
    old, fresh = _saved(path, 20)
    d = None if fresh else puck('get_standings')
    rows = (d or {}).get('standings') or []
    if len(rows) < 32:
        return old
    df = pd.DataFrame([{'abbr': TO_OURS.get(r['teamAbbrev'], r['teamAbbrev']), 'gp': r['gamesPlayed'],
                        'gf': r['goalsForPerGame'] * r['gamesPlayed'], 'ga': r['goalsAgainstPerGame'] * r['gamesPlayed'],
                        'xgf_raw': r['expectedGoalsFor'], 'xga_raw': r['expectedGoalsAgainst']} for r in rows])
    df.to_csv(path, index=False)
    return df


def _goalies(**args):
    out = {}
    for sort in ('wins', 'gaa'):                       # 50 a call: the regulars, then most of the rest
        d = puck('get_goalie_stats', sort_by=sort, min_games=1, limit=50, **args)
        if d is None:
            return None
        out.update({(g['playerId'], g['team']): g for g in d.get('goalies') or []})
    return pd.DataFrame([{'id': g['playerId'], 'name': g['playerName'], 'abbr': TO_OURS.get(g['team'], g['team']),
                          'gp': g['gamesPlayed'], 'gsax': g.get('gsax'), 'rest': g.get('restDays')} for g in out.values()])


def nhl_goalies():
    """
    Each goalie's goals saved above expected per game, shrunk like nhl_model.goalie_values (half of last season's rate,
    or zero, worth GOALIE_PRIOR_GP games): abbr, name, key, gp, starts, value, rest (days since he last played).
    """
    import nhl_model as m
    y = int(season_start()[:4])
    path, last_path = 'nhl_feed_goalies.csv', f'nhl_feed_goalies_{y - 1}.csv'
    df, fresh = _saved(path, 44)
    if not fresh:
        new = _goalies()
        if new is not None and len(new) >= 40:
            df = new
            df.to_csv(path, index=False)
    last, _ = _saved(last_path, 1)
    if last is None:
        last = _goalies(season=f'{y - 1}{y}')
        if last is not None:
            last.to_csv(last_path, index=False)        # saved even when empty, so it is asked for once
    if df is None or not len(df):
        return None
    prior = {} if last is None or not len(last) else {r.id: r.gsax / r.gp for r in last.itertuples() if r.gp >= 5 and r.gsax == r.gsax}
    g = df[df['gsax'].notna()].copy()
    p = g['id'].map(prior).fillna(0.0) * m.GOALIE_LAST_W
    g['value'] = ((g['gsax'] + p * m.GOALIE_PRIOR_GP) / (g['gp'] + m.GOALIE_PRIOR_GP)).round(3)
    g['key'], g['starts'] = g['name'].map(m.norm), g['gp']
    return g[['abbr', 'name', 'key', 'gp', 'starts', 'value', 'rest']].sort_values(['abbr', 'gp'], ascending=[True, False])


if __name__ == '__main__':
    g = bdl_games((_today() - pd.Timedelta(days=3)).strftime('%Y-%m-%d'), _today().strftime('%Y-%m-%d'))
    print('balldontlie games, last 3 days:', None if g is None else len(g), sorted(g[0]) if g else '')
    if g:
        print('  states', sorted({str(x.get('status_state')) for x in g}), 'codes', sorted({x['home_team']['abbreviation'] for x in g}))
    for tool, args in (('get_games', {'game_state': 'FINAL', 'date_from': season_start(), 'limit': 500}), ('get_standings', {}),
                       ('get_goalie_stats', {'sort_by': 'wins', 'min_games': 1, 'limit': 50}),
                       ('get_goalie_stats', {'sort_by': 'gaa', 'min_games': 1, 'limit': 50})):
        d = puck(tool, **args) or {}
        rows = next((v for v in d.values() if isinstance(v, list) and v), [])
        print(tool, args.get('sort_by', ''), len(rows), 'rows; fields', sorted(rows[0]) if rows else '', '| credits left', _left[0])
        if tool == 'get_games' and rows:
            print('  types', sorted({str(x.get('gameType')) for x in rows}), 'codes', len({x['homeTeam'] for x in rows}), sorted({x['homeTeam'] for x in rows}),
                  'dates', min(x['gameDate'] for x in rows), max(x['gameDate'] for x in rows), 'no score', sum(x.get('homeScore') is None for x in rows))
        if tool == 'get_goalie_stats' and rows:
            v = [x.get('gaa') for x in rows]
            print('  goalies per team min', pd.Series([x['team'] for x in rows]).value_counts().min(), 'teams', len({x['team'] for x in rows}),
                  'fewest games', min(x['gamesPlayed'] for x in rows), 'gaa order', 'up' if v[0] < v[-1] else 'down')
