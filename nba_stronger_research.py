"""
nba_stronger_research.py  (research only, not used by the site; needs the git-ignored research files)
Can player availability beat the live NBA line (market_rating.py)? Rules were fixed before the first holdout run and are
repeated in reports/nba_stronger_model_2026-12-06.md. Prints summaries only.
Run: python nba_stronger_research.py
"""
import json

import numpy as np
import pandas as pd

B2B_H, B2B_A = 1.7, 1.9
SHRINK, MIN_ROT = 300, 12
KEEP_STATUS = ('ACTUAL', 'PRIOR', 'LAST')
W = {k: v for k, v in json.load(open('nba_box_value.json'))['weights'].items() if k != 'home'}


def games():
    g = pd.read_csv('research_cache/pro/nba_games.csv')
    g = g[(g.stype == 2) & g.season.between(2020, 2025)].copy()
    g['date'] = pd.to_datetime(g.start, utc=True).dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')
    g['result'], g['close'], g['open'] = g.hs - g['as'], g.spread_home, np.nan
    g = g.rename(columns={'gid': 'game_id'})
    c = ['season', 'game_id', 'date', 'home', 'away', 'result', 'neutral', 'close', 'open']
    g = pd.concat([g[c]] + [pd.read_csv(f'bt_nba_{y}.csv').assign(season=y)[c] for y in (2026, 2027)])
    ok = g.home.map(g.home.value_counts()) > 60                  # drops All-Star teams
    g = g[ok & g.result.notna()].sort_values(['date', 'game_id']).reset_index(drop=True)
    g['day'] = pd.to_datetime(g.date).values.astype('datetime64[D]').astype(int)
    played = set(zip(g.home, g.day)) | set(zip(g.away, g.day))
    g['b2b'] = [B2B_A * ((a, d - 1) in played) - B2B_H * ((h, d - 1) in played) for h, a, d in zip(g.home, g.away, g.day)]
    return g


def boxes():
    pb = pd.concat([pd.read_csv(f'research_cache/nba_pbox_{y}.csv') for y in (2025, 2026, 2027)])
    ids = dict(zip(pb.player, pb.pid))
    live = pd.read_csv('nbav_pstats_2027.csv')                    # the few 2026-27 games the research file lacks
    live = live[~live.game_id.isin(pb.game_id)].copy()
    live['pid'] = [ids.get(p, p) for p in live.player]
    pb = pd.concat([pb, live])
    pb = pb[pb.minutes > 0].copy()
    pb['val'] = sum(w * pb[s].fillna(0) for s, w in W.items())
    pb['p'] = pd.factorize(pb.pid.astype(str))[0]
    return pb


class Avail:
    """Player values by day (earlier games only) and who played for each team in each game."""
    def __init__(self, g, pb):
        P = pb.p.max() + 1
        by = {k: (d.p.values, d.val.values, d.minutes.values) for k, d in pb.groupby(['game_id', 'team'])}
        s = g[g.season >= 2025]
        self.V, self.pres, self.prev = {}, {}, {}
        val, mins, rec, last = np.zeros(P), np.zeros(P), [[] for _ in range(P)], {}
        usual = np.zeros(P)
        miss = 0
        for day, dg in s.groupby('day', sort=True):
            a = mins > 0
            if a.any():
                low = a & (mins <= np.percentile(mins[a], 40))
                repl = val[low].sum() / mins[low].sum()
                v = ((val + repl * SHRINK) / (mins + SHRINK) - repl) * usual
                v[usual < MIN_ROT] = 0
            else:
                v = np.zeros(P)
            self.V[day] = v
            for r in dg.itertuples():
                for t in (r.home, r.away):
                    k = (r.Index, t)
                    old = last.get((r.season, t))
                    b = by.get((r.game_id, t))
                    if b is None:
                        miss += 1
                        now = old if old is not None else np.zeros(P, bool)
                    else:
                        now = np.zeros(P, bool)
                        now[b[0]] = True
                        np.add.at(val, b[0], b[1])
                        np.add.at(mins, b[0], b[2])
                        for p, m in zip(b[0], b[2]):
                            rec[p] = (rec[p] + [m])[-10:]
                            usual[p] = np.mean(rec[p])
                    self.pres[k], self.prev[k] = now, old
                    last[(r.season, t)] = now
        print('team-games with no player rows (last status carried):', miss, 'of', 2 * len(s))

    def tonight(self, k, mode):
        now, old = self.pres[k], self.prev[k]
        if mode == 'ACTUAL' or old is None:
            return now
        return now | old if mode == 'PRIOR' else old


