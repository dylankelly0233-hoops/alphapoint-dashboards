"""
gap_research.py
AlphaPoint Sports — Research Assistant: why does our line differ from the market? (NFL, CFB Power 4)

Two halves:
  1. The hourly build (nfl_dashboard.py / cfb_p4_dashboard.py) calls write_candidates(): every upcoming game where our
     line is GAP_MIN+ points from the market goes into gap_candidates_{sport}.json with the clues we already have
     (curated Injury Wire items for both teams, the opener and line move, each rating source's own line, weather,
     and each team's recent history of disagreement with the market from projections_{sport}.csv, including a flag
     when our gap on a team swung a lot since its last game: often a player coming back or going out that ratings
     don't see).
  2. The daily Claude run (refresh_gap_research.md, inside the 9 AM CFB / 10 AM NFL tasks) researches each game on the
     web and writes gap_notes_{sport}.json: a verdict (explained / partly / unexplained) and 1-3 cited reasons.
Game cards show it as 'Why the market differs' (card_row); the projections context logs the verdict ('gap_verdict')
so we can test later whether unexplained gaps beat the line and explained ones don't. Notes never change our line.
"""

import json
import os
import re
import unicodedata
from datetime import datetime, timezone

import pandas as pd

import dashboard_theme as theme
import note_fresh

GAP_MIN = {'nfl': 2.0, 'cfb': 3.0, 'nba': 3.0, 'cbb': 4.0, 'nhl': 0.3, 'epl': 0.4}   # NHL / EPL in goals (~biggest quarter)
WATCH_ALL = {'nfl', 'cfb', 'nba', 'cbb', 'nhl', 'epl'}   # Rating watch for every team on the slate (CBB: games with a Power 4 / Big East team)
HIST_N = 6            # each team's last N logged games for the 'consistently higher / lower' read
SWING = {'nfl': 4.0, 'cfb': 7.0, 'nba': 4.0, 'cbb': 4.5, 'nhl': 0.6, 'epl': 0.6}   # our gap on a team moved this much since its previous game
                     # -> worth checking who is in or out (about the biggest 10% of swings in each sport, 2026-11-20)
UNIT = {'nhl': 'goals', 'epl': 'goals'}   # everything else is points
DIGITS = {'nhl': 2, 'epl': 2}
ONE = {'nhl': 0.15, 'epl': 0.15}   # 'higher / lower on a team' = a gap this big (1 point elsewhere)


LEAN = ('nba', 'nhl')     # market-based line, researched only for big gaps on game day (gap_todo.LEAN)
PRO_FACTS = {}            # NBA / NHL: {sport: {team: pro_facts.py facts}}, set by the dashboards for this build


def _pf(sport, team):
    return (PRO_FACTS.get(sport) or {}).get(team) or {}


def lineup_net(sport, gid, team, wire_items=None):
    """Points a team is weaker by tonight: injury_points, less players who are back (NBA)."""
    return round(injury_points(sport, gid, team, wire_items)[0] - sum(x['pts'] for x in _pf(sport, team).get('back') or []), 1)


def _today_game(gid):
    return str(gid)[:8] == pd.Timestamp.now(tz='America/New_York').strftime('%Y%m%d')


def changed_bits(sport, teams, gid):
    """What our feeds say changed lately, one plain line per fact (pro_facts.py). teams: (key, display name) pairs."""
    out = []
    who = lambda rows: ', '.join(f"{x['player']} ({x['status']}, worth about {x['pts']:g} {long_u(sport)})" for x in rows[:3])
    for t, name in teams:
        f = _pf(sport, t)
        if f.get('out'):
            out.append(f'The {name} are missing {who(f["out"])}')
        if f.get('back'):
            out.append(f'The {name} have {who(f["back"])} back')
        if f.get('played_yesterday') and _today_game(gid):
            out.append(f'The {name} played yesterday, so their backup goalie is more likely to start')
        if f.get('market_lately'):
            x = f['market_lately']
            out.append(f'Over their last 3 games, the betting market has rated the {name} about {abs(x):g} {long_u(sport)} {"better" if x > 0 else "worse"} than we do')
    return out


def _r(sport, x):
    return round(x, DIGITS.get(sport, 1))


def _u(sport):
    return UNIT.get(sport, 'pts')


def long_u(sport):
    return UNIT.get(sport, 'points')


def _team_gaps(sport):
    """{team: [(kickoff, our gap from that team's side = ours - market), ...]} for games already played, oldest first."""
    try:
        p = pd.read_csv(f'projections_{sport}.csv', dtype={'game_id': str})
    except (OSError, ValueError):
        return {}
    p = p.dropna(subset=['ours_last', 'market_last'])
    p['k'] = pd.to_datetime(p['kickoff'], utc=True, errors='coerce')
    p = p[p['k'] < pd.Timestamp.now(tz='UTC')].sort_values('k')
    if sport in LEAN:           # gaps logged by the old NBA / NHL blend say nothing about the market-based line
        import extras
        p = p[p['k'] >= pd.Timestamp(extras.RATING_RESET[sport], tz='America/New_York') + pd.Timedelta(days=1)]
    out = {}
    for r in p.itertuples():
        g = float(r.ours_last) - float(r.market_last)
        out.setdefault(r.home, []).append((r.k, g))
        out.setdefault(r.away, []).append((r.k, -g))
    return out


_HIST = {}


def history(sport, team, gap_now=None):
    """
    {'n', 'higher', 'lower', 'avg', 'last', 'swing'} for one team: of its last HIST_N games, how often we were higher /
    lower on it than the market, the average gap, its previous game's gap, and how far today's gap moved from it.
    """
    if sport not in _HIST:
        _HIST[sport] = _team_gaps(sport)
    g = [x for _, x in _HIST[sport].get(team, [])][-HIST_N:]
    if not g:
        return None
    one = ONE.get(sport, 1.0)
    out = {'n': len(g), 'higher': sum(x >= one for x in g), 'lower': sum(x <= -one for x in g),
           'avg': _r(sport, sum(g) / len(g)), 'last': _r(sport, g[-1])}
    if gap_now is not None and sport not in LEAN:
        out['swing'] = _r(sport, gap_now - g[-1])
    return out


def history_text(h, name, sport=None):
    """'We have been higher on Chiefs than the market in 5 of their last 6 games (average +2.8)'."""
    if not h or h['n'] < 3:
        return ''
    big = 1.5 * ONE.get(sport, 1.0)
    if h['higher'] >= max(4, h['n'] - 1) and h['avg'] >= big:
        return f'We have rated {name} better than the market has in {h["higher"]} of their last {h["n"]} games, by about {h["avg"]:g} {long_u(sport)} on average.'
    if h['lower'] >= max(4, h['n'] - 1) and h['avg'] <= -big:
        return f'We have rated {name} worse than the market has in {h["lower"]} of their last {h["n"]} games, by about {-h["avg"]:g} {long_u(sport)} on average.'
    return ''


def _inj_text(item):
    """An Injury Wire item's text, with its point value when the sport has player values."""
    t, imp = item.get('text') or '', item.get('impact') or {}
    if imp.get('value') is not None:
        t += f" [worth ≈{imp['value']:g} pts/game" + (f"; {imp['adj']:g} counted tonight" if imp.get('adj') else '') + ']'
    return t


def pinnacle_facts(g, ours):
    """
    Pinnacle line-move facts for one game (Dylan, 2026-11-30: explain line moves instead of re-searching for them), from
    odds_api.sharp_lines: first-seen and current spread (home team's number) and total, the spread move from our side
    (toward_us = Pinnacle moved toward our projected line), and each change with the two fetch times it fell between.
    ours: our projected home margin. None when Pinnacle has no line for the game.
    """
    if not g:
        return None
    (s0, t0, ft), (s1, t1) = g['first'], g['now']
    out = {'first': {'spread_home': s0, 'total': t0, 'seen': ft}, 'now': {'spread_home': s1, 'total': t1,
                                                                        'as_of': g.get('fetched')}}
    if s0 is not None and s1 is not None:
        mv = s0 - s1                                    # + = toward the home team (its margin went up)
        out['spread_move'] = round(mv, 1)
        if mv and ours is not None:
            out['toward_us'] = (mv > 0) == (ours > -s0)
        if ours is not None:
            out['gap_vs_pinnacle_now'] = round(ours + s1, 1)    # our home margin minus Pinnacle's
    if t0 is not None and t1 is not None:
        out['total_move'] = round(t1 - t0, 1)
    ch = []
    hist = g.get('moves') or []
    for a, b in zip(hist, hist[1:]):
        d = {'between': [b.get('after') or a.get('t'), b.get('t')]}
        if a.get('spread') is not None and b.get('spread') is not None and a['spread'] != b['spread']:
            d['spread_home'] = [a['spread'], b['spread']]
        if a.get('total') is not None and b.get('total') is not None and a['total'] != b['total']:
            d['total'] = [a['total'], b['total']]
        if len(d) > 1:
            ch.append(d)
    out['changes'] = ch
    return out


NFL_GROUPS = {'QB': 'QB', 'RB': 'RB', 'FB': 'RB', 'WR': 'WR', 'TE': 'TE', 'T': 'OL', 'G': 'OL', 'C': 'OL', 'OT': 'OL',
              'OG': 'OL', 'OL': 'OL', 'DE': 'DL', 'DT': 'DL', 'NT': 'DL', 'DL': 'DL', 'EDGE': 'DL', 'LB': 'LB',
              'ILB': 'LB', 'OLB': 'LB', 'MLB': 'LB', 'CB': 'CB', 'DB': 'CB', 'S': 'S', 'SS': 'S', 'FS': 'S'}
_NFL_INJ = {}


def _nfl_inj():
    if 'd' not in _NFL_INJ:
        try:
            _NFL_INJ['d'] = json.load(open('injury_candidates_nfl.json', encoding='utf-8'))
            _NFL_INJ['v'] = json.load(open('nfl_player_values.json', encoding='utf-8'))['points']
        except (OSError, ValueError, KeyError):
            _NFL_INJ['d'], _NFL_INJ['v'] = {}, {}
    return _NFL_INJ['d'], _NFL_INJ['v']


