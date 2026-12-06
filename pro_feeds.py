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