def walk(g, kind, k=0.0, av=None, modes=('ACTUAL',), seasons=None, hl=None, ks=None):
    """
    Walk-forward home margins. kind 'market' = the live rating, 'own' = scores only with last season's prior.
    ks: several k at once (tuning). Returns g's rows with one column per mode (or per k).
    """
    hl = hl or (10 if kind == 'market' else 90)
    cols = [(m, k) for m in modes] if ks is None else [(modes[0], x) for x in ks]
    out, prev, T = [], None, sorted(set(g.home))
    ix, n = {t: i for i, t in enumerate(T)}, len(T)
    for season, s in g.groupby('season', sort=True):
        h, a = s.home.map(ix).values, s.away.map(ix).values
        X, r = np.zeros((len(s), n + 1)), np.arange(len(s))
        X[r, h], X[r, a] = 1, -1
        X[:, n] = (~s.neutral.astype(bool)).astype(float)
        day, res, c, b2b = s.day.values, s.result.values.astype(float), s.close.values.astype(float), s.b2b.values
        use = av is not None and season >= 2025
        if use:
            PH, PA = (np.array([av.pres[(i, t)] for i, t in zip(s.index, tt)]) for tt in (s.home, s.away))
        y0 = (c + 0.2 * (res - c) if kind == 'market' else res) - b2b
        for d in np.unique(day) if seasons is None or season in seasons else []:
            tr, te = day < d, day == d
            if kind == 'market':
                tr = tr & ~np.isnan(c)
                if d - day[0] < 21 or tr.sum() < 60:
                    continue
            w = 0.5 ** ((d - day[tr]) / hl)
            A = X[tr]
            if kind == 'market':
                lam, pri = np.r_[np.full(n, 0.1), 0.01], np.zeros(n + 1)
            else:
                pw = 20 * 0.5 ** ((d - day[0]) / 42) if prev is not None else 0.0
                lam = np.r_[np.full(n, 3.0 + pw), 5.0]
                pri = np.r_[0.9 * (prev[:n] - prev[:n].mean()) if prev is not None else np.zeros(n), 2.4]
            M = (A * w[:, None]).T @ A + np.diag(lam)
            q = s[te][['season', 'game_id', 'date', 'home', 'away', 'result', 'close', 'open']].copy()
            xtr = 0.0
            if use:
                v = av.V[d]
                sh, sa = PH[tr] @ v, PA[tr] @ v
                num = np.bincount(h[tr], w * sh, n) + np.bincount(a[tr], w * sa, n)
                den = np.bincount(h[tr], w, n) + np.bincount(a[tr], w, n)
                bar = np.divide(num, den, out=np.full(n, np.nan), where=den > 0)
                xtr = (sh - bar[h[tr]]) - (sa - bar[a[tr]])
            for j, (m, kk) in enumerate(cols):
                b = np.linalg.solve(M, (A * w[:, None]).T @ (y0[tr] - kk * xtr) + lam * pri)
                x = 0.0
                if use:
                    x = np.array([np.nan_to_num(av.tonight((i, t), m) @ v - bar[ix[t]]) - np.nan_to_num(av.tonight((i, u), m) @ v - bar[ix[u]])
                                  for i, t, u in zip(s.index[te], s.home[te], s.away[te])])
                q[m if ks is None else kk] = X[te] @ b + b2b[te] + kk * x
                q['x_' + m] = x
            out.append(q)
        if kind == 'own':
            w = 0.5 ** ((day.max() - day) / hl)
            lam = np.r_[np.full(n, 3.0), 5.0]
            prev = np.linalg.solve((X * w[:, None]).T @ X + np.diag(lam), (X * w[:, None]).T @ y0 + lam * np.r_[np.zeros(n), 2.4])
    return pd.concat(out).reset_index(drop=True)


rm = lambda e: float(np.sqrt(np.nanmean(np.square(e))))


def low95(w, n):
    p = w / n
    return (p + 1.92 / n - 1.96 * np.sqrt(p * (1 - p) / n + 0.96 / n / n)) / (1 + 3.84 / n)


