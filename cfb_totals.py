"""
cfb_totals.py: the college football total on the cards since 2026-12-21 (Dylan: "Build it"). FBS vs FBS.

The points-only total (totals.py) plus both teams' efficiency (EPA per play, success rate), pace and pass share, opponent-adjusted
like the rating (cfb_model.fit_stat), then pulled toward this season's average game. Everything is measured from the points model's own
current average, so it follows the scoring level of the season (without that it ran 0.9 points high).
Tested walk-forward 2019-26 on 5,872 games (cfb_totals_test.py, 'level'): average miss 13.03 -> 12.92, better in every season; close 12.60.
Weather and quarterbacks are left out. No betting edge against the close.

The proven Best spots rule for Power 4 totals was tested on the points-only total, so it keeps getting that one (total.base).
Reads the stats files the rating already saves (cfb_model.fetch_live): no extra CFBD calls, except once per new season if last season's
files are gone. Frozen weights and starting ratings (last season's finals, halved): cfb_totals_params_{year}.json; a new season's file
is made by the first build that needs it. Retrain: CFB_DATA=<folder with research_cache> python cfb_totals.py --build 2027
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

import cfb_model as cm

PARAMS = 'cfb_totals_params_{year}.json'
STATS = ['ppa', 'sr', 'plays', 'pshare']
SET = {'HL': 70, 'RIDGE': 3.0}
PRIOR_W, PRIOR_FADE, CARRY = 8.0, 35, 0.5


def add_plays(adv, box):
    """plays = rushes + pass attempts (the advanced count leaves out garbage time); pshare = pass attempts / plays."""
    b = box.drop_duplicates(['game_id', 'team'])
    ru, pa = b.rushingAttempts.map(cm._num), b.completionAttempts.map(cm._split2)
    b = b[['game_id', 'team']].assign(plays=ru + pa, pshare=pa / (ru + pa))
    return adv.drop(columns=['plays', 'pshare'], errors='ignore').merge(b, on=['game_id', 'team'], how='left')


def _season(year, get=None):
    """(games, team stats) from the files cfb_model.fetch_live saves; fetches only if one is missing."""
    paths = [f'cfbv_v2{k}_{year}.csv' for k in ('games', 'adv', 'box')]
    if get is not None and not all(map(os.path.exists, paths)):
        cm.fetch_live(get, year)
    g, adv, box = (pd.read_csv(p) for p in paths)
    return cm.parse_games(g.to_dict('records')), add_plays(adv, box)


def finals(g, adv):
    """Last season's final ratings, halved: {stat: {'O': {team}, 'D': {team}}}."""
    t, end = sorted(set(g.homeTeam) | set(g.awayTeam)), g.date.max() + pd.Timedelta(days=1)
    out = {}
    for s in STATS:
        O, D = cm.fit_stat(g, adv, t, end, s, None, 0.0, SET)
        out[s] = {k: {x: round(float(v) * CARRY, 6) for x, v in zip(t, r)} for k, r in (('O', O), ('D', D))}
    return out


def _params(year, get=None):
    path = PARAMS.format(year=year)
    if os.path.exists(path):
        return json.load(open(path, encoding='utf-8'))
    p = json.load(open(max(glob.glob(PARAMS.format(year='*'))), encoding='utf-8'))
    g, adv = _season(year - 1, get)
    if len(g) < 600:
        raise ValueError(f'only {len(g)} games saved for {year - 1}')
    p['prior'], p['year'] = finals(g, adv), year
    if not all(np.isfinite(list(r.values())).all() and any(r.values()) for s in STATS for r in p['prior'][s].values()):
        raise ValueError(f'no starting ratings for {year}')
    json.dump(p, open(path, 'w', encoding='utf-8'), indent=1)
    return p


def upgrade(base, year, get=None, asof=None, data=None):
    """base: totals.projector('cfb', ...). Returns the same kind of function (parts, games, rated), plus .base, the points-only total."""
    p = _params(year, get)
    w, prior = p['weights'], p['prior']
    g, adv = data or _season(year, get)
    asof = pd.Timestamp(asof) if asof is not None else pd.Timestamp.now().normalize() + pd.Timedelta(days=1)
    teams = sorted(set(g.homeTeam) | set(g.awayTeam) | set(prior['ppa']['O'])) if len(g) else sorted(prior['ppa']['O'])
    n, off, dfn = len(teams), 0.0, 0.0
    played = len(g) and (g.date < asof).any()
    pw = PRIOR_W * 0.5 ** ((asof - g.date.min()).days / PRIOR_FADE) if played else 0.0
    for s in STATS:
        start = np.array([prior[s][k].get(t, 0.0) for k in ('O', 'D') for t in teams])
        O, D = cm.fit_stat(g, adv, teams, asof, s, start, pw, SET) if played else (start[:n], start[n:])
        off, dfn = off + w[s] * O, dfn - w[s] * D
    off, dfn = dict(zip(teams, map(float, off))), dict(zip(teams, map(float, dfn)))

    def parts(home, away):
        q = base.parts(home, away)
        return {'average': q['average'] + p['intercept'], 'level': w['ours'] * q['level'],
                **{t: (w['ours'] * q[t][0] + off[t], w['ours'] * q[t][1] + dfn[t]) for t in (home, away)}}

    def total(home, away, neutral=False):
        b = base(home, away, neutral)
        if b != b or home not in off or away not in off:
            return np.nan
        q = parts(home, away)
        return q['average'] + q['level'] + sum(q[home]) + sum(q[away])
    total.parts, total.games, total.rated, total.base = parts, base.games, base.rated, base
    return total


def build_params(year):
    import cfb_totals_test as t
    d, data, _ = t.frame()
    tr, cols = d[d.season < year], ['ours'] + STATS
    X = tr[cols].assign(ours=tr.ours - tr.L).to_numpy(float)
    _, c = t.ridge(X, (tr.y - tr.L).to_numpy(float), X[:1])
    raw = c['b'][1:] / c['sd']
    out = {'year': year, 'trained_on': f'{int(tr.season.min())}-{year - 1}', 'intercept': round(float(c['b'][0] - (raw * c['mu']).sum()), 5),
           'weights': {k: round(float(b), 6) for k, b in zip(cols, raw)}, 'prior': finals(*data[year - 1])}
    json.dump(out, open(PARAMS.format(year=year), 'w', encoding='utf-8'), indent=1)
    print('wrote', PARAMS.format(year=year), out['intercept'], out['weights'])


if __name__ == '__main__' and '--build' in sys.argv:
    build_params(int(sys.argv[sys.argv.index('--build') + 1]))
