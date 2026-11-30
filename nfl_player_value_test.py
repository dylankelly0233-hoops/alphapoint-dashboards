"""
nfl_player_value_test.py (research, 2026-11-30): what does the NFL market pay for a missing starter, by position?
(Dylan, 2026-11-30: "injuries in points" for the Research Assistant.)

Data: nflverse snap counts 2012+ (who started, who sat; research_cache/nflinj_snap_counts_*.parquet), nflverse
games (closing spread), and the private nfl_odds_history.xlsx (opening spread, via backtests.nfl_openers).

PRE-REGISTERED before the first run (2026-11-30):
  * starter: played 60%+ of his unit's snaps (offense or defense) in at least 3 of his team's previous 4 games this
    season. Position groups: QB, RB, WR, TE, OL, DL, LB, CB, S.
  * new absence: a starter who played in the team's previous game and has no snaps in this one (out, inactive or on
    IR: all known by kickoff). Return: a starter (by the same 4-game rule, counted from before he left) who missed the
    previous game and plays in this one. Net per group = new absences - returns.
  * question: the line move from open to close (home margin) ~ intercept + sum over groups of
    b_g x (away net_g - home net_g). b_g = points the market moves per missing starter in group g.
  * games: regular season, weeks 3-18, 2012-2025, with an opener; neutral sites included.
  * judged by halves: fit 2012-2018 and 2019-2025 separately. A group's value is usable if b_g > 0 in both halves.
    The pooled fit's b_g is the value we would use. Also reported: does open + predicted move miss the close by less
    than the open alone, in the later half using the earlier half's fit?
Run: python nfl_player_value_test.py  (writes research_cache/nfl_player_value.json)
"""
import glob
import json
import os
from datetime import timedelta

import numpy as np
import pandas as pd

import backtests as bt

GROUPS = {'QB': 'QB', 'RB': 'RB', 'FB': 'RB', 'WR': 'WR', 'TE': 'TE', 'T': 'OL', 'G': 'OL', 'C': 'OL', 'OT': 'OL',
          'OG': 'OL', 'OL': 'OL', 'DE': 'DL', 'DT': 'DL', 'NT': 'DL', 'DL': 'DL', 'LB': 'LB', 'ILB': 'LB', 'OLB': 'LB',
          'MLB': 'LB', 'CB': 'CB', 'DB': 'CB', 'S': 'S', 'SS': 'S', 'FS': 'S'}
ORDER = ['QB', 'RB', 'WR', 'TE', 'OL', 'DL', 'LB', 'CB', 'S']
FIX = {'STL': 'LA', 'SD': 'LAC', 'OAK': 'LV', 'JAC': 'JAX', 'LAR': 'LA'}
STARTER_PCT, NEED, LOOK = 0.60, 3, 4


def snaps():
    fs = sorted(glob.glob('research_cache/nflinj_snap_counts_*.parquet'))
    s = pd.concat([pd.read_parquet(f, columns=['game_id', 'season', 'game_type', 'week', 'pfr_player_id', 'position',
                                                'team', 'offense_pct', 'defense_pct']) for f in fs], ignore_index=True)
    s = s[s.game_type == 'REG'].copy()
    s['team'] = s.team.replace(FIX)
    s['grp'] = s.position.map(GROUPS)
    s['pct'] = s[['offense_pct', 'defense_pct']].max(axis=1).fillna(0)
    return s.dropna(subset=['grp'])


def team_changes(s):
    """{(game_id, team): {group: net new absences}} for every team-game (the pre-registered rules above)."""
    out = {}
    for (season, team), x in s.groupby(['season', 'team']):
        games = x.sort_values('week').drop_duplicates('game_id').game_id.tolist()
        played = {g: dict(zip(y.pfr_player_id, y.pct)) for g, y in x.groupby('game_id')}
        grp = dict(zip(x.pfr_player_id, x.grp))
        left_as_starter = set()          # starters who have been out since a game they missed
        for i, gid in enumerate(games):
            if i == 0:
                continue
            last, now = played[games[i - 1]], played[gid]
            prev = [played[games[j]] for j in range(max(0, i - LOOK), i)]
            net = {}
            for pid in set(last) | left_as_starter:
                g = grp.get(pid)
                if pid in last and pid not in now:
                    if len(prev) >= LOOK and sum(1 for p in prev if p.get(pid, 0) >= STARTER_PCT) >= NEED:
                        net[g] = net.get(g, 0) + 1                # new absence of a starter
                        left_as_starter.add(pid)
                elif pid in left_as_starter and pid in now:
                    left_as_starter.discard(pid)
                    if now[pid] >= 0.25:
                        net[g] = net.get(g, 0) - 1                # a starter back after missing games
            if i >= LOOK:
                out[(gid, team)] = net
    return out