NFL_OUT = {'Out', 'Doubtful', 'Injured Reserve', 'Suspension'}
NFL_QB = {}      # nfl_model.qb_table for this build (set by nfl_dashboard): backups and the proposed QB adjustment


def injury_points(sport, gid, team, wire_items=None):
    """
    (points the team is weaker by tonight, [who]) — the numbers the build fills in so the Research Assistant only has
    to judge (Dylan, 2026-11-30, 'numbers only').
      CBB / NBA: out / doubtful Injury Wire items' 'counted tonight' values (cbb_players / nba player values).
      NFL: non-QB starters (60%+ snaps) newly Out / Doubtful / IR / suspended on this week's official report (status
           new this week), at the measured market move for the position (nfl_player_values.json: a floor), plus a
           backup QB at our proposed adjustment (NFL_QB), which is not in our line.
    """
    if sport == 'nfl':
        d, vals = _nfl_inj()
        try:
            wk = int(str(gid).split('_')[1])
        except (IndexError, ValueError):
            wk = None
        pts, who = 0.0, []
        rows = (((d.get('teams') or {}).get(team) or {}).get('starters_on_report') or []) if d and d.get('week') == wk else []
        for r in rows:                                   # this week's official report only
            grp = NFL_GROUPS.get(str(r.get('pos', '')).upper())
            if (r.get('status') in NFL_OUT and grp in vals and grp != 'QB' and (r.get('pct') or 0) >= 0.6
                    and (r.get('days_old') or 0) < 7 and not r.get('qb1')):
                pts += float(vals[grp])
                who.append(f"{r.get('pos')} {r['name']}")
        q = NFL_QB.get(team) or {}
        if q.get('backup') and q.get('points'):          # a backup starts: not in our line since 2026-11-30
            pts += abs(float(q['points']))
            who.insert(0, f"QB {q.get('name') or 'backup'} for {q.get('regular') or 'the regular'}"
                       if q.get('why') != 'wire' else f"QB: new starter per the Injury Wire ({q.get('name') or 'the regular'} started last game)")
        return round(pts, 1), who
    if sport in LEAN:              # NBA: absences that are new compared with the recent lines (pro_facts.py)
        rows = _pf(sport, team).get('out') or []
        return round(sum(x['pts'] for x in rows), 1), [x['player'] for x in rows]
    hits = [i for i in (wire_items or {}).get(team) or [] if (i.get('impact') or {}).get('adj')]
    return round(sum(i['impact']['adj'] for i in hits), 1), [i.get('player') for i in hits]


def if_out(sport, gid, team, wire_items=None):
    """
    'What would move this line' (Dylan, 2026-11-30): each questionable key player on a team, and how many points the
    line should move if he sits: [{'player', 'pos', 'status', 'pts', 'basis'}], biggest first.
      NFL: starters (60%+ snaps) listed Questionable on this week's official report (only when the report is for this
           game's week), valued at the measured market move for a newly missing starter at his position
           (nfl_player_values.json: a floor; a star can be worth more).
      CBB: curated Injury Wire items marked questionable with a player value, counted like 'out' tonight (value less
           the share of games he already missed, phased in as in cbb_players).
    """
    out = []
    if sport == 'nfl':
        d, vals = _nfl_inj()
        try:
            wk = int(str(gid).split('_')[1])
        except (IndexError, ValueError):
            wk = None
        if not d or wk is None or d.get('week') != wk:
            return out
        for r in ((d.get('teams') or {}).get(team) or {}).get('starters_on_report') or []:
            grp = NFL_GROUPS.get(str(r.get('pos', '')).upper())
            if r.get('status') == 'Questionable' and grp in vals and (r.get('pct') or 0) >= 0.6:
                qb = grp == 'QB' and (r.get('qb1') or (r.get('pct') or 0) >= 0.4)
                qpts = abs(float((NFL_QB.get(team) or {}).get('points') or 0)) if qb else 0
                out.append({'player': r['name'], 'pos': r.get('pos'), 'status': 'questionable',
                            'pts': qpts or float(vals[grp]),
                            'basis': 'our proposed backup-QB adjustment' if qpts else
                                     'typical market move for a missing starter at this position (a floor)'})
    elif sport in LEAN:
        out = [{'player': x['player'], 'pos': None, 'status': x['status'], 'pts': x['pts'], 'basis': 'our player value'}
               for x in _pf(sport, team).get('maybe') or []]
    elif sport == 'cbb':
        for it in (wire_items or {}).get(team) or []:
            imp = it.get('impact') or {}
            if str(it.get('status', '')).lower() != 'questionable' or imp.get('value') is None:
                continue
            tg, gp = int(imp.get('team_games') or 0), int(imp.get('games') or 0)
            priced = ((tg - gp) / tg) * min(1.0, tg / 10) if tg else 0.0
            pts = round(float(imp['value']) * (1 - priced), 1)
            if pts > 0:
                out.append({'player': it.get('player'), 'pos': None, 'status': 'questionable', 'pts': pts,
                            'basis': 'our player value (points over a replacement player per game)'})
    return sorted(out, key=lambda x: -x['pts'])


def _line1(home_name, away_name, margin):
    """'Duke −0.8' (home margin to one decimal, favorite named)."""
    m = round(abs(margin), 1)
    return f'{home_name if margin >= 0 else away_name} PK' if m == 0 else f'{home_name if margin >= 0 else away_name} −{m:.1f}'


def if_out_game(sport, gid, home, away, ours, wire_items=None):
    """if_out for both teams, each with the line we'd have if he sits ('line_if_out', home margin)."""
    rows = []
    for team, sign in ((home, -1), (away, 1)):
        for x in if_out(sport, gid, team, wire_items):
            rows.append({**x, 'team': team, 'line_if_out': None if ours is None else round(ours + sign * x['pts'], 1)})
    return rows


NFL_RECENT = {}     # team -> nfl_recent() list, set by nfl_dashboard for this build


def nfl_recent(full, season, n=3):
    """
    Who played in each team's last n games, against who is healthy now (Dylan, 2026-11-30: our ratings come from
    results, so a game played without a starter moves the rating as if the team were whole; research only, the line
    is not changed). Per team, newest first:
      {'week', 'date', 'opponent', 'home', 'result' ('L 10-35'), 'qb' (most QB snaps), 'missing_starters':
       [{'player', 'pos', 'status_now'}] (regular starters with no snaps that game), 'rating_change' (our rating, last
       snapshot before the game -> first after, when both exist)}
    Regular starter: 60%+ of offense or defense snaps in at least half of his games for the team, 4+ games, and he
    played for the team in one of the 3 weeks before. status_now: his line on this week's official report, else
    'not on this week's injury report'.
    """
    try:
        import injury_wire
        snaps = injury_wire._nfl_snaps(season)
    except Exception:
        return {}
    if snaps is None or snaps.empty:
        return {}
    s = snaps.copy()
    s['share'] = s[['offense_pct', 'defense_pct']].max(axis=1)
    report = (_nfl_inj()[0] or {}).get('teams') or {}
    if 'nfl' not in _RHIST:
        rating_change('nfl', '_')        # loads the history
    hist = _RHIST.get('nfl')
    done = full[full['home_score'].notna() & (full.get('game_type', 'REG') == 'REG')] if 'home_score' in full else full.iloc[0:0]
    out = {}
    for team in sorted(set(done['home_team']) | set(done['away_team'])):
        ts = s[s['team'] == team]
        if ts.empty:
            continue
        g = ts.groupby('player').agg(games=('week', 'nunique'), starts=('share', lambda x: int((x >= 0.6).sum())),
                                     pos=('position', 'last'))
        regulars = g[(g['games'] >= 4) & (g['starts'] * 2 >= g['games'])]
        items = [it.get('text', '') for it in ((report.get(team) or {}).get('items') or [])]
        games = done[(done['home_team'] == team) | (done['away_team'] == team)].sort_values('week').tail(n)
        rows = []
        for gm in games.itertuples():
            home = gm.home_team == team
            us, them = (gm.home_score, gm.away_score) if home else (gm.away_score, gm.home_score)
            wk = ts[ts['week'] == gm.week]
            played = set(wk['player'])
            before = set(ts[(ts['week'] < gm.week) & (ts['week'] >= gm.week - 3)]['player'])
            qbs = wk[wk['position'] == 'QB'].sort_values('offense_snaps', ascending=False)
            miss = []
            for p, r in regulars.iterrows():
                if p in played or p not in before:
                    continue
                st = next((t for t in items if p in t), "not on this week's injury report")
                miss.append({'player': p, 'pos': r['pos'], 'status_now': st, '_qb': r['pos'] != 'QB'})
            miss = [{k: v for k, v in m.items() if k != '_qb'} for m in sorted(miss, key=lambda m: m['_qb'])][:5]
            rc = None
            if hist is not None:
                th = hist[hist['team'] == team]
                b, a = th[th['date'] < str(gm.gameday)], th[th['date'] > str(gm.gameday)]
                if len(b) and len(a):
                    rc = round(float(a.iloc[0]['rating']) - float(b.iloc[-1]['rating']), 1)
            rows.append({'week': int(gm.week), 'date': str(gm.gameday), 'opponent': gm.away_team if home else gm.home_team,
                         'home': bool(home), 'result': f"{'W' if us > them else 'L' if us < them else 'T'} {int(us)}-{int(them)}",
                         'qb': qbs.iloc[0]['player'] if len(qbs) else None, 'missing_starters': miss,
                         'rating_change': rc})
        out[team] = rows[::-1]
    return out


CBB_RECENT = {}     # team -> cbb_recent() list, set by cbb_dashboard for this build


