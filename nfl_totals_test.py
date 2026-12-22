"""
nfl_totals_test.py (research, 2026-12-21, Dylan: "is the way we currently calc NFL totals the best way we can?")
Does anything beat the live points-only total (totals.py: scores only, recency-weighted offense / defense ridge)?

Walk-forward. Stage 1: the live points model, plus opponent-adjusted offense and defense per stat (the v2 rating's fit_stat,
same frozen settings) from earlier games only. Stage 2: ridge on the actual total, trained on EARLIER SEASONS only.

FIXED BEFORE THE FIRST RUN:
  current   the live model, untouched
  recal     intercept + slope on the live number
  weather   recal + indoors, wind, cold (outdoors)
  qb        recal + number of backup QBs starting (starter is not the team's most-used QB of its last 8 games)
  stats     recal + both teams' efficiency (epa, sr), pace (plays) and pass rate (proe)
  all       everything above
  Settings: ridge 50 on standardized inputs; scored on 2010-2026; halves 2010-17 / 2018-26.
  PASS = smaller average miss than 'current' in BOTH halves, and the 95% range of the improvement (bootstrap by week) is
  above zero over all games. Six versions, so the best one has had five extra chances: read a narrow pass with care.
Limits: wind and temperature are what happened, not the forecast we would have had; the total close already knows both.
Run: python nfl_totals_test.py   (needs research_cache/nflm_team_games.csv and nfl_odds_history.xlsx)
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import nfl_model_v2_test as v2
import totals as tt

DATA = os.environ.get('NFL_DATA', '.')
STATS = ['epa', 'sr', 'plays', 'proe']
W, Q = ['indoor', 'wind', 'cold'], ['backups']
VARIANTS = {'recal': [], 'weather': W, 'qb': Q, 'stats': STATS, 'all': W + Q + STATS,
            # added AFTER the first run, as checks on 'all' and not as candidates: no weather, and a wind forecast that is off
            # by about 4 mph on average (random error of 5 mph; training keeps the real wind)
            'chk_nowx': Q + STATS, 'chk_fcst': W + Q + STATS,
            # no QB (Dylan's rule: QB values explain, they never move our numbers). 'stats' is the live build; wind joins only if
            # nq_fcst (imperfect forecast) beats 'stats' in both halves
            'nq_fcst': W + STATS}
LAM, FIRST, SPLIT = 50.0, 2010, 2018


def load():
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[(g.season >= 2006) & g.home_score.notna()].copy()
    for c in ('home_team', 'away_team'):
        g[c] = g[c].replace(v2.FIX)
    g['date'] = pd.to_datetime(g.gameday)
    g['neutral'] = g.location.eq('Neutral')
    x = pd.read_excel(f'{DATA}/nfl_odds_history.xlsx', header=None)
    hdr = next(i for i in range(5) if 'Total Score Open' in [str(v) for v in x.iloc[i]])
    x.columns = [str(c) for c in x.iloc[hdr]]
    x = x.iloc[hdr + 1:]
    key = {}
    for d, h, a, o in zip(pd.to_datetime(x['Date'], errors='coerce'), x['Home Score'], x['Away Score'], pd.to_numeric(x['Total Score Open'], errors='coerce')):
        if d == d and o == o and h == h and a == a:
            key[(d.date(), int(h), int(a))] = float(o)
    day = pd.Timedelta(days=1)
    g['open'] = [next((key[k] for k in ((d.date(), int(h), int(a)), ((d - day).date(), int(h), int(a)), ((d + day).date(), int(h), int(a)))
                       if k in key), np.nan) for d, h, a in zip(g.date, g.home_score, g.away_score)]
    indoor = g.roof.isin(['dome', 'closed'])
    out = ~indoor
    wind, temp = pd.to_numeric(g.wind, errors='coerce'), pd.to_numeric(g.temp, errors='coerce')
    g['indoor'] = indoor.astype(float)                       # unknown outdoor weather counts as an ordinary outdoor day
    g['wind'] = np.where(out, wind.fillna(wind[out].median()), 0.0)
    g['cold'] = np.where(out, (45 - temp.fillna(60)).clip(lower=0), 0.0)
    g = g.sort_values(['date', 'game_id']).reset_index(drop=True)
    hist, flag = {}, []
    for r in g.itertuples():
        k = 0
        for t, q in ((r.home_team, r.home_qb_id), (r.away_team, r.away_qb_id)):
            h = hist.setdefault((r.season, t), [])
            if len(h) >= 3 and q == q:
                k += q != pd.Series(h[-8:]).mode().iloc[0]
            h.append(q)
        flag.append(float(k))
    g['backups'] = flag
    return g


def stage1(args):
    yr, g, tg, final_prev = args
    start, rows = g.date.min(), []
    for wk in sorted(g.week.unique()):
        x = g[g.week == wk]
        asof = x.date.min()
        pw = v2.PRIOR_W * 0.5 ** ((asof - start).days / v2.PRIOR_FADE) if final_prev else 0.0
        fit = {s: v2.fit_stat(tg, v2.TEAMS, asof, s, np.concatenate(final_prev[s]) * 0.5 if final_prev else None, pw) for s in STATS}
        if final_prev and not (tg.date < asof).any():     # Week 1: last season's ratings, as the live code does (fixed 2026-12-21)
            fit = {s: (final_prev[s][0] * 0.5, final_prev[s][1] * 0.5) for s in STATS}
        ix = {t: i for i, t in enumerate(v2.TEAMS)}
        for r in x.itertuples():
            h, a = ix[r.home_team], ix[r.away_team]
            rows.append({'game_id': r.game_id, **{s: fit[s][0][h] + fit[s][0][a] - fit[s][1][h] - fit[s][1][a] for s in STATS}})
    return rows


def finals(args):
    yr, g, tg = args
    end = g.date.max() + pd.Timedelta(days=1)
    return yr, {s: v2.fit_stat(tg, v2.TEAMS, end, s) for s in STATS}


def ridge(X, y, Z):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    A = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    reg = np.diag([0.0] + [LAM] * X.shape[1])
    b = np.linalg.solve(A.T @ A + reg, A.T @ y)
    return np.column_stack([np.ones(len(Z)), (Z - mu) / sd]) @ b, dict(b=b, sd=sd)


def frame():
    """(every game with the points-only total and both teams' stat sums, team games, schedule), from earlier games only."""
    g = load()
    tg = pd.read_csv(f'{DATA}/research_cache/nflm_team_games.csv')
    for c in ('team', 'opp'):
        tg[c] = tg[c].replace(v2.FIX)
    tg = tg.merge(g[['game_id', 'date', 'neutral']], on='game_id')
    have = set(tg.game_id)
    yrs = sorted(g.season.unique())
    by = {y: (g[(g.season == y) & g.game_id.isin(have)], tg[tg.season == y]) for y in yrs}
    with ProcessPoolExecutor(6) as ex:
        fin = dict(ex.map(finals, [(y, *by[y]) for y in yrs]))
        st = pd.DataFrame([r for rows in ex.map(stage1, [(y, *by[y], fin.get(y - 1)) for y in yrs]) for r in rows])
    base = tt.walk_forward(pd.DataFrame({'game_id': g.game_id, 'date': g.gameday, 'season': g.season, 'home': g.home_team, 'away': g.away_team,
                                         'hp': g.home_score, 'ap': g.away_score, 'neutral': g.neutral}), 'nfl')[['game_id', 'ours']]
    d = g.merge(base, on='game_id').merge(st, on='game_id')
    d['y'] = d.home_score + d.away_score
    d = d.dropna(subset=['total_line'] + STATS)
    return d, tg, g


def main():
    d, tg, g = frame()
    yrs = sorted(d.season.unique())
    d['current'], coef = d.ours, {}
    for v, cols in VARIANTS.items():
        d[v] = np.nan
        for s in range(FIRST, max(yrs) + 1):
            tr, te = d[d.season < s], d.season == s
            z = d.loc[te, ['ours'] + cols].copy()
            if v in ('chk_fcst', 'nq_fcst'):
                z['wind'] = np.where(d.loc[te, 'indoor'] == 1, 0, (z['wind'] + np.random.default_rng(s).normal(0, 5, len(z))).clip(lower=0))
            d.loc[te, v], c = ridge(tr[['ours'] + cols].to_numpy(float), tr.y.to_numpy(float), z.to_numpy(float))
            if s == max(yrs):
                coef[v] = {k: round(float(b), 2) for k, b in zip(['ours'] + cols, c['b'][1:])}
    d = d[d.season >= FIRST]
    rng, out = np.random.default_rng(7), {}
    wk = d.season.astype(str) + '_' + d.week.astype(str)
    early = d.season < SPLIT
    print(f"{len(d)} games; openers for {d.open.notna().sum()}")
    print(f"{'':9}{'miss':>7}{'early':>7}{'late':>7}{'better by (95%)':>24}{'to close':>10}{'real share v open (se)':>24}")
    for v in ['current', *VARIANTS, 'open', 'total_line']:
        e = (d[v] - d.y).abs()
        gain = ((d.current - d.y).abs() - e)
        s = gain.groupby(wk).agg(['sum', 'count']).to_numpy()
        pick = rng.integers(0, len(s), (4000, len(s)))
        bs = s[pick, 0].sum(1) / s[pick, 1].sum(1)
        lo, hi = np.nanpercentile(bs, [2.5, 97.5])
        o = d.dropna(subset=['open'])
        gap, res = o[v] - o.open, o.y - o.open
        if v not in ('open',):
            b = float((gap * res).sum() / (gap ** 2).sum())
            se = float(np.sqrt(((res - b * gap) ** 2).sum() / (len(o) - 1) / (gap ** 2).sum()))
        else:
            b = se = float('nan')
        ok = v in VARIANTS and gain[early].mean() > 0 and gain[~early].mean() > 0 and lo > 0
        out[v] = {'miss': round(e.mean(), 3), 'early': round(e[early].mean(), 3), 'late': round(e[~early].mean(), 3), 'gain': round(gain.mean(), 3),
                  'lo': round(lo, 3), 'hi': round(hi, 3), 'to_close': round((d[v] - d.total_line).abs().mean(), 2), 'share': round(b, 3), 'share_se': round(se, 3), 'pass': bool(ok)}
        r = out[v]
        print(f"{v:11}{r['miss']:7.2f}{r['early']:7.2f}{r['late']:7.2f}{r['gain']:9.3f} ({r['lo']:+.3f}..{r['hi']:+.3f}){r['to_close']:8.2f}{r['share']:12.2f} ({r['share_se']:.2f}) {'PASS' if ok else ''}")
    m = lambda c: (d[c] - d.y).abs().groupby(d.season).mean()
    print(pd.DataFrame({c: m(c) for c in ('current', 'stats', 'nq_fcst', 'chk_nowx', 'open', 'total_line')}).round(2).to_string())
    print('average error (ours - actual):', {c: round(float((d[c] - d.y).mean()), 2) for c in ('current', 'stats', 'total_line')}, 'spread of our totals:', {c: round(float(d[c].std()), 2) for c in ('current', 'stats', 'total_line')})
    b = d.dropna(subset=['open'])
    for c in ('current', 'chk_nowx', 'chk_fcst'):
        for gap in (3, 4):
            q = b[((b[c] - b.open).abs() >= gap) & (b.y != b.open)]
            w = (np.sign(q[c] - q.open) == np.sign(q.y - q.open)).mean()
            q2 = b[((b[c] - b.total_line).abs() >= gap) & (b.y != b.total_line)]
            print(f'{c} side at {gap}+ pts: vs opener {w:.3f} of {len(q)}, vs close {(np.sign(q2[c] - q2.total_line) == np.sign(q2.y - q2.total_line)).mean():.3f} of {len(q2)}')
    print('weights, points per 1 sd:', json.dumps(coef['all']))
    d[['game_id', 'season', 'week', 'date', 'y', 'open', 'total_line', 'current', *VARIANTS]].to_csv(f'{DATA}/research_cache/nfl_totals_preds.csv' if '--save' in sys.argv else os.devnull, index=False)
    json.dump({'n': len(d), 'rows': out, 'weights': coef}, open('nfl_totals_test.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
