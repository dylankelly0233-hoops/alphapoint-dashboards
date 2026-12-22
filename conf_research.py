"""
conf_research.py (research, 2026-12-21; internal, nothing here feeds the site)
Dylan: "for college sports, I'd love to see if looking at the data just for a specific conference shows anything".
Already answered elsewhere: the Best spots rule inside each conference (segment_test: none passed on enough games).

PRE-REGISTERED: written and committed before any result (only --dry, which prints counts, was run first).
Conferences as they were each season. A test runs when it has 300+ decided bets (the site's minimum); smaller ones are counted, not shown.
  PLAIN (two-sided: the first half picks the direction, the second has to agree), for each conference:
    league games     home or away; favorite or underdog; over or under
    non-league games this conference's team, or its opponent (is the market too high or too low on the league?)
  OURS (one direction), league games only:
    CFB  our spread 3+ from the line; our new total 4+; better net success rate (3+ games)
    CBB  our spread 4+ (2025-27 only); Brick Bounce-Back, back the worse net season 3P% (5+ games)
BENCH  opener and close. CBB totals 2025-27, CBB spread closes 2022-27, CFB closes 2016-26, openers from 2021 (CFB) / 2025 (CBB).
HALVES CFB close to 2020 / after, opener to 2022 / after. CBB close to 2024 / after (totals and openers: before / from 2026-01-01).
BAR    as cuts_research: 300+, both halves above 52.38%, low end >= 51%, last 5 seasons above, z at the luck bar for ALL tests here (both
       sports, plain and ours together, two-sided). CLOSE = both halves above break-even and z >= 1.96.
ALSO   per family, the spread of the conference results against what pure luck would give (chi-square): do conferences differ at all?
Run: CUTS_DATA=<folder with research_cache> python conf_research.py [--dry]
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cuts_research import BE, form, join, only, rec, won

GAPS = {'cfb': 3, 'cbb': 4}


def scan(out, sport, d, half, thalf):
    """d: season, hc, ac, y, open, close, pts, topen, tclose, ours, tours (or NaN), lean (+ = simple stat backs home)."""
    league = (d.hc == d.ac) & d.hc.notna()
    confs = sorted(set(d.hc.dropna()) | set(d.ac.dropna()))
    for b in ('open', 'close'):
        L, T, e, te = d[b].to_numpy(float), d['t' + b].to_numpy(float), half[b], thalf[b]
        h, o = won(d.y, L), won(d.pts, T)
        fav = only(np.where(L > 0, h, 1 - h), L != 0)
        x, tx = d.ours.to_numpy(float) - L, d.tours.to_numpy(float) - T
        sp = only(np.where(x > 0, h, 1 - h), np.abs(x) >= GAPS[sport])
        tt = only(np.where(tx > 0, o, 1 - o), np.abs(tx) >= 4)
        ln = only(np.where(d.lean > 0, h, 1 - h), d.lean.notna() & (d.lean != 0))
        for c in confs:
            m = (league & (d.hc == c)).to_numpy()
            add = lambda nm, a, two, early: rec(out, nm, sport, c, b, only(a, m), only(1 - a, m) if two else None, early, d.season)
            add('home', h, True, e); add('favorite', fav, True, e); add('over', o, True, te)
            add('our spread', sp, False, e); add('simple stat', ln, False, e)
            if sport == 'cfb':
                add('our total', tt, False, te)
            non = ((d.hc == c) != (d.ac == c)).to_numpy() & d.hc.notna().to_numpy() & d.ac.notna().to_numpy()
            mine = np.where(d.hc == c, h, 1 - h)
            rec(out, 'non-league: this conference', sport, c, b, only(mine, non), only(1 - mine, non), e, d.season)


def cfb():
    os.environ['CFB_DATA'] = '.'
    import cfb_totals_test as ct
    gs, ts = [], []
    for yr in range(2016, 2027):
        g, adv = ct.load(yr)
        conf = {r['team']: r.get('conference') for r in json.load(open(f'research_cache/cfbm_{yr}.json')).get('returning') or []}
        if os.path.exists(f'research_cache/cfb_sched_{yr}.csv'):
            c = pd.read_csv(f'research_cache/cfb_sched_{yr}.csv')
            for w in ('home', 'away'):
                x = c[c[f'{w}Classification'] == 'fbs'].dropna(subset=[f'{w}Conference'])
                conf.update(zip(x[f'{w}Team'], x[f'{w}Conference']))
        gs.append(g.assign(hc=g.homeTeam.map(conf), ac=g.awayTeam.map(conf)))
        a = adv[adv.game_id.isin(g.id)].merge(g[['id', 'date']], left_on='game_id', right_on='id')
        ts.append(a.assign(season=yr, gid=a.game_id, t=a.date, opp=a.opponent)[['season', 'gid', 't', 'team', 'opp', 'sr']])
    G = pd.concat(gs, ignore_index=True).rename(columns={'id': 'gid', 'homeTeam': 'home', 'awayTeam': 'away', 'open': 'topen', 'close': 'tclose'})
    G = G[['gid', 'season', 'home', 'away', 'homePoints', 'awayPoints', 'hc', 'ac', 'topen', 'tclose']]
    X = join(G[['gid', 'home', 'away']], form(pd.concat(ts, ignore_index=True), ['sr'], 3))
    p = pd.read_csv('research_cache/cfbm_v2_preds.csv')[['id', 'open', 'close', 'v2']].rename(columns={'id': 'gid', 'v2': 'ours'})
    t = pd.read_csv('research_cache/cfb_totals_preds.csv')
    idc = 'id' if 'id' in t else 'game_id'
    d = G.merge(p, on='gid', how='left').merge(t[[idc, 'level']].rename(columns={idc: 'gid', 'level': 'tours'}), on='gid', how='left')
    d = d.merge(X.assign(lean=X.h_o_sr - X.h_d_sr - X.a_o_sr + X.a_d_sr)[['gid', 'lean']], on='gid', how='left')
    d['y'], d['pts'] = d.homePoints - d.awayPoints, d.homePoints + d.awayPoints
    H = {'close': d.season <= 2020, 'open': d.season <= 2022}
    out = []
    scan(out, 'cfb', d, H, H)
    return out, f'cfb: {len(d)} games, spreads {d.close.notna().sum()} close {d.open.notna().sum()} open, totals {d.tclose.notna().sum()} / {d.topen.notna().sum()}'


def cbb():
    import cbb_model_v2 as v
    bs, ls, cs = [], [], []
    for s in range(2022, 2028):
        b = v.derive(pd.read_csv(f'research_cache/cbbv_box2_{s}.csv'), set(pd.read_csv(f'research_cache/cbb_teams_{s}.csv')['team']))
        bs.append(b.assign(season=s, gid=b.game_id, t=b.date, opp=b.opponent)[['season', 'gid', 't', 'team', 'opp', 'p3']])
        lp = f'bt_cbb_{s}.csv' if os.path.exists(f'bt_cbb_{s}.csv') else f'research_cache/bt_cbb_{s}.csv'
        ls.append(pd.read_csv(lp).assign(season=s))
        c = pd.read_csv(f'research_cache/cbb_sched_{s}.csv')
        cs.append(pd.concat([c[[f'{w}Team', f'{w}Conference']].set_axis(['team', 'conf'], axis=1) for w in ('home', 'away')]).dropna().drop_duplicates('team').assign(season=s))
    L, C = pd.concat(bs, ignore_index=True), pd.concat(cs).set_index(['season', 'team']).conf
    d = pd.concat(ls).drop_duplicates(['date', 'home', 'away'])
    d['date'] = d.date.astype(str).str[:10]
    for w, k in (('home', 'hc'), ('away', 'ac')):
        d[k] = C.reindex(pd.MultiIndex.from_arrays([d.season, d[w]])).to_numpy()
    T = pd.concat([pd.read_csv(f'research_cache/cbb_totals_{s}.csv') for s in (2025, 2026, 2027)]).drop_duplicates(['date', 'home', 'away'])
    T['date'], T['pts'] = T.date.astype(str).str[:10], T.hp + T.ap
    d = d.merge(T[['date', 'home', 'away', 'open', 'close', 'pts']].rename(columns={'open': 'topen', 'close': 'tclose'}), on=['date', 'home', 'away'], how='left')
    p = pd.read_csv('research_cache/cbb_share_preds.csv')
    d = d.merge(p[['date', 'home', 'away', 'ours']].drop_duplicates(['date', 'home', 'away']), on=['date', 'home', 'away'], how='left')
    ids = L[['t', 'team', 'opp', 'gid']].set_axis(['date', 'home', 'away', 'gid'], axis=1)
    ids['date'] = ids.date.astype(str).str[:10]
    X = join(ids, form(L, ['p3'], 5))
    X['lean'] = -(X.h_o_p3 - X.h_d_p3 - X.a_o_p3 + X.a_d_p3)
    d = d.merge(X[['date', 'home', 'away', 'lean']].drop_duplicates(['date', 'home', 'away']), on=['date', 'home', 'away'], how='left').reset_index(drop=True)
    d['y'], d['tours'] = d.result, np.nan
    cut = d.date < '2026-01-01'
    out = []
    scan(out, 'cbb', d, {'close': d.season <= 2024, 'open': cut}, {'close': cut, 'open': cut})
    return out, f'cbb: {len(d)} games, spreads {d.close.notna().sum()} close {d.open.notna().sum()} open, totals {d.tclose.notna().sum()} / {d.topen.notna().sum()}'


def job(k):
    os.chdir(os.environ.get('CUTS_DATA', '.'))
    return globals()[k]()


def main():
    from criteria_audit import luck_bar
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(job, ['cfb', 'cbb']))
    print('\n'.join(m for _, m in res))
    r = pd.DataFrame([x for o, _ in res for x in o])
    print(f'{len(r)} listed, {(r.n >= 300).sum()} have 300+ bets')
    r = r[r.n >= 300].reset_index(drop=True)
    print(r.groupby(['sport', 'part', 'bench']).n.agg(['size', 'min', 'max']).to_string())
    if '--dry' in sys.argv:
        return
    bar = luck_bar(len(r), True)
    r['bar'] = bar
    r['status'] = np.where(r.numbers.eq(True) & (r.z >= bar), 'PASS', np.where(r.near.eq(True), 'CLOSE', 'failed'))
    r.round(4).to_csv(os.path.join(HERE, 'research_log_conf.csv'), index=False)
    pd.set_option('display.width', 220)
    c = ['sport', 'part', 'test', 'bench', 'side', 'n', 'rate', 'z', 'lo', 'early', 'late', 'recent', 'numbers', 'status']
    print(f'luck bar {bar:.2f} for {len(r)} tests;', r.status.value_counts().to_dict())
    print(r[r.status != 'failed'].sort_values('z', ascending=False)[c].round(3).to_string(index=False))
    print('best of the rest'); print(r[r.status == 'failed'].sort_values('z', ascending=False)[c].head(12).round(3).to_string(index=False))
    print('do conferences differ? (chi-square / tests; about 1.0 = only luck)')
    for k, g in r.dropna(subset=['rate']).groupby(['sport', 'part', 'bench']):   # a league with one half only has no rate
        base = np.where(g.side == 'B', 1 - g.rate, g.rate)
        avg = np.average(base, weights=g.n)
        chi = ((base - avg) ** 2 * g.n / (avg * (1 - avg))).sum()
        print(' ', *k, f'average {avg:.3f}, {len(g)} conferences, ratio {chi / max(len(g) - 1, 1):.2f}')


if __name__ == '__main__':
    main()
