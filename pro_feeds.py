"""
pro_feeds.py
AlphaPoint Sports: commercially licensed feeds for the pro leagues (Dylan, 2026-12-06: no paid NHL plan yet).
  NBA schedule, scores             balldontlie (BALLDONTLIE_API_KEY)
  NBA player stats, injuries       balldontlie NBA ALL-STAR plan, $9.99 a month (Dylan, 2026-12-06), same key
  NHL scores, 5v5 xG, goalie GSAx  PuckAPI free plan (PUCKAPI_API_KEY, 500 credits a month)
PuckAPI budget: scores 5 + standings 2 once a night (after 1:10 AM ET), goalies 10 every other day, skaters 20 every 2 weeks = about 415 a month,
plus 5 for each hurt skater whose last game has to be looked up (last_game; stops below LOOKUP_FLOOR credits).
Their terms don't allow passing the data on as files, and this repo and its 'data' branch are public: the saved copies
(nbav_feed_*.csv, nhl_feed_*.csv) are git-ignored and live only in the Actions cache. Never commit or print them.

Run: python pro_feeds.py [--nba]   checks the keys (counts and field names only). Uses 17 PuckAPI credits; --nba uses none.
"""
import os
import sys
import time

import pandas as pd
import requests

ET = 'America/New_York'
PUCK_FLOOR = 25
NIGHTLY = pd.Timedelta(hours=1, minutes=10)      # NHL games are over by then, West Coast included
LOOKUP_FLOOR = 110       # about 8 days of scores and goalies
TO_OURS = {'TBL': 'TB', 'LAK': 'LA', 'NJD': 'NJ', 'SJS': 'SJ', 'UTA': 'UTAH', 'WAS': 'WSH', 'GSW': 'GS', 'NOP': 'NO', 'NYK': 'NY', 'SAS': 'SA', 'UTH': 'UTAH'}
MORE = ['fgm', 'dreb', 'ast', 'stl', 'blk', 'pf']      # nba_shadow.py's player values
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


def _saved_nightly(path, now=None):
    """
    _saved, but new once a night: fresh when saved since the last NIGHTLY time (Eastern). The 1:17 AM build then has the whole
    night's NHL finals for one request a day (Dylan, 2026-12-22); if that build is missed or fails, the next one asks.
    """
    df, _ = _saved(path, 0)
    if df is None:
        return None, False
    now = (now or _today()).tz_localize(None)                     # wall-clock time, so clock changes don't move it
    last = now.normalize() + NIGHTLY
    last = last if now >= last else last - pd.Timedelta(days=1)
    saved = pd.Timestamp(os.path.getmtime(path), unit='s', tz='UTC').tz_convert(ET).tz_localize(None)
    return df, saved >= last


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


def _bdl(path, pages=200, **params):
    """Every page of a balldontlie NBA endpoint -> list, or None. Waits when the plan's per-minute limit is hit."""
    key = os.environ.get('BALLDONTLIE_API_KEY')
    if not key:
        return None
    out, cursor = [], None
    for _ in range(pages):
        for attempt in range(6):
            try:
                r = requests.get(f'https://api.balldontlie.io/v1/{path}', headers={'Authorization': key}, timeout=40,
                                 params={**params, 'per_page': 100, **({'cursor': cursor} if cursor else {})})
                if r.status_code == 429 and attempt < 5:
                    time.sleep(15)
                    continue
                r.raise_for_status()
                d = r.json()
                break
            except Exception as e:
                code = getattr(getattr(e, 'response', None), 'status_code', '')
                print(f'  ! balldontlie {path}: {type(e).__name__} {code}' + (' (needs the NBA ALL-STAR plan)' if code in (401, 403) else ''))
                return None
        out += d.get('data') or []
        cursor = (d.get('meta') or {}).get('next_cursor')
        if not cursor:
            break
        time.sleep(0.5)
    return out


def _code(t):
    return TO_OURS.get(t['abbreviation'], t['abbreviation'])


def _merge(path, old, new, key):
    df = pd.concat([x for x in (old, new) if x is not None and len(x)]).drop_duplicates(key, keep='last').sort_values('date')
    df.to_csv(path, index=False)
    return df


def game_id(date, away, home):
    return f'{str(date)[:10].replace("-", "")}_{away}_{home}'


