"""Compare nfl_seeds.py with every real bracket since 2002 (32 teams, today's divisions). Usage: python nfl_seeds_test.py [games.csv]"""
import sys

import pandas as pd

import nfl_seeds

DIV = {'AFC East': 'BUF MIA NE NYJ', 'AFC North': 'BAL CIN CLE PIT', 'AFC South': 'HOU IND JAX TEN', 'AFC West': 'DEN KC LAC LV',
       'NFC East': 'DAL NYG PHI WAS', 'NFC North': 'CHI DET GB MIN', 'NFC South': 'ATL CAR NO TB', 'NFC West': 'ARI LA SEA SF'}
DIV = {d: t.split() for d, t in DIV.items()}
OLD = {'OAK': 'LV', 'SD': 'LAC', 'STL': 'LA'}


def main():
    g = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else 'https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    g = g[g.season >= 2002].replace({'home_team': OLD, 'away_team': OLD})
    good = bad = 0
    for yr, s in g.groupby('season'):
        wc = s[s.game_type == 'WC']
        if wc.empty:
            continue
        n = 7 if yr >= 2020 else 6
        r = s[(s.game_type == 'REG') & s.result.notna()]
        got = nfl_seeds.seeds(zip(r.home_team, r.away_team, r.home_score, r.away_score), DIV, n)
        conf = {t: d.split()[0] for d, ts in DIV.items() for t in ts}
        for c in ('AFC', 'NFC'):
            real = {(x.home_team, x.away_team) for x in wc.itertuples() if conf[x.home_team] == c}
            q = got[c]
            ours = {(q[i], q[n + (1 if n == 7 else 2) - 1 - i]) for i in range(1 if n == 7 else 2, 4)}
            bye = {x for w in s[s.game_type == 'DIV'].itertuples() for x in (w.home_team,) if conf[x] == c} if n == 7 else set()
            ok = real == ours and (n != 7 or q[0] in bye)
            good, bad = good + ok, bad + (not ok)
            if not ok:
                print(yr, c, 'ours', q, sorted(ours), 'real', sorted(real))
    print(f'{good} of {good + bad} conference brackets match')
    return bad


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
