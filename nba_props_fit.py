"""
nba_props_fit.py  (run by hand on GitHub: Actions > 'NBA player projections fit'; needs BALLDONTLIE_API_KEY)
Learns nba_props_model.npz on balldontlie's 2024-25 and 2025-26 box scores, with the design tested on 2026-12-27.
The expected margin comes from our own walk-forward rating of past results, because no past spreads can be used here; live
it is the market spread. Each season is learned without earlier seasons, as in live use. Saves learned numbers only, never
feed rows; the public log shows counts only. Second file (train on 2024-25 alone) is for checking the code, not for use.
"""
import json

import numpy as np
import pandas as pd

import nba_props as N


def gb(q=.5):
    from sklearn.ensemble import HistGradientBoostingRegressor as GB
    return GB(loss='quantile', quantile=q, max_iter=250, learning_rate=.03, max_leaf_nodes=8, min_samples_leaf=100, l2_regularization=5, random_state=1)


def margins(g, half=60, ridge=8.0):
    """Expected home margin of each game from results before its day. g: date, home, away, result (sorted by date)."""
    ts = {t: i for i, t in enumerate(sorted(set(g['home']) | set(g['away'])))}
    h, a, y = g['home'].map(ts).to_numpy(), g['away'].map(ts).to_numpy(), g['result'].to_numpy(float)
    day = g['date'].to_numpy().astype('datetime64[D]').astype(int)
    x = np.zeros((len(g), len(ts) + 1))
    x[np.arange(len(g)), h], x[np.arange(len(g)), a], x[:, -1] = 1, -1, 1
    out = np.full(len(g), np.nan)
    for d in np.unique(day):
        old = (day < d) & (day >= d - 365)
        if old.sum() < 200:
            continue
        w = .5 ** ((d - day[old]) / half)
        r = np.linalg.solve((x[old] * w[:, None]).T @ x[old] + np.diag([ridge] * len(ts) + [.01]), (x[old] * w[:, None]).T @ y[old])
        out[day == d] = x[day == d] @ r
    return out


def put(z, name, m):
    n, off, root = [], 0, []
    for (t,) in m._predictors:
        t = t.nodes
        root.append(off)
        n.append(np.c_[np.where(t['is_leaf'], -1, t['feature_idx'].astype(int)), t['num_threshold'], t['missing_go_to_left'],
                       t['left'].astype(int) + off, t['right'].astype(int) + off, t['value']])
        off += len(t)
    n = np.vstack(n)
    for i, (k, d) in enumerate((('feat', 'int16'), ('thr', 'float64'), ('miss', 'int8'), ('left', 'int32'), ('right', 'int32'), ('val', 'float32'))):
        z[f'{name}|{k}'] = n[:, i].astype(d)
    z[f'{name}|root'], z[f'{name}|base'] = np.array(root, 'int32'), np.array(float(np.ravel(m._baseline_prediction)[0]))


def train(f):
    """f: features of the training games (played rows) -> everything project() needs."""
    d, z = N.who_counts(f).reset_index(drop=True), {}
    fold, pm = pd.factorize(d['date'].dt.to_period('M'))[0] % 5, pd.Series(0., index=d.index)
    for k in range(5):                                 # each part's minutes from a model that did not see it
        a, b = d[fold != k], d[fold == k]
        pm[b.index] = np.clip(N.mbase(b) + gb().fit(a[N.MIN_X], a['minutes'] - N.mbase(a)).predict(b[N.MIN_X]), 0, 48)
    put(z, 'minutes', gb().fit(d[N.MIN_X], d['minutes'] - N.mbase(d)))
    for s in N.STATS:
        e = N.with_minutes(d, pm, s)
        for q in (50, 10, 90):
            put(z, f'{s}{q}', gb(q / 100).fit(e[N.X[s]], e[s] - N.sbase(e, s)))
    ks = np.arange(.8, 1.1001, .01)
    z['mult'] = np.array(json.dumps({b: {s: round(float(min(ks, key=lambda k: (d[s] - k * d[f'{b}_{s}']).abs().mean())), 2) for s in N.ALL} for b in ('sa', 'l10')}))
    return z


def main():
    import nba_weights_fit as w
    g = pd.concat([w.results(y) for y in (2023, 2024, 2025)]).sort_values(['date', 'game_id']).reset_index(drop=True)
    g['date'] = pd.to_datetime(g['date'])
    g['m'] = margins(g)
    side = pd.concat([g.assign(team=g['home'], opp=g['away'], h=1, mar=g['m']), g.assign(team=g['away'], opp=g['home'], h=0, mar=-g['m'])])
    side = side[['game_id', 'season', 'date', 'team', 'opp', 'h', 'mar']].rename(columns={'h': 'home'})
    w.STATS = ['pts', 'oreb', 'dreb', 'ast', 'tpm', 'tpa', 'fga', 'fta', 'pf']
    fs = {}
    for y in (2024, 2025):
        p = w.players(y).merge(side, on=['game_id', 'team'])
        p['reb'] = p['oreb'] + p['dreb']
        fs[y] = N.features(p[['game_id', 'season', 'date', 'team', 'opp', 'home', 'mar', 'pid', 'pf'] + N.RAW], {})
        print(y, 'games', p['game_id'].nunique(), 'rows', len(p), 'players who count', len(N.who_counts(fs[y])))
    np.savez_compressed('nba_props_model.npz', **train(pd.concat(fs.values())))
    np.savez_compressed('nba_props_check.npz', **train(fs[2024]))
    print('saved')


if __name__ == '__main__':
    main()