def nba_schedule():
    """
    Every regular-season NBA game this season: game_id, bdl (its id there), date, kick, home, away, home_pts, away_pts,
    final (0/1), neutral, result. The whole season is read twice a day, the days around today at most hourly.
    """
    path, full_path = 'nbav_feed_games.csv', 'nbav_feed_games_full.txt'
    old, fresh = _saved(path, 0.9)
    if old is not None and str(old['date'].min()) < season_start():
        old, fresh = None, False                       # last season's file
    if not fresh and os.environ.get('BALLDONTLIE_API_KEY'):
        full = old is None or not os.path.exists(full_path) or time.time() - os.path.getmtime(full_path) > 12 * 3600
        near = {'start_date': (_today() - pd.Timedelta(days=3)).strftime('%Y-%m-%d'),
                'end_date': (_today() + pd.Timedelta(days=4)).strftime('%Y-%m-%d')}
        got = _bdl('games', **({'seasons[]': int(season_start()[:4]), 'postseason': 'false'} if full else near))
        rows = [{'game_id': game_id(g['date'], _code(g['visitor_team']), _code(g['home_team'])), 'bdl': g['id'], 'date': g['date'][:10],
                 'kick': g.get('datetime') or '', 'home': _code(g['home_team']), 'away': _code(g['visitor_team']),
                 'home_pts': g['home_team_score'], 'away_pts': g['visitor_team_score'],
                 'final': int(g.get('status_state') == 'final'), 'neutral': g.get('ist_stage') == 'Championship'}
                for g in got or [] if not (g.get('postponed') and g.get('status_state') != 'final')]
        if rows:
            old = _merge(path, None if full else old, pd.DataFrame(rows), 'bdl')
            if full:
                open(full_path, 'w').write(_today().isoformat())
    if old is None:
        return None
    df = old.copy()
    df['result'] = (df['home_pts'] - df['away_pts']).where(df['final'] == 1).astype(float)
    return df


def nba_scores():
    """Finished NBA games this season (nba_schedule rows). None without data."""
    df = nba_schedule()
    return None if df is None else df[df['final'] == 1]


def nba_players(scores):
    """One row per player per finished game (balldontlie NBA ALL-STAR plan), topped up as games finish; may be None."""
    path = 'nbav_feed_pstats.csv'
    old, _ = _saved(path, 1)
    if old is not None and len(old) and str(old['date'].min()) < season_start():
        old = None
    if scores is None or scores.empty:
        return old
    have = [] if old is None or 'dreb' not in old else old.loc[old['dreb'].notna(), 'game_id']   # dreb: added 2026-12-06
    need = scores[~scores['game_id'].isin(have)]
    if len(need) and os.environ.get('BALLDONTLIE_API_KEY'):
        got = _bdl('stats', start_date=str(need['date'].min()), end_date=str(need['date'].max()))
        ids = dict(zip(need['bdl'], zip(need['game_id'], need['date'])))
        mins = lambda v: float(str(v or 0).split(':')[0] or 0)
        rows = [{'game_id': ids[s['game']['id']][0], 'date': ids[s['game']['id']][1], 'team': _code(s['team']),
                 'player': f"{s['player']['first_name']} {s['player']['last_name']}".strip(), 'pos': s['player'].get('position') or '',
                 'minutes': mins(s.get('min')), 'pts': s.get('pts') or 0, 'fga': s.get('fga') or 0, 'fg3m': s.get('fg3m') or 0,
                 'fg3a': s.get('fg3a') or 0, 'ftm': s.get('ftm') or 0, 'fta': s.get('fta') or 0, 'oreb': s.get('oreb') or 0,
                 'tov': s.get('turnover') or 0, **{c: s.get(c) or 0 for c in MORE}} for s in got or [] if s['game']['id'] in ids and mins(s.get('min')) > 0]
        new = pd.DataFrame(rows)
        if len(new):                                   # a game counts once both teams' minutes are in (240 a side)
            ok = new.groupby(['game_id', 'team'])['minutes'].sum().ge(215).groupby('game_id').sum()
            new = new[new['game_id'].isin(ok[ok == 2].index)]
        if len(new):
            old = _merge(path, old, new, ['game_id', 'team', 'player'])
    return old


PRIOR, PRIOR_OLD = 'nbav_feed_prior2.csv', 'nbav_feed_prior.csv'      # val with the 2026-12-07 weights / the ones before


def _prior_months():
    y0 = int(season_start()[:4])
    return [(y, str(m)) for y in (y0 - 2, y0 - 1) for m in pd.period_range(f'{y}-10', f'{y + 1}-04', freq='M')]


