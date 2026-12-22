"""
nba_lines_research.py (research, 2026-12-21; internal, nothing here feeds the site)
Two seasons of NBA lines we never had (2023-24, 2024-25) plus games missing from 2025-26, from two free files Dylan approved: Kaggle
'NBA Betting Data' (one closing line a game) and Hugging Face minmaxxxer 2024-25 (open and close). Both stay in git-ignored research_cache.
Checked first: scores agree on all but 3 of 7,560 games, totals within 0.2-0.7 points of ours; regular season only below.

PRE-REGISTERED: written and committed before any betting result (only --dry, which prints counts, was run first).
A  UNSEEN GAMES for the two overs on tracking, rules exactly as live, on games with no total in the original tests:
     Long Winter Over (season own + allowed 3P% of both teams averages <= 34.84%, 10+ games)
     Cold Snap Over   (both teams' last 5 games, both sides' 3P%, <= 34.17%, 10+ games)
   Confirmed = above 52.38% on the unseen games. Under 50% on 200+ unseen games = it should come off tracking.
B  MISSING PLAYERS AND TOTALS vs the close, two-sided (2024-25 picks the side, 2025-26 on has to agree). A player's usual points and
   minutes = his last 10 games played, before this one. Rotation = 15+ usual minutes and played one of the team's last 10 games.
     1 newly out scoring: out tonight, played the team's last game; both teams added up, top quarter (2024-25 cutoff)
     2 all missing scoring, both teams, top quarter
     3 a 20+ point scorer newly out (either team)       4 one on each team missing (new or not)
     5 a 20+ point scorer back after missing 2+ team games
     6 healthy game: nobody in either rotation missing  7 newly missing big man: 7+ usual rebounds
   Who sat is known only near tip-off, so a pass here is a closing-line angle, never an opener one.
C  OUR LINE (nba_model_preds 'pred', walk-forward) against the 2024-25 OPENER, our side at gaps 2+, 3+, 4+ (seen before for 2025-26 on: failed).
BAR  as everywhere: 300+, both halves above 52.38%, low end >= 51%, z at the luck bar for all tests in B and C together. One season (C) can't pass; it can
     only say whether to look for more openers.
Run: CUTS_DATA=<folder with research_cache> python nba_lines_research.py [--dry]
"""
import io
import os
import sys
import zipfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cuts_research import BE, form, join, only, rec, won

HF = {'Los Angeles Clippers': 'LAC', 'Los Angeles Lakers': 'LAL', 'Golden State Warriors': 'GS', 'New Orleans Pelicans': 'NO', 'New York Knicks': 'NY',
      'San Antonio Spurs': 'SA', 'Oklahoma City Thunder': 'OKC', 'Brooklyn Nets': 'BKN', 'Phoenix Suns': 'PHX', 'Utah Jazz': 'UTAH', 'Washington Wizards': 'WSH'}


def games():
    g = pd.read_csv('research_cache/pro/nba_games.csv')
    g = g[(g.stype == 2) & g.home.isin(set(g.home.value_counts()[lambda s: s > 50].index)) & g.away.isin(set(g.home.value_counts()[lambda s: s > 50].index))].copy()
    g['date'] = pd.to_datetime(g.start, utc=True).dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')
    k = pd.read_csv(io.BytesIO(zipfile.ZipFile('research_cache/nba_odds_kaggle/dl.zip').read('nba_2008-2026.csv')))
    k['home'], k['away'] = k.home.str.upper(), k.away.str.upper()
    h = pd.read_csv('research_cache/nba_odds_hf/nba_2024_25_closing_lines_ats.csv')
    f = lambda t: HF.get(t, t[:3].upper())
    h = pd.DataFrame({'date': h.date_et, 'home': h.home_team.map(f), 'away': h.away_team.map(f), 'sp_open': -h.open_spread_home, 'tot_open': h.open_total})
    g = g.merge(k[['date', 'home', 'away', 'total']].rename(columns={'total': 'tot_k'}), on=['date', 'home', 'away'], how='left').merge(h, on=['date', 'home', 'away'], how='left')
    g['unseen'] = g.total.isna() & g.tot_k.notna()
    g['tot'], g['y'] = g.total.fillna(g.tot_k), g.hs + g['as']
    return g.sort_values(['start', 'gid']).reset_index(drop=True)


def overs(g):
    L = pd.concat([pd.DataFrame({'season': g.season, 'gid': g.gid, 't': g.start, 'team': g['home' if m == 'h' else 'away'], 'opp': g['away' if m == 'h' else 'home'],
                                 'p3': g[f'{m}_fg3m'] / g[f'{m}_fg3a'], 'g3': (g.h_fg3m + g.a_fg3m) / (g.h_fg3a + g.a_fg3a)}) for m in 'ha'], ignore_index=True)
    X = join(g, form(L, ['p3'], 10))
    s = L.sort_values(['t', 'gid'])
    s['l5'] = s.groupby(['season', 'team']).g3.transform(lambda v: v.shift().rolling(5).mean())
    s = s.set_index(['gid', 'team']).l5
    five = lambda w: s.reindex(pd.MultiIndex.from_arrays([X.gid, X[w]])).to_numpy()
    return X, {'Long Winter Over': ((X.h_o_p3 + X.h_d_p3 + X.a_o_p3 + X.a_d_p3) / 4 <= .3484).to_numpy(), 'Cold Snap Over': (five('home') <= .3417) & (five('away') <= .3417)}