def _game_rating_change(sport, team, date):
    """Our rating, last snapshot before `date` -> first snapshot after it (points), or None."""
    if sport not in _RHIST:
        rating_change(sport, '_')        # loads the history
    h = _RHIST.get(sport)
    if h is None:
        return None
    th = h[h['team'] == str(team)]
    b, a = th[th['date'] < str(date)], th[th['date'] > str(date)]
    return round(float(a.iloc[0]['rating']) - float(b.iloc[-1]['rating']), 1) if len(b) and len(a) else None


def _cbb_player_games(season, days=12, max_age_h=6):
    """
    Who played in every D1 game over the last `days` days (collegebasketballdata /games/players), cached in
    cbbv_playergames_{season}.csv: date, game_id, team, opponent, home, pts, player, minutes, starter. Incremental and
    light on the API (Dylan: mind the call limit): only the days since the cache's last date (minus one, for late box
    scores) are fetched, 3 days per call, and not more than every max_age_h hours.
    """
    import cbb_value_metrics as vm
    path = f'cbbv_playergames_{season}.csv'
    old = pd.read_csv(path, dtype={'date': str}) if os.path.exists(path) else pd.DataFrame()
    fresh = os.path.exists(path) and (datetime.now().timestamp() - os.path.getmtime(path)) / 3600 < max_age_h
    today = pd.Timestamp.now(tz='America/New_York').normalize().tz_localize(None)
    start = today - pd.Timedelta(days=days)
    if not fresh:
        if len(old):
            start = max(start, pd.Timestamp(old['date'].max()) - pd.Timedelta(days=1))
        rows, d = [], start
        while d <= today:
            e = min(d + pd.Timedelta(days=2), today)
            try:
                got = vm.cbbd_get('/games/players', {'season': season, 'startDateRange': d.strftime('%Y-%m-%d'),
                                                     'endDateRange': e.strftime('%Y-%m-%d')}) or []
            except Exception as ex:
                print(f'  ! player game stats unavailable: {ex}')
                got = []
            for tg in got:
                for p in tg.get('players') or []:
                    sd = pd.Timestamp(tg.get('startDate'))
                    sd = sd.tz_convert('America/New_York') if sd.tzinfo else sd
                    rows.append({'date': sd.strftime('%Y-%m-%d'), 'game_id': tg.get('gameId'),
                                 'team': tg.get('team'), 'opponent': tg.get('opponent'), 'home': bool(tg.get('isHome')),
                                 'player': p.get('name'), 'minutes': p.get('minutes') or 0, 'starter': bool(p.get('starter'))})
            d = e + pd.Timedelta(days=1)
        new = pd.DataFrame(rows)
        if len(new):
            keep = old[~old['game_id'].isin(new['game_id'])] if len(old) else old
            old = pd.concat([keep, new], ignore_index=True)
            old = old[old['date'] >= (today - pd.Timedelta(days=days + 7)).strftime('%Y-%m-%d')]
            old.to_csv(path, index=False)
        elif os.path.exists(path):
            os.utime(path)               # nothing new: don't ask again for max_age_h hours
    return old


def cbb_recent(teams, wire_items=None, n=3, min_mpg=20.0):
    """
    CBB version of nfl_recent (Dylan, 2026-11-30; research only): per team, its last n games, newest first:
      {'date', 'opponent', 'home', 'result', 'missing_regulars': [{'player', 'mpg', 'value', 'status_now'}],
       'rating_change'}
    Regular: averages min_mpg+ minutes this season. Missing: a regular with no minutes in that game. value: points per
    game the team loses without him (cbb_players, an estimate). status_now: his Injury Wire item, else
    'not on the Injury Wire'.
    """
    try:
        import cbb_value_metrics as vm
        import cbb_players as cp
        pg = _cbb_player_games(vm.SEASON)
        vals = cp.player_values()
    except Exception as ex:
        print(f'  ! recent lineups unavailable: {ex}')
        return {}
    if pg is None or pg.empty:
        return {}
    try:
        box = pd.read_csv(f'cbbv_box2_{vm.SEASON}.csv', usecols=['game_id', 'team', 'pts', 'opp_pts'])
        score = {(r.game_id, r.team): (int(r.pts), int(r.opp_pts)) for r in box.itertuples()}
    except (OSError, ValueError):
        score = {}
    out = {}
    for team in teams:
        tg = pg[pg['team'] == team]
        if tg.empty:
            continue
        regs = vals[(vals['team'] == team) & (vals['mpg'] >= min_mpg)]
        items = (wire_items or {}).get(team) or []
        games = tg.drop_duplicates('game_id').sort_values('date').tail(n)
        rows = []
        for gm in games.itertuples():
            played = set(cp._norm(p) for p in tg[(tg['game_id'] == gm.game_id) & (tg['minutes'] > 0)]['player'])
            miss = []
            for r in regs.sort_values('value', ascending=False).itertuples():
                if r.key in played:
                    continue
                it = next((i for i in items if cp._norm(i.get('player', '')) == r.key or r.name in i.get('text', '')), None)
                miss.append({'player': r.name, 'mpg': float(r.mpg), 'value': float(r.value),
                             'status_now': it.get('text') if it else 'not on the Injury Wire'})
            sc = score.get((gm.game_id, team))
            rows.append({'date': gm.date, 'opponent': gm.opponent, 'home': bool(gm.home),
                         'result': f"{'W' if sc[0] > sc[1] else 'L'} {sc[0]}-{sc[1]}" if sc else None,
                         'missing_regulars': miss[:4], 'rating_change': _game_rating_change('cbb', team, gm.date)})
        out[team] = rows[::-1]
    return out


CFB_RECENT = {}     # team -> cfb_recent() list, set by cfb_p4_dashboard for this build
_CFB_STAT = {('passing', 'C/ATT'): 'att', ('rushing', 'CAR'): 'car', ('receiving', 'REC'): 'rec', ('defensive', 'TOT'): 'tkl'}


CFB_POST = 100      # bowls are CFBD postseason 'week' 1, kept as week 101 in the player cache


def _cfb_player_games(season, through_week, max_age_h=12, post=False):
    """
    Per-game player usage for every game this season (CFBD /games/players, one call per week; Dylan: mind the call
    limit), cached in cfbv_playergames_{season}.csv: week, game_id, team, athlete, name, att, car, rec, tkl.
    Past weeks never change, so only missing weeks are fetched, plus the latest week again once the cache is
    max_age_h old (late stat corrections). post: bowls have been played, so fetch them too (one 'week' that keeps growing,
    so it is the one refetched; the last regular week goes with it, or Army-Navy could be missed).
    """
    import cfb_value_metrics as vm
    path = f'cfbv_playergames_{season}.csv'
    old = pd.read_csv(path, dtype={'athlete': str}) if os.path.exists(path) else pd.DataFrame(columns=['week'])
    have = set(old['week'].astype(int)) if len(old) else set()
    stale = os.path.exists(path) and (datetime.now().timestamp() - os.path.getmtime(path)) / 3600 >= max_age_h
    want = [w for w in range(1, int(through_week) + 1) if w not in have] + ([max(have)] if have and stale else [])
    if post:
        want += ([CFB_POST + 1] if CFB_POST + 1 not in have else []) + ([max(w for w in have if w < CFB_POST)] if stale and any(w < CFB_POST for w in have) else [])
    fetched = []
    for w in sorted(set(want)):
        got = vm.cfbd_get('/games/players', {'year': season, 'week': w % CFB_POST,
                                             'seasonType': 'postseason' if w > CFB_POST else 'regular'}) or []
        stats = {}
        for g in got:
            for t in g.get('teams') or []:
                for c in t.get('categories') or []:
                    for ty in c.get('types') or []:
                        col = _CFB_STAT.get((c.get('name'), ty.get('name')))
                        for a in ty.get('athletes') or []:
                            k = (g.get('id'), t.get('team'), str(a.get('id')))
                            row = stats.setdefault(k, {'week': w, 'game_id': g.get('id'), 'team': t.get('team'),
                                                       'athlete': str(a.get('id')), 'name': a.get('name'),
                                                       'att': 0, 'car': 0, 'rec': 0, 'tkl': 0})
                            if col:
                                v = str(a.get('stat') or '0')
                                v = v.split('/')[-1] if col == 'att' else v
                                try:
                                    row[col] = float(v)
                                except ValueError:
                                    pass
        if stats:
            fetched.append(pd.DataFrame(list(stats.values())))
    if fetched:
        new = pd.concat(fetched, ignore_index=True)
        keep = old[~old['week'].isin(new['week'].unique())] if len(old) else old
        old = pd.concat([keep, new], ignore_index=True)
        old.to_csv(path, index=False)
    elif os.path.exists(path) and stale:
        os.utime(path)
    return old


