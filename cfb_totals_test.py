"""
cfb_totals_test.py (research, 2026-12-21, Dylan: "test the same upgrade on college football totals")
The NFL upgrade (nfl_totals_test.py) on college football, FBS vs FBS, from saved CFBD files (no API calls).

Walk-forward. Stage 1: the live points-only total (totals.py) plus opponent-adjusted offense and defense per stat
(cfb_model.fit_stat, the live rating's frozen settings) from earlier games only, starting from half of last season's final.
Stage 2: ridge on the actual total, trained on EARLIER SEASONS only.

FIXED BEFORE THE FIRST RUN:
  current   the live model, untouched
  recal     intercept + slope on the live number
  stats     recal + both teams' efficiency (ppa, sr), pace (rushes + pass attempts) and pass share of plays
  Settings: ridge 50 on standardized inputs; scored on 2019-2026; halves 2019-22 / 2023-26.
  PASS = smaller average miss than 'current' in BOTH halves, and the 95% range of the improvement (bootstrap by week) above zero.
  BUILD 'stats' only if it passes and also beats 'recal' in both halves; otherwise 'recal' if that passes.
  Left out from the start: weather (added nothing to the NFL total with a realistic forecast) and quarterbacks (Dylan's rule).

SECOND ROUND, 2026-12-21 ("fix the college totals running high and retest"). 'stats' ran 0.87 high: its intercept holds the scoring
level of the training seasons, and college scoring has fallen since. Same games as round one, so this is a second look at them.
FIXED BEFORE THE RUN:
  level     'stats' measured from the live model's own current average game (L): actual - L ~ (live - L) + the same stats, same ridge
  PASS = round one's rule against 'current', AND average error within 0.5 points in both halves, AND smaller miss than 'recal' in
  both halves, AND overall miss no worse than 'stats'. One version only; nothing else gets tried if it fails.
Run: CFB_DATA=<folder with research_cache> python cfb_totals_test.py
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import cfb_model as cm
import totals as tt

DATA = os.environ.get('CFB_DATA', '.') + '/research_cache'
YEARS = range(2016, 2027)
STATS = ['ppa', 'sr', 'plays', 'pshare']
SET = {'HL': 70, 'RIDGE': 3.0}
PRIOR_W, PRIOR_FADE, CARRY, LAM, FIRST, SPLIT = 8.0, 35, 0.5, 50.0, 2019, 2023
VARIANTS = {'recal': [], 'stats': STATS}


def load(yr):
    d = json.load(open(f'{DATA}/cfbm_{yr}.json'))
    g = cm.parse_games(d['games']).dropna(subset=['homePoints', 'awayPoints'])
    g['season'], g['close'], g['open'] = yr, np.nan, np.nan
    ln = pd.DataFrame(d.get('lines') or [], columns=['id', 'provider', 'overUnder']).dropna(subset=['overUnder'])
    if len(ln):
        ln['p'] = ln.provider.str.lower().map({'consensus': 0, 'bovada': 1, 'draftkings': 2}).fillna(9)
        g['close'] = g.id.map(ln.sort_values('p', kind='stable').drop_duplicates('id').set_index('id').overUnder)
    p = f'{DATA}/cfb_totals_{yr}.csv'
    if os.path.exists(p):
        t = pd.read_csv(p).drop_duplicates(['date', 'home', 'away']).set_index(['date', 'home', 'away'])
        k = pd.MultiIndex.from_arrays([g.startDate.str[:10], g.homeTeam, g.awayTeam])
        g['close'] = pd.Series(t.close.reindex(k).to_numpy(), g.index).fillna(g.close)
        g['open'] = t.open.reindex(k).to_numpy()
    adv = cm.parse_adv(json.load(open(f'{DATA}/cfbm_adv_{yr}.json'))).drop(columns='plays')
    b = pd.DataFrame(json.load(open(f'{DATA}/cfbm_box_{yr}.json'))).drop_duplicates(['game_id', 'team'])
    ru, pa = b.rushingAttempts.map(cm._num), b.completionAttempts.map(cm._split2)
    b = b[['game_id', 'team']].assign(plays=ru + pa, pshare=pa / (ru + pa))
    return g.sort_values(['date', 'id']), adv.merge(b, on=['game_id', 'team'], how='left')


def _teams(g):
    return sorted(set(g.homeTeam) | set(g.awayTeam))


def finals(args):
    yr, g, adv = args
    t, end = _teams(g), g.date.max() + pd.Timedelta(days=1)
    return yr, {s: tuple(dict(zip(t, x)) for x in cm.fit_stat(g, adv, t, end, s, None, 0.0, SET)) for s in STATS}


def stage1(args):
    yr, g, adv, last = args
    t, start, rows = _teams(g), g.date.min(), []
    ix = {x: i for i, x in enumerate(t)}
    prior = {s: np.array([last[s][j].get(x, 0.0) * CARRY for j in (0, 1) for x in t]) for s in STATS} if last else None
    monday = g.date - pd.to_timedelta((g.date.dt.dayofweek - 1) % 7, unit='D')       # refit once a week, Tuesday to Monday
    for wk, x in g.groupby(monday):
        asof = x.date.min()
        pw = PRIOR_W * 0.5 ** ((asof - start).days / PRIOR_FADE) if prior else 0.0
        if prior and not (g.date < asof).any():
            fit = {s: (prior[s][:len(t)], prior[s][len(t):]) for s in STATS}
        else:
            fit = {s: cm.fit_stat(g, adv, t, asof, s, prior[s] if prior else None, pw, SET) for s in STATS}
        for r in x.itertuples():
            h, a = ix[r.homeTeam], ix[r.awayTeam]
            rows.append({'id': r.id, 'wk': f'{yr}_{wk:%m%d}', **{s: fit[s][0][h] + fit[s][0][a] - fit[s][1][h] - fit[s][1][a] for s in STATS}})
    return rows


def ridge(X, y, Z):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    A = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    b = np.linalg.solve(A.T @ A + np.diag([0.0] + [LAM] * X.shape[1]), A.T @ y)
    return np.column_stack([np.ones(len(Z)), (Z - mu) / sd]) @ b, {'b': b, 'sd': sd, 'mu': mu}


def _base(g):
    """The live points-only total plus L, the average game it assumes that day (the live card's 'average')."""
    solve, seen = tt._solve, {}

    def spy(past, idx, day, *a):
        q, n = solve(past, idx, day, *a), len(idx)
        seen[pd.Timestamp(day)] = (2 * (q[2 * n] + q[:n].mean() + q[n:2 * n].mean()), 2 * q[2 * n])
        return q
    tt._solve = spy
    w = tt.walk_forward(pd.DataFrame({'id': g.id, 'date': g.date.dt.strftime('%Y-%m-%d'), 'season': g.season, 'home': g.homeTeam, 'away': g.awayTeam,
                                         'hp': g.homePoints, 'ap': g.awayPoints, 'neutral': g.neutral}), 'cfb')
    tt._solve = solve
    days, L = sorted(seen), []
    for day, season in zip(w.date, w.season):
        k = max(x for x in days if x <= day)
        L.append(seen[k][0] if k >= w.date[w.season == season].min() else seen[k][1])      # before the first fit: last season's level
    return w.assign(L=L)[['id', 'ours', 'L']]


def frame():
    with ProcessPoolExecutor(6) as ex:
        data = dict(zip(YEARS, ex.map(load, YEARS)))
        g = pd.concat([data[y][0] for y in YEARS], ignore_index=True)
        base = ex.submit(_base, g[['id', 'date', 'season', 'homeTeam', 'awayTeam', 'homePoints', 'awayPoints', 'neutral']])
        fin = dict(ex.map(finals, [(y, *data[y]) for y in YEARS]))
        st = pd.DataFrame([r for rows in ex.map(stage1, [(y, *data[y], fin.get(y - 1)) for y in YEARS]) for r in rows])
        d = g.merge(base.result(), on='id').merge(st, on='id')
    d['y'] = d.homePoints + d.awayPoints
    return d.dropna(subset=['ours'] + STATS), data, fin


def main():
    d, _, _ = frame()
    d = d.rename(columns={'ours': 'current'}).assign(ours=lambda x: x.current)
    coef = {}
    for v, cols in VARIANTS.items():
        d[v] = np.nan
        for s in range(FIRST, max(YEARS) + 1):
            tr, te = d[d.season < s], d.season == s
            d.loc[te, v], c = ridge(tr[['ours'] + cols].to_numpy(float), tr.y.to_numpy(float), d.loc[te, ['ours'] + cols].to_numpy(float))
        coef[v] = {k: round(float(b), 2) for k, b in zip(['ours'] + cols, c['b'][1:])}
    d['level'], cols = np.nan, ['ours'] + STATS
    z = d[cols].assign(ours=d.ours - d.L)
    for s in range(FIRST, max(YEARS) + 1):
        tr, te = d.season < s, d.season == s
        d.loc[te, 'level'], c = ridge(z[tr].to_numpy(float), (d.y - d.L)[tr].to_numpy(float), z[te].to_numpy(float))
        d.loc[te, 'level'] += d.L[te]
    coef['level'] = {k: round(float(b), 2) for k, b in zip(cols, c['b'][1:])}
    names = [*VARIANTS, 'level']
    d = d[(d.season >= FIRST) & d.close.notna()]
    rng, out, early = np.random.default_rng(7), {}, d.season < SPLIT
    boot = lambda x: (lambda s, k: np.percentile(s[k, 0].sum(1) / s[k, 1].sum(1), [2.5, 97.5]))(
        x.groupby(d.wk).agg(['sum', 'count']).to_numpy(), rng.integers(0, d.wk.nunique(), (4000, d.wk.nunique())))
    miss = lambda v: (d[v] - d.y).abs()
    print(f'{len(d)} games {d.season.value_counts().sort_index().to_dict()}; openers for {d.open.notna().sum()}')
    print(f"{'':9}{'miss':>7}{'early':>7}{'late':>7}{'better by (95%)':>24}{'to close':>10}{'real share v open (se)':>24}")
    o = d[d.open.notna()]
    for v in ['current', *names, 'close']:
        e, gain = miss(v), miss('current') - miss(v)
        lo, hi = boot(gain)
        gap, res = o[v] - o.open, o.y - o.open
        b = float((gap * res).sum() / (gap ** 2).sum())
        se = float(np.sqrt(((res - b * gap) ** 2).sum() / (len(o) - 1) / (gap ** 2).sum()))
        ok = v in names and gain[early].mean() > 0 and gain[~early].mean() > 0 and lo > 0
        out[v] = {'miss': round(e.mean(), 3), 'early': round(e[early].mean(), 3), 'late': round(e[~early].mean(), 3), 'gain': round(gain.mean(), 3), 'lo': round(lo, 3),
                  'hi': round(hi, 3), 'to_close': round((d[v] - d.close).abs().mean(), 2), 'share': round(b, 3), 'share_se': round(se, 3), 'pass': bool(ok)}
        r = out[v]
        print(f"{v:9}{r['miss']:7.2f}{r['early']:7.2f}{r['late']:7.2f}{r['gain']:9.3f} ({r['lo']:+.3f}..{r['hi']:+.3f}){r['to_close']:8.2f}{r['share']:12.2f} ({r['share_se']:.2f}) {'PASS' if ok else ''}")
    x = miss('recal') - miss('stats')
    print('stats over recal: early %.3f late %.3f, 95%% %s' % (x[early].mean(), x[~early].mean(), boot(x).round(3)))
    print(pd.DataFrame({v: miss(v).groupby(d.season).mean() for v in ['current', *names, 'close']}).round(2).to_string())
    print('opener miss (games with one):', round((o.open - o.y).abs().mean(), 2), {v: round((o[v] - o.y).abs().mean(), 2) for v in ['current', *names, 'close']})
    wn = d.groupby('season').date.transform('min')
    ph = pd.cut((d.date - wn).dt.days, [-1, 34, 98, 200], labels=['weeks 1-5', 'weeks 6-14', 'late + bowls'])
    print(pd.DataFrame({v: miss(v).groupby(ph, observed=True).mean() for v in ['current', *names, 'close']}).assign(n=ph.value_counts()).round(2).to_string())
    print('average error (ours - actual)', {v: round(float((d[v] - d.y).mean()), 2) for v in ['current', *names, 'close']}, 'spread', {v: round(float(d[v].std()), 1) for v in ['current', *names, 'close']})
    print('average error, early / late', {v: (round(float((d[v] - d.y)[early].mean()), 2), round(float((d[v] - d.y)[~early].mean()), 2)) for v in ['current', *names, 'close']})
    print('average error by season', (d.level - d.y).groupby(d.season).mean().round(2).to_dict(), 'L', d.L.groupby(d.season).mean().round(1).to_dict())
    b, x = {v: ((d[v] - d.y)[early].mean(), (d[v] - d.y)[~early].mean()) for v in names}, miss('stats') - miss('level')
    print('level over stats: %.3f, 95%% %s' % (x.mean(), boot(x).round(3)))
    r = out['level']
    ok = r['pass'] and max(map(abs, b['level'])) <= 0.5 and r['early'] < out['recal']['early'] and r['late'] < out['recal']['late'] and r['miss'] <= out['stats']['miss']
    out['level']['pass'] = bool(ok)
    print('LEVEL', 'PASSES' if ok else 'FAILS', 'the second-round rule')
    for v in ('current', 'stats', 'level'):
        q = d[((d[v] - d.close).abs() >= 4) & (d.y != d.close)]
        print(f'{v} side at 4+ pts from the close: {(np.sign(q[v] - q.close) == np.sign(q.y - q.close)).mean():.3f} of {len(q)}')
    print('weights, points per 1 sd:', coef)
    json.dump({'n': len(d), 'rows': out, 'weights': coef}, open('cfb_totals_test.json', 'w'), indent=1)
    if '--save' in sys.argv:
        d[['id', 'season', 'wk', 'date', 'homeTeam', 'awayTeam', 'y', 'open', 'close', 'current', *names]].to_csv(f'{DATA}/cfb_totals_preds.csv', index=False)


if __name__ == '__main__':
    main()