def absences(g):
    """Per game and team: usual points of rotation players out (all / newly), and star flags."""
    p = pd.concat([pd.read_csv(f'research_cache/nba_pbox_{s}.csv') for s in (2025, 2026, 2027)])
    p = p.merge(g[['gid', 'season', 'start']].rename(columns={'gid': 'game_id'}), on='game_id')
    p = p[p.minutes.fillna(0) > 0]
    p['reb'] = p.oreb.fillna(0) + p.dreb.fillna(0)
    rows = []
    for (s, t), x in p.groupby(['season', 'team']):
        order = x.drop_duplicates('game_id').sort_values('start').game_id.tolist()
        by = {k: d.set_index('pid') for k, d in x.groupby('game_id')}
        hist, last = {}, {}
        for i, gid in enumerate(order):
            now = set(by[gid].index)
            r = dict(gid=gid, team=t, gp=i, new=0., allm=0., star_new=0, star_out=0, star_back=0, big_new=0, n_out=0)
            for q, v in hist.items():
                m, pts, reb = np.mean([z[0] for z in v[-10:]]), np.mean([z[1] for z in v[-10:]]), np.mean([z[2] for z in v[-10:]])
                gone = i - 1 - last[q]                       # team games missed since he last played
                if m < 15 or gone >= 10 or len(v) < 3:
                    continue
                if q in now:
                    r['star_back'] |= int(pts >= 20 and gone >= 2)
                    continue
                r['n_out'] += 1
                r['allm'] += pts
                r['star_out'] |= int(pts >= 20)
                if gone == 0:
                    r['new'] += pts
                    r['star_new'] |= int(pts >= 20)
                    r['big_new'] |= int(reb >= 7)
            rows.append(r)
            for q, d in by[gid].iterrows():
                hist.setdefault(q, []).append((d.minutes, d.pts, d.reb))
                last[q] = i
    A = pd.DataFrame(rows)
    A = A[A.gp >= 10]
    c = [k for k in A if k not in ('gid', 'team')]
    return (g.merge(A.rename(columns={'team': 'home', **{k: 'h_' + k for k in c}}), on=['gid', 'home'])
             .merge(A.rename(columns={'team': 'away', **{k: 'a_' + k for k in c}}), on=['gid', 'away']).reset_index(drop=True))


def main():
    os.chdir(os.environ.get('CUTS_DATA', '.'))
    from criteria_audit import luck_bar
    dry = '--dry' in sys.argv
    show = lambda v: f'{np.nanmean(v):.3f} of {int((~np.isnan(v)).sum())}' if (~np.isnan(v)).any() and not dry else f'{int((~np.isnan(v)).sum())} bets'
    g = games()
    print(len(g), 'regular-season games; unseen totals by season', g[g.unseen].season.value_counts().sort_index().to_dict())
    X, flags = overs(g)
    w, wo = won(X.y, X.tot), won(X.y, X.tot_open)
    for nm, f in flags.items():
        u = f & X.unseen.to_numpy()
        print(f'A {nm}: unseen {show(only(w, u))} | by season', {int(s): show(only(w, u & (X.season == s))) for s in sorted(X.season[u].unique())},
              '| every game in those seasons', show(only(w, X.unseen)), '| 2024-25 opener', show(only(wo, f)), '| original games', show(only(w, f & ~X.unseen)), '| all', show(only(w, f)))
    P, out = absences(g), []
    y = won(P.y, P.tot)
    early = P.season <= 2025
    new, allm = P.h_new + P.a_new, P.h_allm + P.a_allm
    T = {'newly out scoring, top quarter': new >= new[early].quantile(.75), 'all missing scoring, top quarter': allm >= allm[early].quantile(.75),
         'a 20+ scorer newly out': (P.h_star_new + P.a_star_new) > 0, 'a 20+ scorer out on each team': (P.h_star_out + P.a_star_out) == 2,
         'a 20+ scorer back after 2+': (P.h_star_back + P.a_star_back) > 0, 'nobody missing': (P.h_n_out + P.a_n_out) == 0, 'a 7+ rebounder newly out': (P.h_big_new + P.a_big_new) > 0}
    for nm, m in T.items():
        rec(out, 'B', 'nba', nm, 'close', only(y, m), only(1 - y, m), early, P.season)
    q = pd.read_csv('research_cache/nba_model_preds.csv')[['gid', 'pred']].merge(g[g.sp_open.notna()], on='gid')
    d, h = (q.pred - q.sp_open).to_numpy(), won(q.hs - q['as'], q.sp_open)
    half = q.date < '2025-01-15'
    for c in (2, 3, 4):
        rec(out, 'C', 'nba', f'our line {c}+ off the 2024-25 opener', 'open', only(np.where(d > 0, h, 1 - h), np.abs(d) >= c), None, half, q.season)
    r = pd.DataFrame(out)
    if dry:
        print(r[['part', 'test', 'n', 'n_early']].to_string(index=False))
        return
    r['bar'] = luck_bar(len(r), True)
    r['status'] = np.where(r.numbers.eq(True) & (r.z >= r.bar) & (r.part == 'B'), 'PASS', np.where(r.near.eq(True), 'CLOSE', 'failed'))
    r.round(4).to_csv(os.path.join(HERE, 'research_log_nba_lines.csv'), index=False)
    print(r[['part', 'test', 'side', 'n', 'rate', 'z', 'lo', 'early', 'late', 'bar', 'status']].round(3).to_string(index=False))


if __name__ == '__main__':
    main()