def cfb_recent(teams, wire_items=None, n=3):
    """
    CFB version of nfl_recent (Dylan, 2026-11-30; research only). College football has no snap counts, so who played
    comes from stat lines: per team, its last n games, newest first:
      {'week', 'date', 'opponent', 'home', 'result', 'qb' (most pass attempts), 'missing_regulars':
       [{'player', 'role', 'status_now'}], 'rating_change'}
    Regulars (this season, in at least half the team's games): the main QB (most attempts), the main runner (8+
    carries a game), the top 2 receivers (2.5+ catches a game) and the top 3 tacklers (4+ a game). Missing = no stat
    line that game, which usually means he didn't play (verify: a receiver can play without a catch).
    """
    try:
        import cfb_value_metrics as vm
        g = pd.read_csv(f'cfbv_v2games_{vm.YEAR}.csv')
        g = g[g['homePoints'].notna()]
        reg = g[g['season_type'] == 'regular']
        pg = _cfb_player_games(vm.YEAR, int(reg['week'].max()), post=len(reg) < len(g))
    except Exception as ex:
        print(f'  ! recent lineups unavailable: {ex}')
        return {}
    if pg is None or pg.empty:
        return {}
    out = {}
    for team in teams:
        tp = pg[pg['team'] == team]
        tg = g[(g['homeTeam'] == team) | (g['awayTeam'] == team)].sort_values('startDate')
        if tp.empty or tg.empty:
            continue
        ng = tp['game_id'].nunique()
        s = tp.groupby('athlete').agg(name=('name', 'last'), games=('game_id', 'nunique'),
                                      att=('att', 'sum'), car=('car', 'sum'), rec=('rec', 'sum'), tkl=('tkl', 'sum'))
        s = s[s['games'] * 2 >= ng]
        regs = {}
        for col, role, k, per in (('att', 'QB', 1, 5), ('car', 'RB', 1, 8), ('rec', 'WR/TE', 2, 2.5), ('tkl', 'Defense', 3, 4)):
            top = s[s[col] / ng >= per].sort_values(col, ascending=False).head(k)
            for a, r in top.iterrows():
                regs.setdefault(a, (r['name'], role))
        items = (wire_items or {}).get(team) or []
        rows = []
        for gm in tg.tail(n).itertuples():
            home = gm.homeTeam == team
            us, them = (gm.homePoints, gm.awayPoints) if home else (gm.awayPoints, gm.homePoints)
            here = tp[tp['game_id'] == gm.id]
            played = set(here['athlete'])
            qb = here.sort_values('att', ascending=False)
            miss = [{'player': nm, 'role': role,
                     'status_now': next((i.get('text') for i in items if nm in (i.get('text') or '')), 'not on the Injury Wire')}
                    for a, (nm, role) in regs.items() if a not in played]
            date = str(pd.Timestamp(gm.startDate).tz_convert('America/New_York').date())
            rows.append({'week': int(gm.week) if gm.season_type == 'regular' else 'bowl', 'date': date, 'opponent': gm.awayTeam if home else gm.homeTeam,
                         'home': bool(home), 'result': f"{'W' if us > them else 'L' if us < them else 'T'} {int(us)}-{int(them)}",
                         'qb': qb.iloc[0]['name'] if len(qb) and qb.iloc[0]['att'] > 0 else None,
                         'missing_regulars': miss, 'rating_change': _game_rating_change('cfb', team, date)})
        out[team] = rows[::-1]
    return out


def cfb_qbs(teams):
    """
    Who throws for each college team, from stat lines (colleges don't publish starters): {team: {'last': QB with the most
    passes last game, 'date': that game's date, 'main': QB who led the most games, 'games', 'led': {name: games led}}}.
    Uses the player file cfb_recent() keeps, so it adds no CFBD calls.
    """
    try:
        import cfb_value_metrics as vm
        p = pd.read_csv(f'cfbv_playergames_{vm.YEAR}.csv', dtype={'athlete': str})
        g = pd.read_csv(f'cfbv_v2games_{vm.YEAR}.csv').drop_duplicates('id').set_index('id')['startDate']
    except (OSError, ValueError, KeyError) as e:
        print(f'  ! CFB quarterback row unavailable: {type(e).__name__}')
        return {}
    p = p[p['team'].isin(list(teams)) & (p['att'] > 0)].copy()
    p['when'] = pd.to_datetime(p['game_id'].map(g), utc=True)
    p = p.dropna(subset=['when']).sort_values(['when', 'att'], ascending=[True, False]).drop_duplicates(['team', 'game_id'])
    out = {}
    for t, x in p.groupby('team'):
        led = x['athlete'].value_counts()
        names = dict(zip(x['athlete'], x['name']))                  # latest spelling
        last = x.iloc[-1]
        tied = set(led[led == led.max()].index)                      # a tie goes to the more recent one
        main = next(a for a in x['athlete'].iloc[::-1] if a in tied)
        out[t] = {'last': names[last['athlete']], 'date': str(last['when'].tz_convert('America/New_York').date()),
                  'main': names[main], 'games': len(x), 'led': {names[a]: int(n) for a, n in led.items()}}
    return out


def _compact_recent(rows):
    """recent_games for the research file, kept small (Dylan, 2026-11-30: mind usage): each game lists who was missing
    by name only, and each missing player's status and value appear once per team in 'missing_now'."""
    games, now = [], {}
    for r in rows:
        miss = r.get('missing_starters') or r.get('missing_regulars') or []
        x = {k: v for k, v in r.items() if k not in ('missing_starters', 'missing_regulars', 'home') and v not in (None, [])}
        x['where'] = 'home' if r.get('home') else 'away'
        if miss:
            x['missing'] = [m['player'] for m in miss]
            for m in miss:
                now.setdefault(m['player'], {k: v for k, v in m.items() if k != 'player'})
        games.append(x)
    return {'games': games, 'missing_now': now} if now else {'games': games}


_RHIST = {}


def rating_change(sport, team, days=7, min_change=0.5):
    """
    How far our rating of a team moved over about the last week, from ratings_history_{sport}.csv:
    {'from_date', 'from', 'to_date', 'to', 'change'} in points, or None when it moved less than min_change.
    Compared only within the current rating method (extras.RATING_RESET), so the start date can be under a week back.
    """
    if sport not in _RHIST:
        try:
            h = pd.read_csv(f'ratings_history_{sport}.csv', dtype={'team': str, 'date': str})
            import extras        # lazy: extras imports this module's neighbours
            since = extras.RATING_RESET.get(sport)
            _RHIST[sport] = h[h['date'] >= since] if since else h
        except (OSError, ValueError, ImportError):
            _RHIST[sport] = None
    h = _RHIST[sport]
    if h is None:
        return None
    t = h[h['team'] == str(team)].sort_values('date')
    if len(t) < 2:
        return None
    end = t.iloc[-1]
    cutoff = (pd.Timestamp(end['date']) - pd.Timedelta(days=days)).strftime('%Y-%m-%d')
    before = t[t['date'] <= cutoff]
    start = before.iloc[-1] if len(before) else t.iloc[0]
    d = float(end['rating']) - float(start['rating'])
    if abs(d) < min_change:
        return None
    return {'from_date': start['date'], 'from': round(float(start['rating']), 1), 'to_date': end['date'],
            'to': round(float(end['rating']), 1), 'change': round(d, 1)}


def write_candidates(sport, games, wire_path=None, wire=None, sharp=None, lineless=False):
    """
    games: [{gid, kick, home, away, home_name, away_name, ours, market, opened, sources: {name: home margin}, weather}]
    (home/away = the keys used in projections and the Injury Wire; *_name = display names).
    sharp: odds_api.sharp_lines output ({frozenset((home, away)): ...}), for the Pinnacle line-move facts.
    lineless: keep games with no market line too (CFB bowls: their opt-out news is due either way; Rating watch only).
    """
    if wire is None:          # wire: {team: [items]} already in memory (CBB passes it with player values attached)
        try:
            wire = json.load(open(wire_path or f'injury_wire_{sport}.json', encoding='utf-8')).get('teams', {})
        except (OSError, ValueError):
            wire = {}
    out = []
    for g in games:
        o, m = g.get('ours'), g.get('market')
        no_line = m is None or m != m
        if o is None or o != o or (no_line and sport not in LEAN and not lineless):
            continue
        if no_line:                 # NBA / NHL: every game is researched, line or not
            m = o
        gap = o - m
        flag = abs(gap) >= GAP_MIN[sport]
        if not flag and sport not in WATCH_ALL:
            continue
        rec = {k: g.get(k) for k in ('gid', 'home', 'away', 'home_name', 'away_name', 'weather')}
        if g.get('power'):          # CBB Power 4 / Big East game: gap_todo.power_missed makes sure it gets looked at
            rec['power'] = True
        rec.update({'kick': pd.Timestamp(g['kick']).isoformat(), 'ours': _r(sport, o), 'market': m,
                    'opened': g.get('opened'), 'gap': _r(sport, gap), 'gap_flag': bool(flag),
                    'we_like': g['home_name'] if gap > 0 else g['away_name'],
                    'ours_text': g.get('ours_text') or _line(g, o), 'market_text': g.get('market_text') or _line(g, m),
                    'unit': _u(sport),
                    'sources': {k: _r(sport, v) for k, v in (g.get('sources') or {}).items() if v == v},
                    'injury_wire': {t: [_inj_text(i) for i in wire.get(t, [])] for t in (g['home'], g['away'])},
                    'history': {g['home_name']: history(sport, g['home'], gap), g['away_name']: history(sport, g['away'], -gap)}})
        recent = {'nfl': NFL_RECENT, 'cbb': CBB_RECENT, 'cfb': CFB_RECENT}.get(sport)
        if recent:      # who played in the last games vs who is healthy now (research only)
            rec['recent_games'] = {nm: _compact_recent(recent.get(t) or [])
                                   for t, nm in ((g['home'], g['home_name']), (g['away'], g['away_name']))}
        if no_line:
            rec.update(market=None, gap=None, market_text=None)
            if sport not in LEAN:   # no gap, so no side and no swing to explain
                rec.update(we_like=None, history={})
        if sport in LEAN:
            rec.pop('we_like')      # a gap here is something to explain, never a side
            rec['what_changed'] = {nm: {k: v for k, v in _pf(sport, t).items() if (flag or k != 'recent_games') and (k != 'played_yesterday' or _today_game(g['gid']))}
                                   for t, nm in ((g['home'], g['home_name']), (g['away'], g['away_name']))}
        rc = {nm: rating_change(sport, t) for t, nm in ((g['home'], g['home_name']), (g['away'], g['away_name']))}
        rc = {nm: v for nm, v in rc.items() if v}
        if rc:      # so a note can say 'our Chargers rating fell 2.2 pts after the 35-10 loss' (Dylan, 2026-11-30)
            rec['rating_change'] = rc
        # injuries in points (Dylan, 2026-11-30): what the out / doubtful players are worth, and the gap left once our
        # line counts them (CBB / NBA player values; an NFL backup QB at our proposed adjustment, which is NOT in our line)
        ip = {t: injury_points(sport, g['gid'], t, wire) for t in (g['home'], g['away'])}
        pts = {t: v[0] for t, v in ip.items()}
        if any(pts.values()):
            rec['injury_pts'] = {g['home_name']: pts[g['home']], g['away_name']: pts[g['away']]}
            rec['injured_counted'] = {g['home_name']: ip[g['home']][1], g['away_name']: ip[g['away']][1]}
            rec['gap_after_injuries'] = _r(sport, gap - pts[g['home']] + pts[g['away']])
        if sport in LEAN and any(lineup_net(sport, g['gid'], t) for t in (g['home'], g['away'])):      # absences and returns
            rec['gap_after_injuries'] = _r(sport, gap - lineup_net(sport, g['gid'], g['home']) + lineup_net(sport, g['gid'], g['away']))
        if g.get('qb'):      # NFL: who our line assumes at QB (2026-11-30: a note missed that our SF -4 had Mac Jones in it)
            q = {}
            for t, nm in ((g['home'], g['home_name']), (g['away'], g['away_name'])):
                x = g['qb'].get(t) or {}
                q[nm] = {'starter': (f"the new starter per the Injury Wire ({x.get('name')} started last game)"
                                     if x.get('why') == 'wire' else x.get('name')),
                         'regular': x.get('regular'), 'backup': bool(x.get('backup')),
                         'proposed_adjustment': x.get('points') if x.get('backup') else 0.0,
                         'in_our_line': False}       # since 2026-11-30 our line is rated with the regular QB
            rec['qb'] = q
        io = if_out_game(sport, g['gid'], g['home'], g['away'], o, wire)
        if io:
            rec['if_out'] = io
        pf = pinnacle_facts((sharp or {}).get(frozenset((g['home'], g['away']))), o)
        if pf:
            rec['pinnacle'] = pf
        out.append(rec)
    teams = sorted({t for r in out if r['gap_flag'] or sport in WATCH_ALL for t in (r['home'], r['away'])})
    swings = sorted({(r['gid'], side) for r in out for side, name in (('home', r['home_name']), ('away', r['away_name']))
                     if abs(((r['history'] or {}).get(name) or {}).get('swing') or 0) >= SWING[sport]})
    with open(f'gap_candidates_{sport}.json', 'w', encoding='utf-8') as f:
        extra = {}
        if sport == 'nfl':        # measured value of a missing starter by position (nfl_player_values.json)
            try:
                extra['player_values'] = json.load(open('nfl_player_values.json', encoding='utf-8'))
            except (OSError, ValueError):
                pass
        if sport in LEAN:         # fact-check here: the licensed score feeds exist only in the build (note_audit.py)
            try:
                import note_audit
                extra['audit'] = note_audit.audit(sport, datetime.now(timezone.utc))
                print(f"  Research notes fact-check: {len(extra['audit'])} flagged")
            except Exception as e:
                print(f'  ! {sport.upper()} note fact-check failed: {type(e).__name__} {e}')
        json.dump({'sport': sport, 'generated': datetime.now(timezone.utc).isoformat(timespec='seconds'), **extra,
                   'gap_min': GAP_MIN[sport], 'swing_min': SWING[sport], 'watch_teams': teams,
                   'swings_to_explain': [{'gid': g, 'team': next(r[side] for r in out if r['gid'] == g)} for g, side in swings],
                   'games': out}, f, ensure_ascii=False, indent=1, default=str)
    return out


