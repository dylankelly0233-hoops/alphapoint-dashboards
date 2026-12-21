"""
nfl_qb_value_test.py (research, 2026-12-21)
Dylan: "Start on the per-quarterback values, only implement if we are confident it is correct ... not in the rating but as
part of the explanation." The cards say a backup QB is worth "about 2.5 points, more or less depending on the player".
The Research Assistant explains why the MARKET differs from us, so the question here is: when a backup makes his first
start, does a value built from how good the two quarterbacks are predict how far the market moves the line better than
one flat size?

PRE-REGISTERED before the first run (2026-12-21):
  * Games: nflverse games.csv, regular season and playoffs, 2008-2026, with a closing spread and both starting QB ids.
  * Market expectation: before each week, team ratings fit by ridge (lambda 1.0) to the closing spreads of the previous
    40 weeks of games (any season), each game weighted 0.5 ** (weeks ago / 8), spread = r_home - r_away + hfa * (not neutral).
    residual = closing spread - expected spread (home view). From a team's side: + = market likes the team more than usual.
  * A QB change: the team's starter differs from its regular QB (most starts in its previous 8 games, at least 3 known)
    AND the regular started the team's previous game (the backup's first start in this run, so earlier backup starts are
    not already in the market's ratings). Games where both teams change QB are left out.
  * QB efficiency before a game = EPA per play ((passing + rushing EPA) / (attempts + sacks + carries)) over his previous 20
    games with 5+ plays, any team, shrunk toward -0.05 with the weight of 300 plays (as nfl_qb_quality_test.py).
    delta = backup's efficiency - regular's.
  * Model A (today): predicted team-side residual = a (the flat size, fit on earlier seasons).
    Model B: predicted = a + b * delta (least squares on earlier seasons). Walk-forward: each test season uses only the
    seasons before it (training starts 2008).
  * Judged on 2012-2026 by mean absolute miss of the team-side residual. Use B in the explanations only if it beats A in
    both 2012-2018 and 2019-2026, AND the 95% bootstrap interval of (A miss - B miss) over all test games is above 0.
Run: python nfl_qb_value_test.py  (writes reports/nfl_qb_value_test.json)
"""
import json

import numpy as np
import pandas as pd

from nfl_qb_quality_test import qb_games, FIX, N_GAMES, PRIOR, K

LOOKBACK, MIN_PRIOR = 8, 3
WINDOW, HALF, RIDGE = 40, 8.0, 1.0
FIRST, HALVES = 2012, ((2012, 2018), (2019, 2026))


def load_games():
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[(g.season >= 2007) & g.spread_line.notna() & g.home_qb_id.notna() & g.away_qb_id.notna()].copy()
    for c in ('home_team', 'away_team'):
        g[c] = g[c].replace(FIX)
    g['neutral'] = (g.location == 'Neutral').astype(int)
    g['t'] = g.season * 100 + g.week          # time index, week within season
    g = g.sort_values(['season', 'week', 'gameday']).reset_index(drop=True)
    # a running week number across seasons, for the decay
    wk = {k: i for i, k in enumerate(sorted(set(zip(g.season, g.week))))}
    g['w'] = [wk[(s, w)] for s, w in zip(g.season, g.week)]
    return g


def residuals(g):
    """Closing spread minus the market's own expectation from earlier games' closing spreads (home view)."""
    teams = sorted(set(g.home_team) | set(g.away_team))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    out = np.full(len(g), np.nan)
    for w in sorted(g.w.unique()):
        past = g[(g.w < w) & (g.w >= w - WINDOW)]
        if len(past) < 150:
            continue
        wt = 0.5 ** ((w - past.w.to_numpy()) / HALF)
        X = np.zeros((len(past), n + 1))
        X[np.arange(len(past)), past.home_team.map(ix)] = 1
        X[np.arange(len(past)), past.away_team.map(ix)] = -1
        X[:, n] = 1 - past.neutral.to_numpy()
        y = past.spread_line.to_numpy(float)
        A = X.T @ (X * wt[:, None]) + RIDGE * np.diag([1] * n + [0])
        beta = np.linalg.solve(A, X.T @ (y * wt))
        cur = g.index[g.w == w]
        r = g.loc[cur]
        exp = beta[r.home_team.map(ix)] - beta[r.away_team.map(ix)] + beta[n] * (1 - r.neutral)
        out[cur] = r.spread_line.to_numpy(float) - exp.to_numpy()
    return out


