"""
nfl_qb_fade_test.py (research, 2026-11-30): does the backup-QB effect fade as the backup's starts build up in the
ratings? (Dylan, 2026-11-30: 'if a backup has played some games, we are subtracting 2.5 from a number that already
partially includes that player'.) A quick in-sample split showed about -4.9 for a first start and -2.1 at 3+ starts.

PRE-REGISTERED before the first run (2026-11-30):
  * games, model and judging exactly as nfl_qb_adjust_test.py: v2 walk-forward predictions, coefficients fit ONLY on
    earlier seasons (from 2012), judged on regular-season week 4+ games 2018-2026 by mean absolute error vs the final
    margin; halves 2018-21 and 2022-26.
  * flat (today's rule): margin ~ a + b*v2 + c*qb_diff, qb_diff = home backup flag - away backup flag.
  * fading (the one variant tested): the flag split in two by how many of the team's previous 8 games THIS backup
    started: 'fresh' = 0-1 starts, 'settled' = 2+ starts; margin ~ a + b*v2 + c1*fresh_diff + c2*settled_diff.
  * the fading sizes are adopted (as the published 'proposed QB adjustment') only if fading MAE < flat MAE in BOTH
    halves. Otherwise the flat size stays. Since 2026-11-30 the adjustment is shown, not put in our line (Dylan).
Run: python nfl_qb_fade_test.py  (writes nfl_qb_fade.json)
"""
import json
from collections import Counter

import numpy as np
import pandas as pd

FIX = {'STL': 'LA', 'SD': 'LAC', 'OAK': 'LV', 'JAC': 'JAX', 'LAR': 'LA'}


def flags(g):
    """{(game_id, team): 'reg' | 'fresh' | 'settled'} (None when the regular can't be set: under 3 prior starts)."""
    rows = [(r.date, r.game_id, t, q) for r in g.itertuples()
            for t, q in ((r.home_team, r.home_qb_id), (r.away_team, r.away_qb_id))]
    t = pd.DataFrame(rows, columns=['date', 'game_id', 'team', 'qb']).sort_values('date')
    out = {}
    for team, x in t.groupby('team'):
        hist = []
        for r in x.itertuples():
            prior = [q for q in hist[-8:] if isinstance(q, str)]
            if isinstance(r.qb, str) and len(prior) >= 3:
                reg = Counter(prior).most_common(1)[0][0]
                out[(r.game_id, team)] = 'reg' if r.qb == reg else ('fresh' if sum(q == r.qb for q in prior) <= 1 else 'settled')
            hist.append(r.qb)
    return out


def main():
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[g.season >= 2006].copy()
    for c in ('home_team', 'away_team'):
        g[c] = g[c].replace(FIX)
    g['date'] = pd.to_datetime(g.gameday)
    f = flags(g)
    p = pd.read_csv('research_cache/nflm_v2_preds.csv').merge(g[['game_id', 'home_team', 'away_team']], on='game_id')
    get = lambda gid, t: f.get((gid, t))
    p['h'] = [get(r.game_id, r.home_team) for r in p.itertuples()]
    p['a'] = [get(r.game_id, r.away_team) for r in p.itertuples()]
    p = p[p.margin.notna() & p.v2.notna() & p.h.notna() & p.a.notna()].copy()
    for k in ('fresh', 'settled'):
        p[k] = (p.h == k).astype(float) - (p.a == k).astype(float)
    p['flat'] = (p.h != 'reg').astype(float) - (p.a != 'reg').astype(float)
    preds = []
    for yr in range(2012, int(p.season.max()) + 1):
        tr, te = p[p.season < yr], p[p.season == yr].copy()
        c1 = np.linalg.lstsq(np.column_stack([np.ones(len(tr)), tr.v2, tr.flat]), tr.margin, rcond=None)[0]
        c2 = np.linalg.lstsq(np.column_stack([np.ones(len(tr)), tr.v2, tr.fresh, tr.settled]), tr.margin, rcond=None)[0]
        te['m_flat'] = c1[0] + c1[1] * te.v2 + c1[2] * te.flat
        te['m_fade'] = c2[0] + c2[1] * te.v2 + c2[2] * te.fresh + c2[3] * te.settled
        te['c_flat'], te['c_fresh'], te['c_settled'] = c1[2], c2[2], c2[3]
        preds.append(te)
    q = pd.concat(preds)
    q = q[(~q.post) & (q.week >= 4) & (q.season >= 2018)]
    res = {}
    for label, x in (('2018-21', q[q.season <= 2021]), ('2022-26', q[q.season >= 2022]), ('2018-26', q)):
        b = x[x.flat != 0]
        res[label] = {'n': len(x), 'flat': round((x.margin - x.m_flat).abs().mean(), 3),
                      'fade': round((x.margin - x.m_fade).abs().mean(), 3), 'backup_games': len(b),
                      'flat_backup_games': round((b.margin - b.m_flat).abs().mean(), 3),
                      'fade_backup_games': round((b.margin - b.m_fade).abs().mean(), 3)}
    last = q.iloc[-1]
    res['latest'] = {'flat': round(float(last.c_flat), 2), 'fresh': round(float(last.c_fresh), 2),
                     'settled': round(float(last.c_settled), 2)}
    # sizes for live use: fit on every season through the latest (same as the live flat size)
    c = np.linalg.lstsq(np.column_stack([np.ones(len(p)), p.v2, p.fresh, p.settled]), p.margin, rcond=None)[0]
    cf = np.linalg.lstsq(np.column_stack([np.ones(len(p)), p.v2, p.flat]), p.margin, rcond=None)[0]
    res['all_seasons'] = {'flat': round(float(cf[2]), 2), 'fresh': round(float(c[2]), 2), 'settled': round(float(c[3]), 2)}
    res['adopt_fade'] = all(res[h]['fade'] < res[h]['flat'] for h in ('2018-21', '2022-26'))
    json.dump(res, open('nfl_qb_fade.json', 'w'), indent=1)
    for k, v in res.items():
        print(k, v)


if __name__ == '__main__':
    main()