def _line(g, margin):
    team = g['home_name'] if margin >= 0 else g['away_name']
    m = round(abs(margin) * 2) / 2
    return f'{team} PK' if m == 0 else f'{team} −{m:g}'


_NOTES = {}


# 'Explained' means little is left (Dylan, 2026-12-06 audit: North Texas @ UTSA was 'explained' with ~2 of 5.7 pts
# unaccounted for). A note marked explained whose gap_left is above this shows as 'partly' everywhere: card, Full
# details, and the strategy hold. Point sports and NHL (in goals).
EXPLAINED_MAX = {'nfl': 1.0, 'cfb': 1.0, 'cbb': 1.0, 'nba': 1.0, 'nhl': 0.1}


def _left(n):
    num = n.get('numbers')
    try:
        return float(num.get('gap_left')) if isinstance(num, dict) and num.get('gap_left') is not None else None
    except (TypeError, ValueError):
        return None


def notes(sport):
    if sport not in _NOTES:
        try:
            _NOTES[sport] = json.load(open(f'gap_notes_{sport}.json', encoding='utf-8'))
        except (OSError, ValueError):
            _NOTES[sport] = {}
        cap = EXPLAINED_MAX.get(sport)
        for n in (_NOTES[sport].get('games') or {}).values():
            if cap is not None and isinstance(n, dict) and n.get('verdict') == 'explained' and (_left(n) or 0) > cap:
                n['verdict'] = 'partly'
    return _NOTES[sport]


def game_note(sport, gid):
    """This game's note, or {} when there is none or it is out of date (note_fresh.py)."""
    n = (notes(sport).get('games') or {}).get(str(gid)) or {}
    return n if note_fresh.fresh(sport, gid, n.get('checked')) else {}


def team_note(sport, gid, key, name=None):
    """A team's note for this game, or {} when it was written for an earlier game (note_fresh.py; NBA / NHL: another gid)."""
    t = notes(sport).get('teams') or {}
    x = t.get(key) or t.get(name) or {}
    ok = bool(_tonight(sport, gid, key, name)) if sport in LEAN else note_fresh.fresh(sport, gid, x.get('checked'), key)
    return x if ok else {}


def verdict(sport, gid):
    return game_note(sport, gid).get('verdict')


_LEFT = re.compile(r'(\d+(?:\.\d+)?\s*(?:pts?|points?))\s+left\b(?!\s+over)')


# A clause that restates a line (Dylan, 2026-12-06: 'drop the line from notes'; the card shows our line, the market and
# the edge live right above, and a note's copy goes stale): 'The market has the Bills −8.5', 'our line has about −4',
# 'Our line matches the market's 49ers −6.5', 'the market by 5.5', 'line rose from −4.5 to −6.5'.
_LINE_NUM = re.compile(r"(?:(?<![\w-])[−-]\s?\d|\bby \d|pick'?em|\b\d+\.5\b|\bfrom \d|\d%)", re.I)
_LINE_WHO = re.compile(r"\b(?:the market|market's|our (?:line|model|number)|line (?:rose|fell|moved))\b", re.I)
_GAP_SIZE = [(re.compile(r"\bthe \d*\.?\d+[- ]goals? gap", re.I), 'the gap'),
             (re.compile(r"(\d) of (?:the|our) \d+(?:\.\d+)? pts\b", re.I), r'\1 pts'),      # 'covers 2.5 of the 3.4 pts'
             (re.compile(r"\s+of (?:the|our) \d+(?:\.\d+)?[- ]pts?(?: gap)?", re.I), ''),        # '~5 pts of the 6.9-pt gap'
             (re.compile(r"\s+(?:of )?the \d+(?:\.\d+)?[- ]pts? gap(?= (?:are|is|unaccounted)\b)", re.I), ''),
             (re.compile(r"\bthe \d+(?:\.\d+)?[- ]pts? gap", re.I), 'the gap')]                  # 'covers the 2.7-pt gap'


def strip_lines(why):
    """The `why` without clauses that restate our line, the market's or the gap's size ('' if nothing else is left).
    Clauses end at '.', ';' or ':' followed by a space, so decimals like 2.5 never split one."""
    parts = re.split(r'(?<=[.;:])\s+', (why or '').strip())
    keep = [c for c in parts if not (_LINE_WHO.search(c) and _LINE_NUM.search(c))]
    out = ' '.join(keep)
    for rx, rep in _GAP_SIZE:
        out = rx.sub(rep, out)
    out = re.sub(r'\s{2,}', ' ', out).strip(' ;,:')
    if out and out[-1] not in '.!?':
        out += '.'
    return (out[:1].upper() + out[1:]) if out else ''


def reword(why):
    """'~1.5 pts left' -> '~1.5 pts unaccounted for' (Dylan, 2026-11-30), so notes written before the wording change read
    the same as new ones; and no restated lines (2026-12-06)."""
    return plain(strip_lines(_LEFT.sub(r'\1 unaccounted for', why or '')))


# Plain English (Dylan, 2026-12-07: 'something that anyone can easily decipher ... spoon-feeding the user'). Notes are
# cleaned up as they are shown, so old ones read like new ones; the notes files themselves are not changed.
_POS = {'LT': 'left tackle', 'RT': 'right tackle', 'LG': 'left guard', 'RG': 'right guard',
        'OL': 'offensive lineman', 'DL': 'defensive lineman', 'DT': 'defensive tackle', 'DE': 'defensive end',
        'LB': 'linebacker', 'OLB': 'outside linebacker', 'CB': 'cornerback', 'TE': 'tight end', 'WR': 'receiver',
        'RB': 'running back', 'OC': 'offensive coordinator', 'DC': 'defensive coordinator', 'IR': 'injured reserve', 'TDs': 'touchdowns',
        'CBs': 'cornerbacks', 'LBs': 'linebackers', 'WRs': 'receivers', 'RBs': 'running backs', 'TEs': 'tight ends', 'DTs': 'defensive tackles'}      # not OT: overtime
_ONE = {'C': 'center', 'G': 'guard', 'S': 'safety'}      # only right before a name: 'C Shelton'
_POS_RX = re.compile(r'(?<![\w.&-])(?:(' + '|'.join(_POS) + r')(?![\w&-])|([CGS])(?= [A-Z][A-Za-z.]))')
_NUM = r'(?:about |roughly |~|≈)?\s*(\d+(?:\.\d+)?)\s*(pts?|points?|goals?)'
_OPEN = re.compile(r'(?:^|([;,.:]?)\s+)(?:small, )?(?:so |and )?' + _NUM + r'(?: of (?:the|our) (?:gap|difference))? (?:are |is )?(?:still )?unaccounted for(?=[.;,]|$)', re.I)


