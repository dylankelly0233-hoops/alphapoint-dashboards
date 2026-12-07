"""
nba_weights_fit.py  (run by hand on GitHub: Actions > 'NBA player values refit'; needs BALLDONTLIE_API_KEY)
Relearns the box-score weights behind the NBA player values on balldontlie's 2024-25 stats (Dylan, 2026-12-07; the old
ones in nba_box_value.json were learned on ESPN box scores), with the same method and settings as nba_box_value.py, then
K (points per unit of value) the same way as nba_stronger_research.py: 2024-25 results only.

Rule, fixed before the first run: adopted only if, on 2025-26 and 2026-27 (nba_stronger_research.py, 'C1 PRIOR'), the line
still beats the live line in both seasons (closer to the close, average miss no higher) and its distance from the close
is no more than 0.05 worse than with the old weights (2.767).
Result 2026-12-07: passed, nearly the same model (2.768 vs 2.767, average miss 11.383 vs 11.384, lines 0.04 points apart on
average). Adopted: nba_player_weights.json, read by nba_shadow.py. Games logged before the switch still count in the live test.
Logs are public: prints weights and summary numbers only, never feed rows.
"""
import json

import numpy as np
import pandas as pd

import nba_stronger_research as sr
import pro_feeds as pf
from nba_box_value import SHRINK_MIN, STATS

FEED = {'tpm': 'fg3m', 'tpa': 'fg3a', 'tov': 'turnover'}


def results(y):
    rows = [{'season': y + 1, 'game_id': g['id'], 'date': str(g['date'])[:10], 'home': pf._code(g['home_team']),
             'away': pf._code(g['visitor_team']), 'result': g['home_team_score'] - g['visitor_team_score']}
            for g in pf._bdl('games', **{'seasons[]': y, 'postseason': 'false'}) or []
            if g.get('home_team_score') and g.get('visitor_team_score')]
    return pd.DataFrame(rows).drop_duplicates('game_id')


def players(y):
    rows = []
    for m in pd.period_range(f'{y}-10', f'{y + 1}-04', freq='M'):
        got = pf._bdl('stats', **{'seasons[]': y, 'postseason': 'false', 'start_date': f'{m}-01', 'end_date': str(m.end_time.date())})
        if not got:
            raise SystemExit(f'no stats for {m}')
        rows += [{'game_id': s['game']['id'], 'team': pf._code(s['team']), 'pid': s['player']['id'],
                  'minutes': float(str(s.get('min') or 0).split(':')[0] or 0), **{c: float(s.get(FEED.get(c, c)) or 0) for c in STATS}}
                 for s in got if s.get('player') and s.get('team')]
    p = pd.DataFrame(rows).drop_duplicates(['game_id', 'team', 'pid'])
    return p[p['minutes'] > 0]


def main():
    g = pd.concat([results(2023), results(2024)]).sort_values(['date', 'game_id']).reset_index(drop=True)
    g['neutral'], g['close'], g['open'] = False, np.nan, np.nan
    g['day'] = pd.to_datetime(g['date']).values.astype('datetime64[D]').astype(int)
    played = set(zip(g.home, g.day)) | set(zip(g.away, g.day))
    g['b2b'] = [sr.B2B_A * ((a, d - 1) in played) - sr.B2B_H * ((h, d - 1) in played) for h, a, d in zip(g.home, g.away, g.day)]
    pl = players(2024).merge(g[['game_id', 'day', 'home', 'result']], on='game_id')
    print('games by season', g.season.value_counts().to_dict(), '| games with player stats', pl.game_id.nunique())
    side = np.where(pl.team == pl.home, 1, -1)
    league = pl[STATS].sum() / (pl.minutes.sum() / 36)
    X, y = [], []
    for day in sorted(set(pl.day)):
        if day < pl.day.min() + 21:
            continue
        agg = pl[pl.day < day].groupby('pid')[STATS + ['minutes']].sum()
        r = agg[STATS].add(league * SHRINK_MIN / 36, axis=1).div((agg.minutes + SHRINK_MIN) / 36, axis=0) - league
        ok = (pl.day == day) & pl.pid.isin(r.index)
        p = pl[ok]
        f = pd.DataFrame(r.loc[p.pid].to_numpy() * (side[ok] * p.minutes / 48).to_numpy()[:, None], columns=STATS).groupby(p.game_id.to_numpy()).sum()
        X.append(np.c_[f.to_numpy(), np.ones(len(f))])
        y.append(p.drop_duplicates('game_id').set_index('game_id').result.loc[f.index].to_numpy(float))
    X, y = np.vstack(X), np.concatenate(y)
    beta = np.linalg.solve(X.T @ X + np.diag(np.r_[np.full(len(STATS), 2.0), 0.01]), X.T @ y)
    w = {k: round(float(v), 3) for k, v in zip(STATS + ['home'], beta)}
    pl['val'] = sum(w[s] * pl[s] for s in STATS)
    pl['p'] = pd.factorize(pl.pid)[0]
    ks = [round(x, 2) for x in np.arange(0, 1.01, 0.1)]
    t = sr.walk(g, 'own', av=sr.Avail(g, pl), seasons=[2025], ks=ks)
    t = t[t.date >= '2024-12-01']
    mse = np.array([np.mean((t[x] - t.result) ** 2) for x in ks])
    q = np.polyfit(ks, mse, 2)
    print(f'K tuned on {len(t)} games, rmse {mse[0] ** .5:.3f} -> {mse.min() ** .5:.3f}, +/- {np.sqrt(mse.min() / len(t) / q[0]):.3f}')
    print('RESULT ' + json.dumps({'source': 'balldontlie 2024-25', 'fit_games': len(y), 'K': round(float(-q[1] / 2 / q[0]), 3), 'weights': w}))


if __name__ == '__main__':
    main()