def nba_prior(value):
    """
    The two seasons before this one as totals per player (player, minutes, val), for nba_shadow.py. value: rows -> box value.
    Read two months per build until all 14 are in; until then the old file if it is complete, else None.
    """
    old, _ = _saved(PRIOR, 1)
    months = _prior_months()
    have = set() if old is None else set(old['month'])
    todo = [(y, m) for y, m in months if m not in have]
    for y, m in todo[:2] if os.environ.get('BALLDONTLIE_API_KEY') else []:
        got = _bdl('stats', **{'seasons[]': y, 'postseason': 'false', 'start_date': f'{m}-01', 'end_date': str(pd.Period(m).end_time.date())})
        rows = [{'player': f"{s['player']['first_name']} {s['player']['last_name']}".strip(), 'minutes': float(str(s.get('min') or 0).split(':')[0] or 0),
                 'tov': s.get('turnover') or 0, **{c: s.get(c) or 0 for c in ['pts', 'fga', 'fg3m', 'fg3a', 'ftm', 'fta', 'oreb'] + MORE}}
                for s in got or [] if s.get('player')]
        new = pd.DataFrame(rows)
        if len(new):
            new = new[new['minutes'] > 0]
            new = new.assign(val=value(new)).groupby('player', as_index=False)[['minutes', 'val']].sum().assign(month=m)
            old = new if old is None else pd.concat([old, new])
            old.to_csv(PRIOR, index=False)
            todo = [x for x in todo if x[1] != m]
        print(f'  NBA past seasons: {14 - len(todo)} of 14 months saved')
    got = nba_prior_saved()
    return got if set(got['month']) == {m for _, m in months} else None


def nba_prior_saved():
    """Whatever past-season totals nba_prior has loaded so far (possibly none); no API call."""
    need = [m for _, m in _prior_months()]
    files = [f[f['month'].isin(need)] for f in (_saved(PRIOR, 1)[0], _saved(PRIOR_OLD, 1)[0]) if f is not None]
    return max(files, key=lambda f: f['month'].nunique(), default=pd.DataFrame({'player': [], 'minutes': [], 'val': [], 'month': []}))


def nba_rosters():
    """{team: players on it now} from balldontlie's active list, read twice a day; {} without data."""
    path = 'nbav_feed_rosters.csv'
    old, fresh = _saved(path, 12)
    if not fresh:
        rows = [{'team': _code(p['team']), 'player': f"{p['first_name']} {p['last_name']}".strip()}
                for p in _bdl('players/active') or [] if p.get('team')]
        if len(rows) > 300:
            old = pd.DataFrame(rows)
            old.to_csv(path, index=False)
    return {} if old is None else {t: set(x) for t, x in old.groupby('team')['player']}


def nba_box(scores, players):
    """Team box scores in nba_value_metrics' layout (one row per team per game) from the player rows."""
    if players is None or players.empty or scores is None:
        return pd.DataFrame()
    cols = ['fga', 'fg3m', 'fg3a', 'ftm', 'fta', 'oreb', 'tov']
    t = players.groupby(['game_id', 'team'])[cols + ['minutes']].sum()
    rows = []
    for g in scores[scores['game_id'].isin(players['game_id'])].itertuples():
        for team, opp, pts, opp_pts, side in ((g.home, g.away, g.home_pts, g.away_pts, 1), (g.away, g.home, g.away_pts, g.home_pts, -1)):
            if (g.game_id, team) not in t.index or (g.game_id, opp) not in t.index:
                continue
            a, b = t.loc[(g.game_id, team)], t.loc[(g.game_id, opp)]
            rows.append({'game_id': g.game_id, 'date': g.date, 'team': team, 'opponent': opp, 'home': 0 if g.neutral else side,
                         'pts': float(pts), 'opp_pts': float(opp_pts), 'ot': int(max(a['minutes'], b['minutes']) > 250),
                         **{c: float(a[c]) for c in cols}, **{f'o_{c}': float(b[c]) for c in cols}})
    return pd.DataFrame(rows)


def nba_injuries(names):
    """
    The current injury list (ALL-STAR plan), in the layout injury_wire.nba_candidates reads. names: {team: full name}.
    The notes start with their date ('Nov 16: ...'), which dates the item. Saved, so an outage shows the last list.
    """
    import json
    path = 'news_cache_nba_injuries.json'              # an existing cache pattern; git-ignored
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 0.9 * 3600:
        return json.load(open(path, encoding='utf-8'))
    got, teams = _bdl('player_injuries'), _bdl('teams', pages=1)
    if got is None or not teams:
        return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else []
    team = {t['id']: _code(t) for t in teams}
    out = {}
    for i in got:
        p, text = i['player'], i.get('description') or ''
        day = pd.to_datetime(f"{text.split(':')[0]} {_today().year}", format='%b %d %Y', errors='coerce')
        if day == day and day > _today().tz_localize(None) + pd.Timedelta(days=2):
            day -= pd.DateOffset(years=1)
        note = text.split(':', 1)[1].strip() if day == day else text
        out.setdefault(names.get(team.get(p.get('team_id'))), []).append({
            'athlete': {'displayName': f"{p['first_name']} {p['last_name']}".strip(), 'position': {'abbreviation': p.get('position') or ''}},
            'status': i.get('status') or '', 'shortComment': note,
            'date': day.strftime('%Y-%m-%dT12:00:00+00:00') if day == day else ''})
    feed = [{'displayName': k, 'injuries': v} for k, v in out.items() if k]
    json.dump(feed, open(path, 'w', encoding='utf-8'))
    return feed