def plain(text):
    """Position codes and shorthand spelled out; '~2.5 pts unaccounted for' -> 'About 2.5 points are still unexplained'."""
    t = ' '.join(str(text or '').split())
    def left(m):
        one, mid = float(m.group(2)) == 1, m.group(1) == ',' and 'so ' not in m.group(0).lower()
        u = 'goal' if m.group(3).lower().startswith('goal') else 'point'
        return f"{',' if mid else '.' if m.start() else ''} {'about' if mid else 'About'} {m.group(2)} {u}{' is' if one else 's are'} still unexplained"
    t = _OPEN.sub(left, t).strip()
    t = re.sub(r'[;,]? (?:so )?little is unaccounted for', '. That explains most of the difference', t)
    t = re.sub(r'; that covers the (?:gap|difference)', '. That explains the difference', t)
    t = re.sub(r'\bunaccounted for\b', 'unexplained', t)
    t = re.sub(r'(\d)[- ]pts?\b(?=\s+(?:gap|difference|swing|lead))', r'\1-point', t)
    t = re.sub(r'(?<![\d.])1 pt\b', '1 point', t)
    t = re.sub(r'(\d)\s*pts?\b', r'\1 points', t)
    t = re.sub(r'[~≈]\s*(?=\d)', 'about ', t)
    t = re.sub(r'\bthe gap\b', 'the difference', t)
    t = _POS_RX.sub(lambda m: (lambda w: w[0].upper() + w[1:] if m.start() == 0 or t[:m.start()].rstrip()[-1:] in '.!?' else w)(_POS.get(m.group(1)) or _ONE[m.group(2)]), t)
    return re.sub(r'\.{2,}', '.', t)


# When the Research Assistant looks at a game (Dylan, 2026-12-07: 'make a note of when research will be provided'). Times
# are when the notes are on the page, about 10-20 minutes after each cloud run starts; keep in step with the runs' schedule
# (claude.ai/code/routines). Keys: weekday -> (hour, minute) ET.
_EVERY = lambda *t: {d: list(t) for d in range(7)}
RUNS = {'nfl': {**_EVERY((10, 45)), **{d: [(10, 45), (17, 45)] for d in (0, 2, 3, 4)}, 6: [(10, 45), (12, 30)]},
        'cfb': _EVERY((9, 45)), 'cbb': _EVERY((12, 0), (17, 0))}
CFB_SKIP = (7, 9, 11, 13)       # days of the month with no CFB run
ET = 'America/New_York'


def _clock(t, now):
    n = (t.normalize() - now.normalize()).days
    day = ('today' if n == 0 else 'tomorrow' if n == 1 else 'yesterday' if n == -1 else t.strftime('%A') if -6 < n < 6
           else t.strftime('%a %b %d').replace(' 0', ' '))
    return day, t.strftime('%I:%M %p').lstrip('0').replace(':00 ', ' ')


def next_run(sport, kick, now, start=None):
    """'today about 5:45 PM ET': the first check on the page before kickoff and after `start`, or ''."""
    if sport in LEAN:       # game day: from 2 PM, or 5 hours before an earlier game; runs are up to 2 hours apart
        lo = min(kick.normalize() + pd.Timedelta(hours=14.5), kick - pd.Timedelta(hours=4.75)).ceil('30min')
        lo = max(lo, kick.normalize() + pd.Timedelta(hours=7.5))
        hi = min(lo + pd.Timedelta(hours=2), kick)
        if hi <= now:
            return 'any time now, before the game starts'
        (day, a), (_, b) = _clock(lo, now), _clock(hi, now)
        return f'{day} between {a[:-3] if a[-2:] == b[-2:] else a} and {b} ET'
    start = max(now, start) if start is not None else now
    for i in range(0, 45):
        d = start.normalize() + pd.DateOffset(days=i)
        if d > kick:
            return ''
        if sport == 'cfb' and d.day in CFB_SKIP:
            continue
        for h, m in RUNS.get(sport, {}).get(d.weekday(), []):
            t = d + pd.DateOffset(hours=h, minutes=m)
            if start < t < kick:
                return '{} about {} ET'.format(*_clock(t, now))
    return ''


def check_text(sport, gid, kick, teams, start=None, has_line=True, power=False):
    """
    (waiting?, text) for an upcoming game: (True, 'Research Assistant notes arrive today between 2:30 and 4:30 PM ET.') or
    (False, 'Updated today 10:36 AM ET: no big news. Next update today about 5:45 PM ET.'); text is '' with nothing to say.
    power: a CBB Power 4 / Big East game, which the catch-up run picks up when the scheduled runs miss it. teams: (key, name) pairs. start: research doesn't begin before this (a bowl: 7 days out).
    """
    now = pd.Timestamp.now(tz=ET)
    kick = pd.Timestamp(kick) if kick is not None else pd.NaT
    if sport not in RUNS and sport not in LEAN or pd.isna(kick):
        return False, ''
    kick = kick.tz_localize(ET) if kick.tzinfo is None else kick.tz_convert(ET)
    if kick <= now:
        return False, ''
    n = game_note(sport, gid)
    rows = [team_note(sport, gid, k, nm) for k, nm in teams]
    fresh = kick - pd.Timedelta(hours=40 if sport == 'cbb' else 24 * 7)      # an older check was for the team's last game
    stamps = []
    for x in [n] + rows:
        try:
            c = pd.Timestamp(x.get('checked'))
            c = c.tz_localize(ET) if c.tzinfo is None else c.tz_convert(ET)
            if not pd.isna(c) and c >= (fresh if start is None else start):
                stamps.append(min(c, now))
        except (ValueError, TypeError, AttributeError):
            continue
    t = notes(sport).get('teams') or {}
    if sport not in LEAN and not n.get('verdict') and not any(x.get('watch') for x in rows) and any(
            not x and (t.get(k) or t.get(nm) or {}).get('watch') for x, (k, nm) in zip(rows, teams)):
        stamps = []          # one team's news is hidden until its next check, so 'no big news' would be a guess
    if not has_line and sport not in LEAN and start is None:      # needs a line first: usually up by game day
        start = kick.normalize()
    ready = None if sport in LEAN else note_fresh.ready_at(sport, gid)      # both teams' previous games are over
    if ready is not None:
        ready = pd.Timestamp(ready).tz_convert(ET)
        start = ready if start is None else max(start, ready)
    if not stamps:
        nxt = next_run(sport, kick, now, start)
        if power and kick.hour < 13 and (has_line or kick.date() > now.date()):      # tips off before the day's first run
            nxt = {'today': 'this morning', 'tomorrow': 'tomorrow morning'}.get(_clock(kick, now)[0], f'{_clock(kick, now)[0]} morning') + ', before the game'
            if kick.date() == now.date() and kick - now < pd.Timedelta(hours=2):
                nxt = 'any time now, before the game starts'
        elif power and has_line and not nxt:
            nxt = 'any time now, before the game starts'
        nxt = nxt or ('' if has_line else 'once a betting line is posted')
        return True, f'Research Assistant notes {"should " if nxt.startswith("any") else ""}arrive {nxt}.' if nxt else ''
    watch = any(x.get('watch') for x in rows)
    more = watch or bool(n.get('verdict') or n.get('swings'))
    nxt = '' if sport in LEAN else next_run(sport, kick, now, start)
    nxt = nxt or ('in the last 2 hours before the game' if more and kick - now > pd.Timedelta(hours=2) else '')
    news = ('' if n.get('verdict') else ': team news is in Full details' if watch or sport in LEAN else ': no big news')
    return False, f"Updated {'{} {} ET'.format(*_clock(max(stamps), now))}{news}." + (f' Next update {nxt}.' if nxt else '')


VERDICT_LABEL = {'explained': 'Explained', 'partly': 'Partly', 'unexplained': 'Unexplained'}


NEW_PTS = 0.7             # a lineup change this big goes on the front of the card
_FEED_KNOWS = re.compile(r'\b(out|questionable|doubtful|game-time|missing no)\b', re.I)      # NBA: our injury feed decides these


def _tonight(sport, gid, key, name):
    """The team's researched news for this game (notes keyed by team code; the first run used names), or {}."""
    t = notes(sport).get('teams') or {}
    x = (t.get(key) or t.get(name) or {}).get('tonight') or {}
    return x if str(x.get('gid')) == str(gid) else {}


def _goalie_change(team, x):
    """'Binnington in goal (confirmed); Hofer has played most' when tonight's goalie isn't the team's most-used one."""
    g, who = (_pf('nhl', team).get('goalies') or [{}])[0].get('name'), str(x.get('goalie') or '').strip()
    last = lambda n: unicodedata.normalize('NFKD', n).encode('ascii', 'ignore').decode().lower().split()[-1]      # Meriläinen = Merilainen
    if not g or not who or last(g) == last(who):
        return ''
    return f"{who} is in goal ({x.get('goalie_status') or 'expected'}) instead of {g}, who has played most"


def not_in_line(sport, gid, names):
    """
    NBA / NHL card front, gap or no gap (Dylan, 2026-12-06: tell the reader what is changing in this game that our
    projection could be missing): 'Our line may not include: ...'. Whether something is new is decided from our data where
    we have it (the first run called a player out for 10 games 'new' and missed a goalie change): NBA absences, returns
    and questionable players from pro_facts; the NHL goalie against the most-used one, and a game yesterday. The
    researcher's 'new' adds what our feeds can't see. Information only: never a side. '' when nothing is new.
    """
    ids, out = str(gid).split('_'), []
    for t in ids[1:3] if sport in LEAN and len(ids) == 3 else []:
        name = names.get(t, t)
        x, f, bits = _tonight(sport, gid, t, name), _pf(sport, t), []
        for k, w in (('out', 'out, worth about {:g} points'), ('back', 'back, worth about {:g} points'), ('maybe', 'questionable, worth about {:g} points if he sits')):
            bits += [f"{p['player']} ({w.format(p['pts'])})" for p in f.get(k) or [] if p['pts'] >= NEW_PTS]
        if sport == 'nhl':
            bits += [b for b in (_goalie_change(t, x), 'second game in two nights' if f.get('played_yesterday') and _today_game(gid) else '') if b]
        new = str(x.get('new') or '').strip().rstrip('.')
        if new and not (sport == 'nba' and _FEED_KNOWS.search(new)):
            bits.append(new)
        if bits:
            out.append(f'{name}: {", ".join(bits)}')
    return plain(f'Our line may not include this news. {". ".join(out)}.') if out else ''