def changes(g):
    """Team-side rows for a backup's first start: team, season, week, backup, regular, residual."""
    rows, hist = [], {}
    for r in g.itertuples():
        both = []
        for side in ('home', 'away'):
            team, qb = getattr(r, f'{side}_team'), getattr(r, f'{side}_qb_id')
            prev = hist.get(team, [])[-LOOKBACK:]
            reg = None
            if len(prev) >= MIN_PRIOR:
                c = pd.Series(prev).value_counts()
                reg = c.index[0] if c.iloc[0] > (c.iloc[1] if len(c) > 1 else 0) else None
            if reg and qb != reg and prev[-1] == reg:
                both.append((side, team, qb, reg))
        if len(both) == 1 and r.res == r.res:
            side, team, qb, reg = both[0]
            rows.append({'season': r.season, 'week': r.week, 'team': team, 'backup': qb, 'regular': reg,
                         'res': r.res if side == 'home' else -r.res, 'game': r.game_id})
        hist.setdefault(r.home_team, []).append(r.home_qb_id)
        hist.setdefault(r.away_team, []).append(r.away_qb_id)
    return pd.DataFrame(rows)


def efficiency(q):
    """{player_id: [((season, week), eff entering the NEXT game)]}, from his last N_GAMES games, shrunk."""
    out = {}
    for pid, x in q.groupby('player_id'):
        e, p = x.epa.to_numpy(), x.plays.to_numpy()
        keys = list(zip(x.season, x.week))
        vals = []
        for i in range(len(x)):
            lo = max(0, i - N_GAMES + 1)
            pe, pp = e[lo:i + 1].sum(), p[lo:i + 1].sum()
            vals.append((keys[i], (pe + PRIOR * K) / (pp + K)))
        out[pid] = vals
    return out


def eff_before(eff, pid, season, week):
    best = PRIOR
    for k, v in eff.get(pid, []):
        if k < (season, week):
            best = v
        else:
            break
    return best


def main():
    g = load_games()
    g['res'] = residuals(g)
    c = changes(g)
    q = qb_games()
    eff = efficiency(q)
    c['delta'] = [eff_before(eff, b, s, w) - eff_before(eff, r, s, w) for b, r, s, w in zip(c.backup, c.regular, c.season, c.week)]
    c = c[c.season >= 2008].reset_index(drop=True)
    pa, pb = np.full(len(c), np.nan), np.full(len(c), np.nan)
    fits = {}
    for s in range(FIRST, int(c.season.max()) + 1):
        tr, te = c[c.season < s], c.index[c.season == s]
        if len(te) == 0:
            continue
        a = tr.res.mean()
        b1, b0 = np.polyfit(tr.delta, tr.res, 1)
        pa[te], pb[te] = a, b0 + b1 * c.loc[te, 'delta']
        fits[s] = {'flat': round(a, 2), 'intercept': round(b0, 2), 'per_0.1_epa': round(b1 * 0.1, 2), 'train_n': len(tr)}
    c['ma'], c['mb'] = np.abs(c.res - pa), np.abs(c.res - pb)
    t = c[c.season >= FIRST].dropna(subset=['ma', 'mb'])
    halves = {f'{lo}-{hi}': {'n': int(((t.season >= lo) & (t.season <= hi)).sum()),
                             'flat_miss': round(t[(t.season >= lo) & (t.season <= hi)].ma.mean(), 3),
                             'qb_miss': round(t[(t.season >= lo) & (t.season <= hi)].mb.mean(), 3)} for lo, hi in HALVES}
    d = (t.ma - t.mb).to_numpy()
    rng = np.random.default_rng(7)
    boot = [rng.choice(d, len(d)).mean() for _ in range(5000)]
    lo, hi = np.percentile(boot, [2.5, 97.5])
    passed = all(h['qb_miss'] < h['flat_miss'] for h in halves.values()) and lo > 0
    full_a, (full_b1, full_b0) = c.res.mean(), np.polyfit(c.delta, c.res, 1)
    out = {'n': int(len(t)), 'halves': halves, 'gain_mean': round(float(d.mean()), 3), 'gain_95': [round(lo, 3), round(hi, 3)],
           'passed': bool(passed), 'all_data_fit': {'flat': round(full_a, 2), 'intercept': round(full_b0, 2),
                                                     'per_0.1_epa': round(full_b1 * 0.1, 2)},
           'delta_spread': {'p10': round(float(c.delta.quantile(.1)), 3), 'p50': round(float(c.delta.median()), 3),
                            'p90': round(float(c.delta.quantile(.9)), 3)},
           'corr_delta_res': round(float(np.corrcoef(c.delta, c.res)[0, 1]), 3), 'fits_by_season': fits}
    json.dump(out, open('reports/nfl_qb_value_test.json', 'w'), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'fits_by_season'}, indent=1))


if __name__ == '__main__':
    main()