def _ended(v):
    v = str(v or '').upper()
    return 'SO' if 'SO' in v or 'SHOOT' in v else 'OT' if 'OT' in v or 'OVER' in v else 'REG'


def nhl_scores():
    """Finished regular-season NHL games: game_id, date, home, away, home_goals, away_goals, end (REG / OT / SO)."""
    path = 'nhl_feed_scores.csv'
    old, fresh = _saved_nightly(path)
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
    old, fresh = _saved_nightly(path)           # with the scores, so the two cover the same games
    fresh = fresh and 'corsi' in old            # a file saved before 2026-12-10 has no shot share: ask again
    d = None if fresh else puck('get_standings')
    rows = (d or {}).get('standings') or []
    if len(rows) < 32:
        return old
    df = pd.DataFrame([{'abbr': TO_OURS.get(r['teamAbbrev'], r['teamAbbrev']), 'gp': r['gamesPlayed'],
                        'gf': r['goalsForPerGame'] * r['gamesPlayed'], 'ga': r['goalsAgainstPerGame'] * r['gamesPlayed'],
                        'xgf_raw': r['expectedGoalsFor'], 'xga_raw': r['expectedGoalsAgainst'], 'corsi': r.get('corsiPct')} for r in rows])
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
                          'gp': g['gamesPlayed'], 'gsax': g.get('gsax'), 'rest': g.get('restDays'), 'sv': g.get('savePct'), 'sv_hd': g.get('highDangerSavePct'),
                          'sv10': g.get('rollingSavePct')} for g in out.values()])


def nhl_goalies():
    """
    Each goalie's goals saved above expected per game, shrunk like nhl_model.goalie_values (half of last season's rate,
    or zero, worth GOALIE_PRIOR_GP games): abbr, name, key, gp, starts, value, rest (days since he last played).
    """
    import nhl_model as m
    y = int(season_start()[:4])
    path, last_path = 'nhl_feed_goalies.csv', f'nhl_feed_goalies_{y - 1}.csv'
    df, fresh = _saved(path, 44)
    if not fresh or 'sv' not in df:             # a file saved before 2026-12-10 has no save percentages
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
    for c in ('sv', 'sv_hd', 'sv10'):           # share of shots stopped: season, hardest shots, last 10 games
        g[c] = pd.to_numeric(g[c], errors='coerce') if c in g else float('nan')
    return g[['abbr', 'name', 'key', 'gp', 'starts', 'value', 'rest', 'gsax', 'sv', 'sv_hd', 'sv10']].sort_values(['abbr', 'gp'], ascending=[True, False])


def _minutes(v):
    """Average ice time in minutes from '21:30', seconds or minutes."""
    if isinstance(v, str) and ':' in v:
        a, b = v.split(':')[:2]
        return int(a) + int(b) / 60
    v = pd.to_numeric(v, errors='coerce')
    return v / 60 if v > 60 else v


def _skaters(**args):
    out = {}
    for sort in ('points', 'assists', 'goals', 'shots'):      # 50 a call: between them, nearly every skater who matters
        d = puck('get_skater_season_stats', sort_by=sort, min_games=5, limit=50, **args)
        if d is None:
            break
        out.update({s['playerId']: s for s in d.get('skaters') or []})
    return pd.DataFrame([{'id': s['playerId'], 'name': s['playerName'], 'abbr': TO_OURS.get(s['team'], s['team']), 'pos': s['position'],
                          'gp': s['gamesPlayed'], 'pts': s['points'], 'toi': _minutes(s['avgToiPerGame'])} for s in out.values()])


