"""
cuts_research.py (research, 2026-12-21; internal, nothing here feeds the site)
Dylan: "do some backtesting on these models and see if different cuts of the data has anything we can add to strategies ... start with
NFL, CFB, and CBB ... any really simple strategies / indicators in other sports like ... Moving the chains".
Not repeated here: stat edges for SIDES in NFL / CFB / CBB (nfl_systems_research, stat_matchup_test), one-way slices of our spread gaps
(segment_test), situations and streaks (system_test, prior_game_systems, new_strategies_research, pro_ and soccer_systems_research).

PRE-REGISTERED: written and committed before any result was seen (only --dry, which prints counts, was run first).
Team form = plain season-to-date average of games before this one. Both teams need: NFL, CFB 3+ games; CBB, NBA, NHL 10+; soccer 5+;
MLB 20+ (starting pitchers 5+ starts). Regular season only for NFL and the ESPN sports. 'Big' / 'high' / 'low' = top or bottom quarter, cut set on the first half only.

PART A, simple stat indicators. Two-sided: the first half picks the direction, the second half has to agree.
  A-sides   back the team with the better number: every game, and big gaps only. NBA (own offense, and net of what it allows): shooting
            (eFG%), points per 100, turnovers, offensive rebounds, free throw rate, 3-point share. NHL net: goals, shots, power-play goals.
            MLB net: runs, hits; tonight's starters' strikeouts minus walks per batter. Soccer (6 leagues) net: goals, shots, shots on target, corners.
  A-totals  a game's number = both offenses plus what both defenses allow. High and low games, over or under.
            NFL EPA, success rate, explosive plays, pass EPA, rush EPA, sacks, early-down success, pass rate over expected, turnovers, plays.
            CFB EPA, success rate, explosiveness, rush EPA, pass EPA, passing downs, standard downs, stuffs, plays, pass share.
            CBB points per 100, eFG%, 3P%, 3-point share, free throw rate, turnovers, offensive rebounds, paint points, tempo.
            NBA the six above plus 3P% and tempo. NHL goals, shots, power-play goals. MLB runs, hits, starters' K-BB. Soccer as above.
PART B, cuts of our models. One direction only: our side, when our number is far enough from the line being bet
  (spreads NFL 2, CFB 3, CBB 4; totals NFL 3, CFB 4, CBB 6: the site's existing gap sizes).
  B-totals  the new NFL and CFB totals: every gap; over; under; days 0-34, 35-83, 84+ of the season; posted total in the top / bottom
            third of its season; the old points-only total is also that far off on the same side. Each vs the opener and the close.
  B-spreads we back: a home dog, road dog, home favorite, road favorite; posted total in the bottom / top third; a simple stat agrees
            (NFL better offensive success rate, CFB better net success rate, CBB worse net 3P%). Each vs the opener and the close.
  both      bets at the close: the line already moved 1+ toward us, or 1+ away from us, since the opener (CBB totals: only these two).
  Seen before writing: the NFL total with QBs won 55.8% vs the opener at 3+ points, so 'every gap, opener' for NFL is not a clean test.
BENCH   NFL, CFB, CBB opener and close; soccer early price and close; NBA, NHL, MLB close only. NHL, MLB, soccer: money returned at real prices.
HALVES  NFL 2006-15 / 2016-26 (Part B totals 2010-17 / 2018-26, spreads 2009-17 / 2018-26). CFB close 2016-20 / 2021-26 (B: 2019-22 / 2023-26), openers
        2021-22 / 2023-26. CBB before / from 2026-01-01. ESPN sports before / after 2022-09-01. Soccer to 2022-23 / after.
BAR     300+ bets; both halves above break-even (52.38%, or a profit); 95% low end >= 51% (or > 0); last 5 seasons with lines above
        break-even; z at or above the luck bar for every test in its part (criteria_audit.luck_bar). CLOSE = 100+ bets, both halves
        above break-even, z >= 1.96, something else missing. Anything that passes is then stress-tested before it is suggested.
Run: CUTS_DATA=<folder with research_cache> python cuts_research.py [--dry]
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
BE = 110 / 210
SPREAD_GAP, TOTAL_GAP = {'nfl': 2, 'cfb': 3, 'cbb': 4}, {'nfl': 3, 'cfb': 4, 'cbb': 6}


# ---------------- engine ----------------
def rec(out, part, sport, name, bench, a, b, early, season, roi=False):
    """a / b = result of betting side A / side B per game (1 / 0, or profit per unit); NaN = no bet. Part B: b is None."""
    a = np.asarray(a, float)
    keep = ~np.isnan(a)
    e, s = np.asarray(early)[keep], np.asarray(season)[keep]
    v, side = a[keep], 'A'
    if b is not None and e.any():
        w = np.asarray(b, float)[keep]
        if np.nanmean(w[e]) > np.nanmean(v[e]):
            v, side = w, 'B'
    n, be = len(v), 0.0 if roi else BE
    r = {'part': part, 'sport': sport, 'test': name, 'bench': bench, 'side': side, 'n': n, 'n_early': int(e.sum()), 'roi': roi}
    if n >= 30 and e.any() and (~e).any():
        m = v.mean()
        se = v.std(ddof=1) / np.sqrt(n) if roi else np.sqrt(0.25 / n)
        half = 1.96 * (se if roi else np.sqrt(m * (1 - m) / n))
        last = np.isin(s, sorted(set(s))[-5:])
        r.update(rate=m, z=(m - (0 if roi else 0.5)) / se, lo=m - half, early=v[e].mean(), late=v[~e].mean(), recent=v[last].mean())
        r['numbers'] = bool(n >= 300 and min(r['early'], r['late'], r['recent']) > be and r['lo'] >= (0.0 if roi else 0.51))
        r['near'] = bool(n >= 100 and min(r['early'], r['late']) > be and r['z'] >= 1.96)
    out.append(r)


def won(y, line):
    """1 = above the line, 0 = below, NaN = push or no line."""
    d = np.asarray(y, float) - np.asarray(line, float)
    return np.where(np.isnan(d) | (d == 0), np.nan, (d > 0).astype(float))


def only(x, mask):
    return np.where(np.asarray(mask, bool), x, np.nan)


def form(L, stats, min_g):
    """L: season, team, opp, gid, t (sort key), stats. Adds season-to-date own (o_) and allowed (d_) averages before each game."""
    d = L.merge(L[['gid', 'team'] + stats].rename(columns={'team': 'opp', **{s: 'x_' + s for s in stats}}), on=['gid', 'opp'])
    d = d.drop_duplicates(['gid', 'team']).sort_values(['season', 'team', 't', 'gid'])
    k, cols = [d.season, d.team], stats + ['x_' + s for s in stats]
    ok = d[cols].notna()
    tot = d[cols].fillna(0).groupby(k).cumsum() - d[cols].fillna(0)
    cnt = ok.groupby(k).cumsum() - ok
    f = tot / cnt.where(cnt > 0)
    f.columns = ['o_' + s for s in stats] + ['d_' + s for s in stats]
    f['gp'] = d.groupby(['season', 'team']).cumcount()
    f[['gid', 'team']] = d[['gid', 'team']]
    return f[f.gp >= min_g].drop(columns='gp')


def join(G, F):
    c = [x for x in F if x not in ('gid', 'team')]
    return (G.merge(F.rename(columns={'team': 'home', **{x: 'h_' + x for x in c}}), on=['gid', 'home'])
             .merge(F.rename(columns={'team': 'away', **{x: 'a_' + x for x in c}}), on=['gid', 'away']).reset_index(drop=True))


def totals_scan(out, sport, X, stats, benches, extra=None):
    """benches: {name: (over result, under result, early mask, roi)}."""
    for s in stats:
        env = extra[s] if extra and s in extra else X[f'h_o_{s}'] + X[f'a_o_{s}'] + X[f'h_d_{s}'] + X[f'a_d_{s}']
        for bench, (ov, un, early, roi) in benches.items():
            use = early & ~np.isnan(ov) & env.notna()
            if not use.any():
                continue
            lo, hi = np.nanquantile(env[use], [.25, .75])
            rec(out, 'A', sport, f'total: high {s}', bench, only(ov, env >= hi), only(un, env >= hi), early, X.season, roi)
            rec(out, 'A', sport, f'total: low {s}', bench, only(ov, env <= lo), only(un, env <= lo), early, X.season, roi)


def sides_scan(out, sport, X, stats, benches, kinds=('net',), extra=None):
    for s in stats:
        for kind in (('net',) if extra and s in extra else kinds):
            g = (extra[s] if extra and s in extra else X[f'h_o_{s}'] - X[f'a_o_{s}'] - (X[f'h_d_{s}'] - X[f'a_d_{s}'] if kind == 'net' else 0))
            for bench, (h, a, early, roi) in benches.items():
                hi, lo = np.where(g > 0, h, a), np.where(g > 0, a, h)
                ok = g.notna() & (g != 0)
                use = early & ok & ~np.isnan(h)
                if not use.any():
                    continue
                big = np.nanquantile(g[use].abs(), .75)
                rec(out, 'A', sport, f'side: higher {s} ({kind})', bench, only(hi, ok), only(lo, ok), early, X.season, roi)
                rec(out, 'A', sport, f'side: higher {s} ({kind}), big gap', bench, only(hi, ok & (g.abs() >= big)), only(lo, ok & (g.abs() >= big)), early, X.season, roi)


def third(line, season):
    q = pd.Series(np.asarray(line, float)).groupby(np.asarray(season)).rank(pct=True)
    return (q <= 1 / 3).to_numpy(), (q > 2 / 3).to_numpy()


def moved(out, sport, kind, ours, op, cl, y, gap, early, season):
    d, mv = np.asarray(ours - cl, float), np.asarray(cl - op, float)
    w = won(y, cl)
    v = only(np.where(d > 0, w, 1 - w), np.abs(d) >= gap)
    rec(out, 'B', sport, f'{kind}: moved 1+ toward us', 'close', only(v, np.sign(d) * mv >= 1), None, early, season)
    rec(out, 'B', sport, f'{kind}: moved 1+ away from us', 'close', only(v, np.sign(d) * mv <= -1), None, early, season)


def model_totals(out, sport, d, new, old, early):
    g = TOTAL_GAP[sport]
    for bench in ('open', 'close'):
        diff, w = (d[new] - d[bench]).to_numpy(float), won(d.y, d[bench])
        v = only(np.where(diff > 0, w, 1 - w), np.abs(diff) >= g)
        lo, hi = third(d[bench], d.season)
        o = (d[old] - d[bench]).to_numpy(float)
        for nm, m in {'every gap': diff == diff, 'over': diff > 0, 'under': diff < 0, 'days 0-34': d.day <= 34, 'days 35-83': d.day.between(35, 83), 'days 84+': d.day >= 84,
                      'low posted total': lo, 'high posted total': hi, 'old total agrees': (np.abs(o) >= g) & (np.sign(o) == np.sign(diff))}.items():
            rec(out, 'B', sport, f'total: {nm}', bench, only(v, m), None, early[bench], d.season)
    moved(out, sport, 'total', d[new], d.open, d.close, d.y, g, early['open'], d.season)


def model_spreads(out, sport, d, early):
    """d: open, close, ours, y (home margins), season, tot_open, tot_close, lean (+ = simple stat likes the home team)."""
    g = SPREAD_GAP[sport]
    for bench in ('open', 'close'):
        L = d[bench].to_numpy(float)
        diff, w = d.ours.to_numpy(float) - L, won(d.y, L)
        v = only(np.where(diff > 0, w, 1 - w), np.abs(diff) >= g)
        lo, hi = third(d['tot_' + bench], d.season)
        for nm, m in {'home dog': (diff > 0) & (L < 0), 'road dog': (diff < 0) & (L > 0), 'home favorite': (diff > 0) & (L > 0), 'road favorite': (diff < 0) & (L < 0),
                      'low posted total': lo, 'high posted total': hi, 'simple stat agrees': np.sign(d.lean) == np.sign(diff)}.items():
            rec(out, 'B', sport, f'spread: {nm}', bench, only(v, m), None, early[bench], d.season)
    moved(out, sport, 'spread', d.ours, d.open, d.close, d.y, g, early['open'], d.season)


# ---------------- sports ----------------
def nfl():
    C, out = 'research_cache/', []
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[(g.season >= 2006) & (g.game_type == 'REG') & g.home_score.notna()].copy()
    raw = pd.read_excel('nfl_odds_history.xlsx', header=None)
    hdr = next(i for i in range(10) if 'Total Score Open' in raw.iloc[i].astype(str).tolist())
    x = raw.iloc[hdr + 1:].set_axis([str(c) for c in raw.iloc[hdr]], axis=1)
    k = pd.to_datetime(x['Date'], errors='coerce').dt.strftime('%Y-%m-%d')
    num = lambda c: pd.to_numeric(x[c], errors='coerce')
    o = pd.DataFrame({'k': k, 'h': num('Home Score'), 'a': num('Away Score'), 'o': num('Total Score Open')}).dropna().drop_duplicates(['k', 'h', 'a'], keep=False)
    op = {**{(r.k, r.h, r.a): r.o for r in o.itertuples()}, **{(r.k, r.a, r.h): r.o for r in o.itertuples()}}
    g['topen'] = [op.get((d, h, a), np.nan) for d, h, a in zip(g.gameday, g.home_score, g.away_score)]
    stats = ['epa', 'sr', 'expl', 'pass_epa', 'rush_epa', 'sack', 'ed_sr', 'proe', 'to', 'plays']
    t = pd.read_csv(C + 'nflm_team_games.csv')
    F = form(t[t.season_type == 'REG'].rename(columns={'game_id': 'gid', 'week': 't'})[['season', 'gid', 't', 'team', 'opp'] + stats], stats, 3)
    fix = {'OAK': 'LV', 'SD': 'LAC', 'STL': 'LA'}
    F['team'] = F.team.replace(fix)
    G = g.rename(columns={'game_id': 'gid', 'home_team': 'home', 'away_team': 'away', 'total_line': 'tclose'}).replace({'home': fix, 'away': fix})
    X = join(G[['gid', 'season', 'week', 'home', 'away', 'home_score', 'away_score', 'topen', 'tclose']], F)
    y, early = X.home_score + X.away_score, X.season <= 2015
    totals_scan(out, 'nfl', X, stats, {b: (won(y, X['t' + b]), 1 - won(y, X['t' + b]), early, False) for b in ('open', 'close')})
    d = pd.read_csv(C + 'nfl_totals_preds.csv').rename(columns={'total_line': 'close'})
    d['day'] = (pd.to_datetime(d.date) - pd.to_datetime(d.date).groupby(d.season).transform('min')).dt.days
    model_totals(out, 'nfl', d, 'stats', 'current', {b: d.season <= 2017 for b in ('open', 'close')})
    p = pd.read_csv(C + 'nflm_v2_preds.csv')
    p = p[~p.post.astype(bool)].merge(G[['gid', 'topen', 'tclose']], left_on='game_id', right_on='gid').merge(
        X.assign(lean=X.h_o_sr - X.a_o_sr)[['gid', 'lean']], on='gid', how='left').rename(columns={'v2': 'ours', 'margin': 'y', 'topen': 'tot_open', 'tclose': 'tot_close'})
    model_spreads(out, 'nfl', p, {b: p.season <= 2017 for b in ('open', 'close')})
    return out, f'nfl: totals scan {len(X)} games ({X.topen.notna().sum()} openers), model totals {len(d)}, spreads {len(p)}'


def cfb():
    sys.path.insert(0, HERE)
    os.environ['CFB_DATA'] = '.'
    import cfb_totals_test as ct
    out, gs, ts = [], [], []
    stats = ['ppa', 'sr', 'expl', 'rush', 'pass', 'pd', 'sd', 'stuff', 'plays', 'pshare']
    for yr in range(2016, 2027):
        g, adv = ct.load(yr)
        gs.append(g)
        a = adv[adv.game_id.isin(g.id)].merge(g[['id', 'date']], left_on='game_id', right_on='id')
        ts.append(a.assign(season=yr, gid=a.game_id, t=a.date, opp=a.opponent)[['season', 'gid', 't', 'team', 'opp'] + stats])
    G = pd.concat(gs, ignore_index=True).rename(columns={'id': 'gid', 'homeTeam': 'home', 'awayTeam': 'away'})
    X = join(G[['gid', 'season', 'date', 'home', 'away', 'homePoints', 'awayPoints', 'open', 'close']], form(pd.concat(ts, ignore_index=True), stats, 3))
    y, early = X.homePoints + X.awayPoints, {'close': X.season <= 2020, 'open': X.season <= 2022}
    totals_scan(out, 'cfb', X, stats, {b: (won(y, X[b]), 1 - won(y, X[b]), early[b], False) for b in ('open', 'close')})
    d = pd.read_csv('research_cache/cfb_totals_preds.csv', parse_dates=['date'])
    d['day'] = (d.date - d.date.groupby(d.season).transform('min')).dt.days
    model_totals(out, 'cfb', d, 'level', 'current', {b: d.season <= 2022 for b in ('open', 'close')})
    p = pd.read_csv('research_cache/cfbm_v2_preds.csv').rename(columns={'v2': 'ours', 'margin': 'y'})
    p = p.merge(G[['gid', 'open', 'close']].rename(columns={'gid': 'id', 'open': 'tot_open', 'close': 'tot_close'}), on='id').merge(
        X.assign(lean=X.h_o_sr - X.h_d_sr - X.a_o_sr + X.a_d_sr)[['gid', 'lean']], left_on='id', right_on='gid', how='left').dropna(subset=['ours'])
    model_spreads(out, 'cfb', p, {'close': p.season <= 2020, 'open': p.season <= 2022})
    return out, f'cfb: totals scan {len(X)} games ({X.open.notna().sum()} openers), model totals {len(d)}, spreads {len(p)}'


def cbb():
    sys.path.insert(0, HERE)
    import cbb_model_v2 as v
    out, bs = [], []
    stats = ['eff', 'efg', 'p3', 't3r', 'ftr', 'tov', 'orb', 'paint', 'poss']
    for s in (2025, 2026, 2027):
        b = v.derive(pd.read_csv(f'research_cache/cbbv_box2_{s}.csv'), set(pd.read_csv(f'research_cache/cbb_teams_{s}.csv')['team']))
        bs.append(b.assign(season=s, gid=b.game_id, t=b.date, opp=b.opponent)[['season', 'gid', 't', 'team', 'opp'] + stats])
    L = pd.concat(bs, ignore_index=True)
    T = pd.concat([pd.read_csv(f'research_cache/cbb_totals_{s}.csv') for s in (2025, 2026, 2027)]).drop_duplicates(['date', 'home', 'away'])
    ids = L[['t', 'team', 'opp', 'gid']].rename(columns={'t': 'date', 'team': 'home', 'opp': 'away'})
    ids['date'], T['date'] = ids.date.astype(str).str[:10], T.date.astype(str).str[:10]
    X = join(T.merge(ids, on=['date', 'home', 'away']), form(L, stats, 10))
    y, early = X.hp + X.ap, X.date < '2026-01-01'
    totals_scan(out, 'cbb', X, stats, {b: (won(y, X[b]), 1 - won(y, X[b]), early, False) for b in ('open', 'close')})
    t = pd.read_pickle('research_cache/seg_cbb_total.pkl')
    moved(out, 'cbb', 'total', t.ours, t.open, t.close, t.y, TOTAL_GAP['cbb'], t.date < '2026-01-01', t.season)
    p = pd.read_csv('research_cache/cbb_share_preds.csv')
    bt = pd.concat([pd.read_csv(f'bt_cbb_{s}.csv') for s in (2025, 2026, 2027)]).drop_duplicates(['date', 'home', 'away'])
    p = p[~p.neutral.astype(bool)].drop(columns='open').merge(bt[['date', 'home', 'away', 'open', 'close']], on=['date', 'home', 'away']).rename(columns={'margin': 'y'})
    p = p.merge(T[['date', 'home', 'away', 'open', 'close']].rename(columns={'open': 'tot_open', 'close': 'tot_close'}), on=['date', 'home', 'away'], how='left').merge(
        X.assign(lean=-(X.h_o_p3 - X.h_d_p3 - X.a_o_p3 + X.a_d_p3))[['date', 'home', 'away', 'lean']], on=['date', 'home', 'away'], how='left')
    model_spreads(out, 'cbb', p, {b: p.date < '2026-01-01' for b in ('open', 'close')})
    return out, f'cbb: totals scan {len(X)} games ({X.open.notna().sum()} openers), moved totals {len(t)}, spreads {len(p)}'


def pay(w, odds):
    o = np.asarray(odds, float)
    p = np.where(o > 0, o / 100, 100 / np.abs(np.where(o == 0, np.nan, o)))
    return np.where(np.isnan(w) | np.isnan(o), np.nan, np.where(w == 1, p, -1.0))


def espn(sport):
    sys.path.insert(0, HERE)
    import pro_systems_research as pr
    out, g = [], pr.load(sport)
    y = g.hs + g['as']
    parts = []
    for me, op in (('h', 'a'), ('a', 'h')):
        c = lambda k: g[f'{me}_{k}'].astype(float)
        f = {'season': g.season, 'gid': g.gid, 't': g.start, 'team': g['home' if me == 'h' else 'away'], 'opp': g['away' if me == 'h' else 'home']}
        pf = g['hs' if me == 'h' else 'as'].astype(float)
        if sport == 'nba':
            pos = lambda z: g[z + '_fga'] + .44 * g[z + '_fta'] - g[z + '_oreb'] + g[z + '_tov']
            po = (pos('h') + pos('a')) / 2
            f.update(efg=(c('fgm') + .5 * c('fg3m')) / c('fga'), eff=100 * pf / po, tov=c('tov') / po, orb=c('oreb') / (c('oreb') + g[f'{op}_dreb']), ftr=c('fta') / c('fga'),
                     t3r=c('fg3a') / c('fga'), p3=c('fg3m') / c('fg3a'), pace=po)
        elif sport == 'nhl':
            f.update(goals=pf, shots=c('shots'), ppg=c('ppg'))
        else:
            f.update(runs=pf, hits=c('hits'))
        parts.append(pd.DataFrame(f))
    L = pd.concat(parts, ignore_index=True)
    stats = [c for c in L if c not in ('season', 'gid', 't', 'team', 'opp')]
    X = join(g, form(L, stats, 20 if sport == 'mlb' else 10))
    early, y = X.start < pr.SPLIT, X.hs + X['as']
    ov = won(y, X.total)
    side, tot, sides = {}, {}, stats
    if sport == 'mlb':
        s = pd.concat([pd.DataFrame({'gid': g.gid, 'season': g.season, 't': g.start, 'w': w, 'p': g[f'{w}_sp'], 'k': g[f'{w}_sp_k'] - g[f'{w}_sp_bb'],
                                     'bf': g[f'{w}_sp_outs'] + g[f'{w}_sp_h'] + g[f'{w}_sp_bb']}) for w in 'ha']).dropna().sort_values('t')
        by = s.groupby(['season', 'p'])
        s['kbb'] = ((by.k.cumsum() - s.k) / (by.bf.cumsum() - s.bf)).where(by.cumcount() >= 5)
        kb = {w: X.gid.map(s[s.w == w].drop_duplicates('gid').set_index('gid').kbb) for w in 'ha'}
        side, tot, sides = {'starter kbb': kb['h'] - kb['a']}, {'starter kbb': kb['h'] + kb['a']}, stats + ['starter kbb']
    if sport == 'nba':
        h = won(X.hs - X['as'], X.spread_home)
        sides_scan(out, sport, X, ['efg', 'eff', 'tov', 'orb', 'ftr', 't3r'], {'close': (h, 1 - h, early, False)}, ('own', 'net'))
        totals_scan(out, sport, X, stats, {'close': (ov, 1 - ov, early, False)})
    else:
        hw = (X.hs > X['as']).astype(float).to_numpy()
        sides_scan(out, sport, X, sides, {'close': (pay(hw, X.ml_home), pay(1 - hw, X.ml_away), early, True)}, extra=side)
        a, b = pay(ov, X.over_odds), pay(1 - ov, X.under_odds)
        totals_scan(out, sport, X, sides, {'close': (a, b, early, True)}, extra=tot)
    return out, f'{sport}: {len(X)} games'


def soccer():
    sys.path.insert(0, HERE)
    import soccer_systems_research as so
    out, d = [], so.load()
    d = d.dropna(subset=['FTHG', 'FTAG', 'date']).assign(gid=lambda x: x.mid, home=lambda x: x.league + x.HomeTeam, away=lambda x: x.league + x.AwayTeam)
    parts = []
    for me, op, a, b in (('H', 'A', 'home', 'away'), ('A', 'H', 'away', 'home')):
        parts.append(pd.DataFrame({'season': d.season, 'gid': d.gid, 't': d.date, 'team': d[a], 'opp': d[b], 'goals': d[f'FT{me}G'], 'shots': d[f'{me}S'], 'on target': d[f'{me}ST'], 'corners': d[f'{me}C']}))
    stats = ['goals', 'shots', 'on target', 'corners']
    X = join(d, form(pd.concat(parts, ignore_index=True), stats, 5))
    early, m = X.season.astype(int) < 2324, (X.FTHG - X.FTAG).to_numpy(float)
    S, T = {}, {}
    for bench, (h, ph, pa, po, pu) in so.PRICES.items():
        q = X[h].to_numpy(float)
        half = lambda diff, L: (np.sign(diff + np.floor(L * 2) / 2) + np.sign(diff + np.ceil(L * 2) / 2)) / 2      # quarter lines: half the stake on each side
        g = lambda o, p: np.where(np.isnan(o) | np.isnan(p), np.nan, np.where(o > 0, o * (p - 1), o))
        S[bench] = (g(half(m, q), X[ph].to_numpy(float)), g(half(-m, -q), X[pa].to_numpy(float)), early, True)
        w = (X.FTHG + X.FTAG > 2.5).to_numpy(float) * 2 - 1
        T[bench] = (g(w, X[po].to_numpy(float)), g(-w, X[pu].to_numpy(float)), early, True)
    sides_scan(out, 'soccer', X, stats, S)
    totals_scan(out, 'soccer', X, stats, T)
    return out, f'soccer: {len(X)} matches'


def job(k):
    os.chdir(os.environ.get('CUTS_DATA', '.'))
    return globals()[k]() if k in ('nfl', 'cfb', 'cbb', 'soccer') else espn(k)


def main():
    from criteria_audit import luck_bar
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(job, ['cfb', 'cbb', 'nfl', 'soccer', 'nba', 'mlb', 'nhl']))
    r = pd.DataFrame([x for o, _ in res for x in o])
    print('\n'.join(m for _, m in res))
    print(r.groupby(['part', 'sport']).n.agg(['size', 'min', 'median', 'max']).to_string())
    if '--dry' in sys.argv:
        return
    bar = {p: luck_bar(int((r.part == p).sum()), p == 'A') for p in 'AB'}
    print('luck bars', bar)
    r['bar'] = r.part.map(bar)
    r['status'] = np.where(r.numbers.eq(True) & (r.z >= r.bar), 'PASS', np.where(r.near.eq(True), 'CLOSE', 'failed'))
    r.round(4).to_csv(os.path.join(HERE, 'research_log_cuts.csv'), index=False)
    pd.set_option('display.width', 220)
    c = ['sport', 'test', 'bench', 'side', 'n', 'rate', 'z', 'lo', 'early', 'late', 'recent', 'numbers', 'status']
    for p in 'AB':
        q = r[r.part == p]
        print(f"\nPART {p}: {q.status.value_counts().to_dict()}; meets the numbers but not the luck bar: {int((q.numbers.eq(True) & (q.z < q.bar)).sum())}")
        print(q[q.status != 'failed'].sort_values('z', ascending=False)[c].round(3).to_string(index=False))
        print('best of the rest'); print(q[q.status == 'failed'].sort_values('z', ascending=False)[c].head(8).round(3).to_string(index=False))


if __name__ == '__main__':
    main()