def no_notes(why):
    """Small line on an upcoming card that gets no research, so a blank is never a mystery (Dylan, 2026-12-07)."""
    return f'<div class="gwhen"><b>No Research Assistant notes for this game.</b> {theme.esc(why)}</div>'


def blurb(sport, gid, ours, market, completed=False, names={}, kick=None, teams=(), start=None, covers='', power=False):
    """
    The Research Assistant's one-line answer for the front of a pop-up game card (Dylan, 2026-11-30): verdict and why.
    Shown when the game has a researched note, or 'Not researched yet' when the gap is GAP_MIN+ and nothing is in yet.
    The full block (numbers, sources, last checked) stays in the card's Full details.
    kick + teams ((key, name) pairs): adds when the notes arrive (Dylan, 2026-12-07: say it explicitly), in the note's own box, or
    when they were updated, as a small line (.gwhen). start: see check_text. covers: a sentence on what the notes will cover.
    """
    if completed or ours is None or ours != ours:
        return ''
    n = game_note(sport, gid)
    waiting, when = check_text(sport, gid, kick, teams, start, market is not None and market == market, power) if teams else (False, '')
    soon = f'<b>{theme.esc(when)}</b> ' if when and waiting else ''
    when = f'<div class="gwhen"><b>Research Assistant:</b> {theme.esc(when)}</div>' if when and not waiting else ''
    v = n.get('verdict')
    why = ''
    for cand in (n.get('why'), n.get('summary'), *[r.get('text') for r in (n.get('reasons') or [])]):
        why = reword(cand) if cand else ''   # first sentence still standing once restated lines are stripped
        if why:
            break
    big = market is not None and market == market and abs(ours - market) >= GAP_MIN[sport]
    # no verdict badge on the card front (Dylan, 2026-11-30: 'Partly' means little to a new reader; the sentence says
    # it). The verdict stays in Full details, spelled out ('Partly explained').
    if not (v in VERDICT_LABEL and why):
        known = not_in_line(sport, gid, names)
        if not big:
            return (f'<div class="gra"><div class="grh">{theme.k("Research Assistant")}</div>{soon}{theme.esc(known)}</div>' if known else
                    f'<div class="gsoon">{soon}{theme.esc(covers)}</div>' if soon else '') + when
        why = ('Our line and the market are far apart here, and the notes will look into why.' if soon else
               'Not researched yet. Our line and the market are far apart here.') + (f' {known}' if known else '')
    return (f'<div class="gra"><div class="grh">{theme.k("Research Assistant")}</div>{soon}{theme.esc(why)}</div>' + when)


QB_SPORTS = {'nfl', 'cfb'}


def lean_hold(sport, gid, home, away, home_name, away_name, wire_items):
    """
    Why this game's lean and strategy badges should be held, or None (Dylan, 2026-11-23, after USC @ UCLA showed
    'Soft lean: UCLA +7' while UCLA's top two QBs were hurt):
      1. QB-change hold (NFL, CFB): either team has a QB item on the Injury Wire (a starter out, doubtful or
         questionable, a backup starting, or a starter coming back). Our ratings were built on the old QB situation.
         It lifts when the Injury Wire drops the item, or marks it qb_status 'settled' (Dylan, 2026-11-23: the regular starter
         has missed 3+ straight games and isn't due back, so our ratings already reflect it). No qb_status = hold.
      2. Explained gap (every sport with the Research Assistant): its verdict is 'explained', i.e. the news covers
         most of our gap with the market, in the market's direction.
    wire_items: {team key: [Injury Wire items]}.
    """
    if sport in QB_SPORTS:
        for team, name in ((away, away_name), (home, home_name)):
            q = [i for i in (wire_items or {}).get(team) or [] if str(i.get('tag', '')).upper() == 'QB'
                 and str(i.get('qb_status', '')).lower() != 'settled']
            if q:
                return (f"{theme.possessive(name)} quarterback situation has changed and our ratings were built on the old one: "
                        f"{str(q[0].get('text', '')).strip().rstrip('.')}.")
    n = ((notes(sport).get('games') or {}).get(str(gid)) or {})
    if n.get('verdict') == 'explained' and not game_note(sport, gid):      # out of date: stay on hold until it is checked again
        return 'our last check found news that covers most of the gap between our number and the market. It is due for a fresh check.'
    if n.get('verdict') == 'explained':
        return f"the news covers most of the gap between our number and the market: {str(n.get('why') or n.get('summary') or '').strip().rstrip('.')}."
    return None


def partly(sport, gid):
    """The Research Assistant's one-line summary when it found news that covers part of the gap, else None."""
    n = game_note(sport, gid)
    return str(n.get('why') or n.get('summary') or '').strip().rstrip('.') or None if n.get('verdict') == 'partly' else None


def _vs(gap, name, sport=None):
    """'3.0 pts higher on Vikings than the market' (gap = our line minus the market's, from this team's side)."""
    if abs(gap) < 0.5 * ONE.get(sport, 1.0):
        return f'rated {name} about the same as the market did'
    return f'rated {name} about {abs(gap):.{DIGITS.get(sport, 1)}f} {long_u(sport)} {"better" if gap > 0 else "worse"} than the market did'


VERDICT_TEXT = {'explained': 'Explained', 'partly': 'Partly explained', 'unexplained': 'Unexplained'}


def when_text(iso):
    """'Fri 10:15 AM ET (2h ago)' from an ISO time, for 'last updated' labels."""
    try:
        t = pd.Timestamp(iso)
        t = t.tz_localize('UTC') if t.tzinfo is None else t
        et = t.tz_convert('America/New_York')
        age = (pd.Timestamp.now(tz='UTC') - t).total_seconds() / 3600
        ago = 'just now' if age < 1 else f'{age:.0f}h ago' if age < 48 else f'{age / 24:.0f} days ago'
        return f'{et.strftime("%a %b %d %I:%M %p").replace(" 0", " ")} ET ({ago})'
    except (ValueError, TypeError):
        return str(iso or '')[:10]


DIR_TEXT = {'too_low': 'may be better than our rating says', 'too_high': 'may be worse than our rating says',
            'unclear': 'may be different from what our rating says'}


def watch_bits(sport, gid, team, name):
    """Rating watch lines for one team (notes 'teams'): news this week or recent weeks our ratings may not reflect."""
    w = team_note(sport, gid, team, name)
    out = []
    for it in w.get('watch') or []:
        src = (f' <a href="{theme.esc(it["url"])}" target="_blank" rel="noopener">{theme.esc(it.get("source") or "source")}</a>'
               if it.get('url') else '')
        d = DIR_TEXT.get(it.get('direction'), '')
        out.append(f'· <b>{theme.esc(name)}{" " + theme.esc(d) if d else ""}:</b> {theme.esc(plain(it.get("text", "")))}{src}')
    return out


def tonight_bits(sport, gid, teams):
    """NBA / NHL: each team's lineup news for this game (notes teams[key]['tonight'], one per game day), tied to its gid."""
    out = []
    for key, name in teams:
        x = _tonight(sport, gid, key, name)
        if x.get('text'):
            src = (f' <a href="{theme.esc(x["url"])}" target="_blank" rel="noopener">{theme.esc(x.get("source") or "source")}</a>'
                   if x.get('url') else '')
            out.append(f'· <b>{theme.esc(name)}</b>: {theme.esc(plain(x["text"]))}{src}')
    return out


def last_verified(sport, gid, *teams):
    """
    When this game's research was last checked (Dylan, 2026-11-22: a 'last verified' time on every note is 'an absolute
    must'): the latest 'checked' stamp on the game entry or either team's Rating watch entry, which every run sets on
    what it re-checks; falls back to the notes file's 'generated' time for entries written before stamps existed.
    teams: (key, display name) pairs, matched like watch_bits.
    """
    n = notes(sport)
    stamps = [game_note(sport, gid).get('checked')] + [team_note(sport, gid, key, name).get('checked') for key, name in teams]
    best = None
    for s in stamps:
        if not s:
            continue
        try:
            ts = pd.Timestamp(s)
            if pd.isna(ts):
                continue
            ts = ts.tz_localize('UTC') if ts.tzinfo is None else ts
            best = ts if best is None or ts > best else best
        except (ValueError, TypeError):
            continue
    best = min(best, pd.Timestamp.now(tz='UTC')) if best is not None else None      # a run once stamped a time ahead of now
    return best.isoformat() if best is not None else None if sport in note_fresh.SPORTS else n.get('generated')


def _num_text(sport, x):
    return f'{abs(x):.{DIGITS.get(sport, 1)}f}'.rstrip('0').rstrip('.') if x is not None else ''


def pinnacle_text(sport, pf, home_name=None, away_name=None):
    """'Pinnacle moved 1.5 toward us (between Wed 10:17 AM and Thu 6:17 PM)' from pinnacle_facts, or ''."""
    if not pf or pf.get('spread_move') is None:
        return ''
    mv = pf['spread_move']
    if not mv:
        return 'Pinnacle (a major sportsbook) has not moved its line' if pf['first'].get('seen') != pf['now'].get('as_of') else ''
    side = (('toward' if pf['toward_us'] else 'away from') + ' our number') if sport in LEAN and 'toward_us' in pf else 'toward our number' if pf.get('toward_us') else 'away from our number' if 'toward_us' in pf else (
        f'toward {home_name if mv > 0 else away_name}' if home_name else '')
    when = ''
    ch = [c for c in pf.get('changes') or [] if 'spread_home' in c]
    if ch:
        a, b = ch[-1]['between']
        when = f' (last move between {oa_when(a)} and {oa_when(b)})' if a and b else ''
    return f'Pinnacle (a major sportsbook) moved its line {_num_text(sport, mv)} {long_u(sport)} {side}{when}'.strip()