def nhl_skaters():
    """
    The league's leading skaters and a ROUGH worth in goals per game over a fill-in (Dylan, 2026-12-06: "a rough
    assumption"): abbr, name, gp, value, asof (the date of gp). Not tested and never in our number. Set by hand so a
    superstar is worth about 0.3 goals (5% win chance), a first-liner 0.1 (1.5-2%). Last season counts as PRIOR games.
    """
    PRIOR = 20
    y = int(season_start()[:4])
    path, last_path = f'nhl_feed_skaters_{y}.csv', f'nhl_feed_skaters_{y - 1}.csv'
    df, fresh = _saved(path, 24 * 14)
    if not fresh and (df is None or (_left[0] or 0) > 120):     # the scores come first when credits run low
        new = _skaters(season=f'{y}{y + 1}')
        if len(new) >= 40:
            df = new.assign(asof=_today().strftime('%Y-%m-%d'))
            df.to_csv(path, index=False)
    if df is None or not len(df):
        return None
    last, _ = _saved(last_path, 1)
    if last is None:
        last = _skaters(season=f'{y - 1}{y}')
        if len(last) >= 40:
            last.to_csv(last_path, index=False)
    both = df
    if last is not None and len(last):
        both = pd.concat([df, last[~last['id'].isin(df['id'])].assign(gp=0, pts=0)])      # off this season's lists (hurt, or a slow start): no asof
        both = both.merge(last[['id', 'gp', 'pts', 'toi']].rename(columns={'gp': 'gp0', 'pts': 'pts0', 'toi': 'toi0'}), on='id', how='left')
    else:
        both = both.assign(gp0=0, pts0=0, toi0=float('nan'))
    d = both['pos'].astype(str).str.upper().str.startswith('D')
    rate0 = (both['pts0'] / both['gp0']).where(both['gp0'] > 0, d.map({True: 0.25, False: 0.45}))
    rate = (both['pts'] + PRIOR * rate0) / (both['gp'] + PRIOR)
    toi = (both['toi'] * both['gp'] + both['toi0'].fillna(both['toi']) * PRIOR) / (both['gp'] + PRIOR)
    fwd, dman = 0.22 * (rate - 0.45) + 0.006 * (toi - 17), 0.10 * (rate - 0.25) + 0.015 * (toi - 19)
    both['value'] = fwd.where(~d, dman).clip(lower=0).round(3)
    return both[['id', 'abbr', 'name', 'gp', 'value', 'asof']]


def last_game(pid, maybe=False, fetch=True):
    """
    The date of a skater's last game this season ('' = hasn't played), or None when not known. Looked up once and kept
    while he stays on the injury notes (seen in the last week); 4 days for a questionable player, who may have played since.
    """
    path = 'nhl_feed_lastgame.csv'
    today = _today().strftime('%Y-%m-%d')
    ago = lambda d: (pd.Timestamp(today) - pd.Timestamp(d)).days
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False).set_index('id')
    except (OSError, ValueError):
        df = pd.DataFrame(columns=['last', 'fetched', 'seen'], index=pd.Index([], name='id'))
    key = str(int(pid))
    row = df.loc[key] if key in df.index and df.at[key, 'fetched'] >= season_start() else None
    if row is not None and (not fetch or (ago(row['fetched']) < 4 if maybe else ago(row['seen']) <= 7)):
        last, fetched = row['last'], row['fetched']
    elif not fetch or (_left[0] is not None and _left[0] < LOOKUP_FLOOR):
        return None
    else:
        y = int(season_start()[:4])
        d = puck('get_player_game_log', player_id=int(pid), season=f'{y}{y + 1}')
        if d is None:
            return None
        last, fetched = max((str(g['gameDate'])[:10] for g in d.get('games') or [] if g.get('gameDate')), default=''), today
        print(f'  Looked up a skater\'s last game; PuckAPI credits left {_left[0]}')
    df.loc[key] = [last, fetched, today]
    df.to_csv(path)
    return last


if __name__ == '__main__':
    g = _bdl('games', start_date=(_today() - pd.Timedelta(days=3)).strftime('%Y-%m-%d'), end_date=_today().strftime('%Y-%m-%d'))
    print('balldontlie games, last 3 days:', None if g is None else len(g), sorted(g[0]) if g else '')
    if g:
        print('  states', sorted({str(x.get('status_state')) for x in g}), 'codes', sorted({x['home_team']['abbreviation'] for x in g}))
    st, inj = _bdl('stats', pages=1, start_date=(_today() - pd.Timedelta(days=2)).strftime('%Y-%m-%d')), _bdl('player_injuries', pages=1)
    print('balldontlie ALL-STAR: stats', None if st is None else len(st), '| injuries', None if inj is None else len(inj),
          sorted({str(x.get('status')) for x in inj or []}), sorted({str(x.get('min'))[:3] for x in st or []})[:5])
    for tool, args in () if '--nba' in sys.argv else (('get_games', {'game_state': 'FINAL', 'date_from': season_start(), 'limit': 500}), ('get_standings', {}),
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
