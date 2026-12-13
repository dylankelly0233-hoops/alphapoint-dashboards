"""
top_plays_backtest.py
The pre-registered backtest in top_plays.py's docstring: does the Top Plays ranking pick better strategy picks than the
rest of the same day's picks? Uses the pick-level research caches (git-ignored research_cache/):
  CBB Brick Bounce-Back  stat_matchup_test.p3_entry's rule (net 3P% gap 7+, both teams 5+ games), graded at the close,
                         our line = walk-forward CBB v2 (cbbm_v2_preds.csv). Day = the game's date.
  CFB Opener Snipe       cfbm_v2_preds.csv: weeks 5+, |v2 - opener| >= 3, back v2's side, graded at the opener.
                         Day = the season week (no dates in that file; nearly all games are that Saturday).
Score = top_plays' strategy formula with what can be rebuilt: proof midpoint (constant within a strategy) + ratings
term (0.5 pp per point our line sits on the pick's side of the line it is graded against, capped at 3). Price, move and
Research Assistant terms can't be rebuilt and are left out. Ties: random with a fixed seed.
Pass (fixed before running): top 3 per day beat the rest by 2+ points with one-sided z >= 1.645.
Run: python top_plays_backtest.py  -> prints, and writes research_log_top_plays_backtest.txt
"""
import json
import sys

import numpy as np
import pandas as pd

CACHE = 'research_cache'
CAP, PER_PT, TOP = 3.0, 0.5, 3


def proof(sport, key, bench):
    r = json.load(open('system_test.json'))['systems'][sport][key][bench]['all']
    return 100 * (r['rate'] + r['lo']) / 2


def brick():
    import stat_matchup_test as smt
    tg, G, stats, halves, mg = smt.cbb_frames()
    pg = smt.pregame(tg, stats)
    H = pg.add_prefix('h_').rename(columns={'h_season': 'season', 'h_team': 'home', 'h_date': 'date'})
    A = pg.add_prefix('v_').rename(columns={'v_season': 'season', 'v_team': 'away', 'v_date': 'date'})
    X = G.merge(H, on=['season', 'home', 'date']).merge(A, on=['season', 'away', 'date'])
    X = X[(X.h_n >= mg) & (X.v_n >= mg)]
    d = (X.h_p3 - X.h_a_p3) - (X.v_p3 - X.v_a_p3)
    X = X[d.abs() >= smt.P3_CUT].assign(home_side=d[d.abs() >= smt.P3_CUT] < 0)
    X = X[X.close.notna() & (X.margin != X.close)]
    P = pd.read_csv(f'{CACHE}/cbbm_v2_preds.csv')[['date', 'home_t', 'away_t', 'v2']]
    P = P.rename(columns={'home_t': 'home', 'away_t': 'away'}).drop_duplicates(['date', 'home', 'away'])
    X = X.merge(P, on=['date', 'home', 'away'], how='left')
    sgn = np.where(X.home_side, 1, -1)
    X['win'] = np.where(X.home_side, X.margin > X.close, X.margin < X.close)
    X['rating'] = np.clip(PER_PT * sgn * (X.v2 - X.close), -CAP, CAP).fillna(0)
    X['score'] = proof('cbb', 'cbb_3p_fade', 'close') + X['rating']
    X['day'] = X['date']
    X['half'] = np.where(X.season <= 2024, 1, 2)
    print(f'Brick: {len(X)} picks, {X.v2.notna().sum()} with a v2 line')
    return X


def snipe():
    P = pd.read_csv(f'{CACHE}/cfbm_v2_preds.csv')
    P = P[(P.week >= 5) & P.open.notna()]
    gap = P.v2 - P.open
    X = P[gap.abs() >= 3].copy()
    X['home_side'] = (X.v2 - X.open) > 0
    X = X[X.margin != X.open]
    sgn = np.where(X.home_side, 1, -1)
    X['win'] = np.where(X.home_side, X.margin > X.open, X.margin < X.open)
    X['rating'] = np.clip(PER_PT * sgn * (X.v2 - X.open), -CAP, CAP)
    X['score'] = proof('cfb', 'cfb_v2_open', 'open') + X['rating']
    X['day'] = X.season.astype(str) + '-w' + X.week.astype(str)
    X['half'] = np.where(X.season <= 2022, 1, 2)
    print(f'Snipe: {len(X)} picks')
    return X


def test(name, X, out):
    rng = np.random.default_rng(7)
    X = X.assign(tie=rng.random(len(X))).sort_values(['day', 'score', 'tie'], ascending=[True, False, True])
    X['rank'] = X.groupby('day').cumcount() + 1
    X['n_day'] = X.groupby('day')['win'].transform('size')
    busy = X[X.n_day > TOP]
    top, rest = busy[busy['rank'] <= TOP], busy[busy['rank'] > TOP]

    def rate(w):
        return f'{100 * w.mean():.1f}% of {len(w):,}' if len(w) else '-'
    p1, p2 = top.win.mean(), rest.win.mean()
    se = np.sqrt(p1 * (1 - p1) / len(top) + p2 * (1 - p2) / len(rest))
    z = (p1 - p2) / se
    ok = (p1 - p2) >= 0.02 and z >= 1.645
    lines = [f'== {name} ==',
             f'all picks {rate(X.win)}; days with more than {TOP} picks: {busy.day.nunique()} ({len(busy):,} picks)',
             f'  top {TOP} by the ranking  {rate(top.win)}', f'  the rest            {rate(rest.win)}',
             f'  difference {100 * (p1 - p2):+.1f} pts, z {z:.2f} -> {"ADDS VALUE" if ok else "does not add value (rule: +2 pts and z >= 1.645)"}',
             f'  top 1 per day (all days) {rate(X[X["rank"] == 1].win)}']
    for h in (1, 2):
        b = busy[busy.half == h]
        lines.append(f'  half {h}: top {rate(b[b["rank"] <= TOP].win)} | rest {rate(b[b["rank"] > TOP].win)}')
    if X.rating.ne(0).any():
        agree, against = X[X.rating > 0], X[X.rating < 0]
        lines.append(f'  our line agrees {rate(agree.win)} | disagrees {rate(against.win)}')
    print('\n'.join(lines))
    out += lines + ['']


if __name__ == '__main__':
    out = []
    which = sys.argv[1:] or ['snipe', 'brick']
    if 'snipe' in which:
        test('CFB Opener Snipe (graded at the opener)', snipe(), out)
    if 'brick' in which:
        test('CBB Brick Bounce-Back (graded at the close)', brick(), out)
    with open('research_log_top_plays_backtest.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
