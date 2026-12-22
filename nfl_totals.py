"""
nfl_totals.py: the live NFL total (Dylan, 2026-12-21: "Build, no QB").

total = intercept + a x (the points-only total, totals.py) + weights x both teams' efficiency (EPA and success rate), pace
(plays) and pass rate over expected, each adjusted for opponents and recency. Weights come from past seasons only.
nfl_totals_test.py, 4,514 games 2010-26, each judged from earlier games only: average miss 10.90 -> 10.72, better in both halves
(95% range of the gain 0.11 to 0.25 points). Most of it is that the points-only total strayed too far from average.
Left out: wind (no gain once the forecast is allowed to be off) and backup quarterbacks (Dylan's rule: explained, never in our
numbers). It does not beat the closing total. totals.json and Our pricing still use the points-only total's smaller share of a
gap (0.13), which is the cautious choice.

nfl_totals_params_{year}.json holds the weights and the season's starting ratings. A new season's file is written by the first
build that needs it: same weights, last season's final ratings halved. Local rebuild with new weights:
  NFL_DATA=<folder with research_cache> python nfl_totals.py --build 2026
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

import nfl_model as nm

PARAMS = 'nfl_totals_params_{year}.json'
STATS = ['epa', 'sr', 'plays', 'proe']
CARRY = 0.5
SET = {'HL': 90, 'RIDGE': 2.0, 'PRIOR_W': 4.0, 'PRIOR_FADE': 42}      # as in nfl_model_v2_test.py


def _team_games(year):
    import nfl_model_fetch as nmf
    g, tg = nm._games(year), nmf._season(year).copy()
    for c in ('team', 'opp'):
        tg[c] = tg[c].replace(nm.FIX)
    return tg.merge(g[['game_id', 'date', 'neutral']], on='game_id')


def _start(year):
    g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
    return str(g[g.season == year].gameday.min())


def _params(year):
    path = PARAMS.format(year=year)
    if os.path.exists(path):
        return json.load(open(path, encoding='utf-8'))
    p = json.load(open(max(glob.glob(PARAMS.format(year='*'))), encoding='utf-8'))
    tg = _team_games(year - 1)
    end = tg.date.max() + pd.Timedelta(days=1)
    p['prior'] = {s: [round(float(x) * CARRY, 6) for x in np.concatenate(nm._fit_stat(tg, p['teams'], end, s, None, 0.0, SET))] for s in STATS}
    p['year'], p['season_start'] = year, _start(year)
    if not all(np.isfinite(v).all() for v in p['prior'].values()) or p['season_start'] == 'nan':
        raise ValueError(f'no starting ratings for {year}')
    json.dump(p, open(path, 'w', encoding='utf-8'), indent=1)
    return p


def upgrade(base, year, asof=None):
    """base: totals.projector('nfl', ...). Returns the same kind of function (parts, games, rated) for the live total."""
    p = _params(year)
    teams, w = p['teams'], p['weights']
    ix = {t: i for i, t in enumerate(teams)}
    asof = pd.Timestamp(asof) if asof is not None else pd.Timestamp.now().normalize() + pd.Timedelta(days=1)
    pw = SET['PRIOR_W'] * 0.5 ** ((asof - pd.Timestamp(p['season_start'])).days / SET['PRIOR_FADE'])
    try:
        tg = _team_games(year)
    except Exception:                      # before Week 1 there is no play-by-play file yet: start from last season's ratings
        if asof > pd.Timestamp(p['season_start']) + pd.Timedelta(days=4):
            raise
        tg = pd.DataFrame(columns=['date', 'team', 'opp', 'home', 'neutral', *STATS]).astype({'date': 'datetime64[ns]'})
    fit = {s: nm._fit_stat(tg, teams, asof, s, np.array(p['prior'][s]), pw, SET) for s in STATS}
    off = {t: sum(w[s] * float(fit[s][0][i]) for s in STATS) for t, i in ix.items()}
    dfn = {t: -sum(w[s] * float(fit[s][1][i]) for s in STATS) for t, i in ix.items()}

    def total(home, away, neutral=False):
        b = base(home, away, neutral)
        return p['intercept'] + w['ours'] * b + sum(off[t] + dfn[t] for t in (home, away)) if home in ix and away in ix else np.nan

    def parts(home, away):
        q = base.parts(home, away)
        return {'average': p['intercept'] + w['ours'] * q['average'], 'level': w['ours'] * q['level'],
                **{t: (w['ours'] * q[t][0] + off[t], w['ours'] * q[t][1] + dfn[t]) for t in (home, away)}}
    total.parts, total.games, total.rated = parts, base.games, base.rated
    return total


def build_params(year):
    import nfl_totals_test as t
    import nfl_model_v2_test as v2
    d, tg, g = t.frame()
    tr = d[d.season < year]
    cols = ['ours'] + STATS
    X, y = tr[cols].to_numpy(float), tr.y.to_numpy(float)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    _, c = t.ridge(X, y, X[:1])
    raw = c['b'][1:] / sd
    last = tg[tg.season == year - 1]
    end = g[(g.season == year - 1) & g.game_id.isin(set(tg.game_id))].date.max() + pd.Timedelta(days=1)
    prior = {s: [round(float(x) * CARRY, 6) for x in np.concatenate(v2.fit_stat(last, v2.TEAMS, end, s))] for s in STATS}
    out = {'year': year, 'teams': v2.TEAMS, 'season_start': str(g[g.season == year].date.min().date()), 'trained_on': f'{int(tr.season.min())}-{year - 1}',
           'intercept': round(float(c['b'][0] - (raw * mu).sum()), 5), 'weights': {k: round(float(b), 6) for k, b in zip(cols, raw)}, 'prior': prior}
    json.dump(out, open(PARAMS.format(year=year), 'w', encoding='utf-8'), indent=1)
    print('wrote', PARAMS.format(year=year), out['intercept'], out['weights'])


if __name__ == '__main__' and '--build' in sys.argv:
    build_params(int(sys.argv[sys.argv.index('--build') + 1]))