def main():
    g = games()
    hold = [2026, 2027]
    base = walk(g, 'market', seasons=hold)
    base = base[base.close.notna()]
    print(f'BASE n={len(base)} vs close {rm(base.ACTUAL - base.close):.3f} miss {abs(base.ACTUAL - base.result).mean():.3f}')
    # blend weight, 2020-21..2022-23, no player data
    z = walk(g, 'market', seasons=[2021, 2022, 2023]).merge(walk(g, 'own', seasons=[2021, 2022, 2023])[['game_id', 'ACTUAL']], on='game_id', suffixes=('', '_own'))
    z = z[z.close.notna()]
    dx = z.ACTUAL_own - z.ACTUAL
    wt = float(np.clip((dx * (z.close - z.ACTUAL)).sum() / (dx * dx).sum(), 0, 1))
    print(f'TUNE blend: weight on independent {wt:.3f} (vs close {rm(z.ACTUAL - z.close):.3f} -> {rm(z.ACTUAL + wt * dx - z.close):.3f}; independent alone {rm(z.ACTUAL_own - z.close):.3f})')
    av = Avail(g, boxes())
    ks = [round(x, 2) for x in np.arange(0, 1.01, 0.1)]
    t = walk(g, 'own', av=av, seasons=[2025], ks=ks)
    t = t[t.date >= '2024-12-01']
    mse = np.array([np.mean((t[x] - t.result) ** 2) for x in ks])
    q = np.polyfit(ks, mse, 2)
    k = float(-q[1] / 2 / q[0])
    print(f'TUNE k on 2024-25 results: {k:.3f} +/- {np.sqrt(mse.min() / len(t) / q[0]):.3f} (n={len(t)}, rmse {mse[0] ** .5:.3f} -> {mse.min() ** .5:.3f}, sd x {t.x_ACTUAL.std():.2f})')
    c1 = walk(g, 'market', k, av, KEEP_STATUS, hold)
    c2 = walk(g, 'own', k, av, KEEP_STATUS, hold)
    c2n = walk(g, 'own', 0, None, seasons=hold)
    m = base.rename(columns={'ACTUAL': 'live'}).drop(columns='x_ACTUAL')
    for nm, c in (('C1', c1), ('C2', c2)):
        m = m.merge(c[['game_id', *KEEP_STATUS]].rename(columns={s: f'{nm} {s}' for s in KEEP_STATUS}), on='game_id')
    m = m.merge(c2n[['game_id', 'ACTUAL']].rename(columns={'ACTUAL': 'own, no players'}), on='game_id')
    for s in KEEP_STATUS:
        m['C3 ' + s] = (1 - wt) * m['C1 ' + s] + wt * m['C2 ' + s]
    m['C3n'] = (1 - wt) * m['live'] + wt * m['own, no players']
    m.to_csv('research_cache/nba_stronger_preds.csv', index=False)
    names = ['live', 'own, no players', 'C3n'] + [f'{c} {s}' for s in ('PRIOR', 'ACTUAL', 'LAST') for c in ('C1', 'C2', 'C3')] + ['close']
    yr = [m[m.season == y] for y in hold]
    print(f'\nHOLDOUT (RMSE vs close / avg miss vs result / RMSE vs open)  both n={len(m)}, 2025-26 n={len(yr[0])}, 2026-27 n={len(yr[1])}')
    for c in names:
        f = lambda d: f'{rm(d[c] - d.close):.3f} {abs(d[c] - d.result).mean():.3f} {rm(d[c] - d.open):.3f}'
        ok = all(rm(d[c] - d.close) < rm(d.live - d.close) and abs(d[c] - d.result).mean() <= abs(d.live - d.result).mean() for d in yr)
        e = abs(m[c] - m.result) - abs(m.live - m.result)
        print(f'  {c:16} | {f(m)} | {f(yr[0])} | {f(yr[1])} | miss change {e.mean():+.3f} +/- {1.96 * e.std() / len(e) ** .5:.3f} | pass {ok and c not in ("live", "close")}')
    print('\nGAPS (PRIOR status): W-L by season, pooled, 95% low; slope of (result-line) on gap')
    for c in ('C1 PRIOR', 'C2 PRIOR', 'C3 PRIOR'):
        for ln in ('open', 'close'):
            gap, e = m[c] - m[ln], m.result - m[ln]
            sl = (gap * e).sum() / (gap ** 2).sum()
            se = np.sqrt(((e - sl * gap) ** 2).mean() / (gap ** 2).sum())
            txt = []
            for th in (2, 3):
                b = (abs(gap) >= th) & (e != 0)
                w = (gap * e > 0)
                txt.append(f'>={th}: ' + ' '.join(f'{int((w & b & (m.season == y)).sum())}-{int((~w & b & (m.season == y)).sum())}' for y in hold)
                           + f' {w[b].mean():.3f} low {low95(w[b].sum(), b.sum()):.3f}')
            print(f'  {c} vs {ln:5} {" | ".join(txt)} | slope {sl:+.2f} +/- {1.96 * se:.2f}')


if __name__ == '__main__':
    main()