def games():
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[(g.game_type == 'REG') & (g.season >= 2012) & (g.season <= 2025) & (g.week >= 3)
          & g.home_score.notna() & g.spread_line.notna()].copy()
    op = bt.nfl_openers()
    days = pd.to_datetime(g.gameday).dt.date
    opened = []
    for d, hs, as_ in zip(days, g.home_score, g.away_score):
        v = None
        for dd in (d, d - timedelta(days=1), d + timedelta(days=1)):
            v = op.get((dd, int(hs), int(as_)))
            if v is not None:
                break
        opened.append(v)
    g['open'] = pd.to_numeric(pd.Series(opened, index=g.index))
    g['home_team'] = g.home_team.replace(FIX)
    g['away_team'] = g.away_team.replace(FIX)
    return g.dropna(subset=['open'])


def design(g, ch):
    X, y, keep = [], [], []
    for r in g.itertuples():
        h, a = ch.get((r.game_id, r.home_team)), ch.get((r.game_id, r.away_team))
        if h is None or a is None:
            continue
        X.append([a.get(k, 0) - h.get(k, 0) for k in ORDER])      # + = home's opponent lost more starters
        y.append(r.spread_line - r.open)
        keep.append(r.Index)
    return np.array(X, float), np.array(y, float), keep


def fit(X, y):
    A = np.column_stack([np.ones(len(X)), X])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    resid = y - A @ coef
    se = np.sqrt(np.diag(np.linalg.pinv(A.T @ A)) * resid.var(ddof=A.shape[1]))
    return coef, se


def main():
    s, g = snaps(), games()
    ch = team_changes(s)
    X, y, keep = design(g, ch)
    seasons = g.loc[keep, 'season'].values
    early, late = seasons <= 2018, seasons >= 2019
    res = {'games': int(len(y)), 'groups': ORDER}
    lines = [f'NFL starter absences vs the open-to-close line move: {len(y)} games 2012-2025 (weeks 3-18)']
    fits = {}
    for name, m in (('all', np.ones(len(y), bool)), ('2012-18', early), ('2019-25', late)):
        coef, se = fit(X[m], y[m])
        fits[name] = (coef, se)
        res[name] = {'n': int(m.sum()), 'intercept': round(float(coef[0]), 3),
                     **{k: [round(float(c), 3), round(float(e), 3)] for k, c, e in zip(ORDER, coef[1:], se[1:])}}
    lines.append(f"{'group':5s} {'all':>14s} {'2012-18':>14s} {'2019-25':>14s}  usable")
    usable = {}
    for i, k in enumerate(ORDER, 1):
        vals = [fits[n][0][i] for n in ('all', '2012-18', '2019-25')]
        ses = [fits[n][1][i] for n in ('all', '2012-18', '2019-25')]
        ok = vals[1] > 0 and vals[2] > 0
        usable[k] = round(float(vals[0]), 2) if ok else None
        cnt = int(np.abs(X[:, i - 1]).sum())
        lines.append(f'{k:5s} ' + ' '.join(f'{v:+6.2f}±{e:4.2f}' for v, e in zip(vals, ses))
                     + f'  {"yes" if ok else "no"}  ({cnt} absences/returns)')
    # out of sample: later half predicted with the early fit
    c_e = fits['2012-18'][0]
    A_l = np.column_stack([np.ones(late.sum()), X[late]])
    pred = A_l @ c_e
    base, withm = np.abs(y[late]).mean(), np.abs(y[late] - pred).mean()
    lines.append(f'2019-25 games: open misses the close by {base:.3f} pts on average; open + injury move (2012-18 fit) '
                 f'{withm:.3f}')
    res['oos'] = {'open_only': round(float(base), 4), 'open_plus': round(float(withm), 4)}
    res['usable'] = usable
    os.makedirs('research_cache', exist_ok=True)
    json.dump(res, open('research_cache/nfl_player_value.json', 'w'), indent=1)
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