def oa_when(t):
    try:
        t = pd.Timestamp(t)
        t = t.tz_localize('UTC') if t.tzinfo is None else t
        return t.tz_convert('America/New_York').strftime('%a %I:%M %p').replace(' 0', ' ')
    except (ValueError, TypeError):
        return str(t)


def numbers_line(sport, num, auto, ours, sharp, home_name, away_name, said=False):
    """
    ['<b>Numbers:</b> injuries … · Pinnacle moved … · gap left …'] or []. The research note's own numbers win; the
    build's (auto: {'injury_pts': {name: pts}, 'gap_after': x}) fill in what the note leaves out, so every gap card
    shows its numbers before and after research (Dylan, 2026-11-30, 'numbers only').
    """
    esc, auto = theme.esc, auto or {}
    parts = []
    inj = num.get('injury_pts')
    if inj is None:
        inj = {t: x for t, x in (auto.get('injury_pts') or {}).items() if x} or None
    if isinstance(inj, dict):
        inj = ' and '.join(f'{esc(t)} about {_num_text(sport, x)} {long_u(sport)} weaker' for t, x in inj.items() if x)
    elif inj is not None:
        inj = f'worth about {_num_text(sport, inj)} {long_u(sport)}'
    if inj:
        parts.append(f'Injuries: {inj}')
    pt = pinnacle_text(sport, pinnacle_facts(sharp, ours), home_name, away_name) if sharp else ''
    if pt:
        parts.append(esc(pt))
    elif num.get('pinnacle'):
        parts.append(esc(plain(num['pinnacle'])).rstrip('.'))
    if num.get('gap_left') is not None:
        if not said:
            parts.append(f'Still unexplained: about {_num_text(sport, num["gap_left"])} {long_u(sport)}')
    elif auto.get('gap_after') is not None:
        ga, g0 = auto['gap_after'], auto.get('gap') or 0
        what = 'lineup changes' if sport in LEAN else 'injuries'
        parts.append(f'{what.capitalize()} more than explain the difference' if ga * g0 < 0 else
                     f'Still unexplained after {what}: about {_num_text(sport, ga)} {long_u(sport)}')
    return ['<b>How it adds up:</b> ' + '. '.join(parts) + '.'] if parts else []


def standard_block(sport, n, ours, sharp, home_name, away_name, auto=None):
    """
    The standard Research Assistant format for one game (Dylan, 2026-11-30), as card lines:
      [VERDICT] one-line why
      Numbers: injuries ≈X · Pinnacle moved Y toward us (when) · ≈Z pts unaccounted for
      Sources: linked names
      Details (folded): the reason sentences
    Reads both note formats: new ('why', 'numbers', 'sources') and old ('summary', 'reasons'), so older notes still show.
    """
    esc = theme.esc
    v = n.get('verdict')
    why = reword(n.get('why') or n.get('summary') or '')
    out = [f'<span class="gverdict {esc(v or "")}">{esc(VERDICT_TEXT.get(v, v or ""))}</span> {esc(why)}']
    num = n.get('numbers') if isinstance(n.get('numbers'), dict) else {}   # one old note had a sentence here
    out += numbers_line(sport, num, auto, ours, sharp, home_name, away_name, said='still unexplained' in why)
    srcs, seen = [], set()
    for r in list(n.get('sources') or []) + list(n.get('reasons') or []):
        url = r.get('url')
        if not url or url in seen:
            continue
        seen.add(url)
        srcs.append(f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(r.get("source") or "source")}</a>'
                    + (f' <span class="muted">{esc(str(r["date"])[:10])}</span>' if r.get('date') else ''))
    if srcs:
        out.append('<b>Sources:</b> ' + ' · '.join(srcs[:4]))
    details = [esc(plain(r.get('text', ''))) for r in n.get('reasons') or [] if r.get('text')]
    if details:
        out.append('<details><summary>More detail</summary>' + ''.join(f'<div>· {d}</div>' for d in details) + '</details>')
    return out


def card_row(sport, gid, ours, market, home, away, home_name, away_name, completed=False, sharp=None, wire_items=None):
    """
    The Research Assistant block on a game card (Dylan, 2026-11-20: 'double and triple down'): on EVERY upcoming game
    that has something to say, (1) Rating watch: news this week or in recent weeks that could make our rating of either
    team too high or too low now (an absence the ratings were built through, a return, a QB or coaching change), even
    when we agree with the market; (2) when our line is GAP_MIN+ from the market, why the market differs; (3) our
    history on each team and big week-to-week swings. Always says when it was researched. Notes never change our line.
    The 'why' block uses one standard format (Dylan, 2026-11-30): verdict · one-line why · the numbers (injury points,
    Pinnacle's move from our side, gap left) · sources · last verified, with the reason sentences folded under Details.
    sharp: this game's odds_api.sharp_lines entry (for the Pinnacle move), or None.
    """
    if sport in LEAN and ours is not None and (market is None or market != market):
        market = ours                # no line posted yet: the team news still shows
    if completed or ours is None or market is None or ours != ours or market != market:
        return ''
    gap = ours - market
    big = abs(gap) >= GAP_MIN[sport]
    n_any = game_note(sport, gid) or None
    n = n_any if big else None
    watch = watch_bits(sport, gid, away, away_name) + watch_bits(sport, gid, home, home_name)
    news = tonight_bits(sport, gid, ((away, away_name), (home, home_name))) if sport in LEAN else []
    bits = ['<span class="gsub">Team news</span>'] + news if news else []
    if watch:
        bits.append('<span class="gsub">News our rating may be missing</span>')
        bits += watch
    auto = None
    if big:
        bits.append('<span class="gsub">Why our line and the market disagree</span>')
        hp, ap = injury_points(sport, gid, home, wire_items)[0], injury_points(sport, gid, away, wire_items)[0]
        hn, an = (lineup_net(sport, gid, t, wire_items) for t in (home, away)) if sport in LEAN else (hp, ap)
        auto = {'injury_pts': {home_name: hp, away_name: ap},
                'gap_after': (gap - hn + an) if (hn or an) else None, 'gap': gap}
    if big and n:
        bits += standard_block(sport, n, ours, sharp, home_name, away_name, auto)
    elif big:
        bits += numbers_line(sport, {}, auto, ours, sharp, home_name, away_name)
        bits.append('<span class="hint">Not researched yet. The front of the card says when the notes arrive.</span>')
    changed = changed_bits(sport, ((away, away_name), (home, home_name)), gid) if sport in LEAN else []
    if changed:     # scripted facts on every NBA / NHL card, gap or not
        bits.append('<span class="gsub">What changed lately</span>')
        bits += [f'· {theme.esc(x)}.' for x in changed]
        bits.append('<span class="hint">Our line is built from past games, so it may not include these changes yet. '
                    + ('The points are our estimate. A missing player with no number has been out long enough to be counted already, or makes little difference. ' if sport == 'nba' else '')
                    + 'A difference from the market is something to explain, not a reason to bet.</span>')
    io = if_out_game(sport, gid, home, away, ours, wire_items)
    if io:          # what would move this line (Dylan, 2026-11-30): questionable key players, sized
        names = {home: home_name, away: away_name}
        bits.append('<span class="gsub">What could change our line</span>')
        for x in io[:4]:
            pos = f"{x['pos']} " if x.get('pos') else ''
            bits.append(f"· If {theme.esc(pos)}<b>{theme.esc(x['player'])}</b> ({theme.esc(names[x['team']])}, questionable) "
                        f"sits out, our line would move about {x['pts']:.1f} {long_u(sport)}, to <b>{theme.esc(_line1(home_name, away_name, x['line_if_out']))}</b>")
        bits.append('<span class="hint">' + ('Based on how much lines usually move when a starter at that position is out; stars can be worth more.'
                                             if sport == 'nfl' else 'Based on our estimate of what each player is worth.') + '</span>')
    for team, name, g in ((home, home_name, gap), (away, away_name, -gap)):
        h = history(sport, team, g)
        t = history_text(h, name, sport)
        if t:
            bits.append(f'· {theme.esc(t)} The market may simply see this team differently.')
        if h and abs(h.get('swing') or 0) >= SWING[sport]:
            why = ((n_any or {}).get('swings') or {}).get(team) or ((n_any or {}).get('swings') or {}).get(name)
            bits.append(f'· <b>A big change on {theme.esc(name)}:</b> last game we {theme.esc(_vs(h["last"], name, sport))}. This game '
                        f'we {theme.esc(_vs(g, name, sport).replace("rated", "rate", 1).replace("market did", "market does"))}. '
                        + (f'<b>Why:</b> {theme.esc(plain(why))}' if why else
                           'Not researched yet. The usual reason is a player who just returned or just got hurt.'))
    if not bits:
        return ''
    if sport in LEAN and not (n_any or {}).get('verdict') and not news and not watch:      # only scripted facts: nobody has researched this game
        return (f'<div class="lmove gapwhy">{theme.k("Research Assistant")}' + ''.join(f'<div>{b}</div>' for b in bits) + '</div>')
    gen = last_verified(sport, gid, (home, home_name), (away, away_name))
    bits.append(f'<span class="hint">{"Last checked " + theme.esc(when_text(gen)) if gen else "Not researched yet"}. '
                f'Written with AI from the linked sources, so check them before relying on it. '
                f'This news does not change our line.</span>')
    return (f'<div class="lmove gapwhy">{theme.k("Research Assistant")}'
            + ''.join(f'<div>{b}</div>' for b in bits) + '</div>')


CSS = """
.gapwhy div { margin: 2px 0; font-size: 13.5px; line-height: 1.45; }
.gapwhy a { color: var(--accent); }
.gapwhy details summary { cursor: pointer; color: var(--muted, #64748b); font-size: 12.5px; }
.gverdict { font: 700 11px/1 var(--display); letter-spacing: .6px; text-transform: uppercase; padding: 3px 6px;
            border-radius: 4px; color: #fff; background: #64748b; }
.gverdict.explained { background: #15803d; } .gverdict.partly { background: #b45309; } .gverdict.unexplained { background: #1d4ed8; }
"""
