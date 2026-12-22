"""conf_stress.py (research, 2026-12-21): attempts to break the conference results of conf_research.py, run after them. Run: CUTS_DATA=<folder> python conf_stress.py"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import conf_research as cr
from cuts_research import won


def r(v):
    v = np.asarray(v, float)
    v = v[~np.isnan(v)]
    return f'{v.mean():.3f}/{len(v)}' if len(v) else '-'


def job(k):
    os.chdir(os.environ.get('CUTS_DATA', '.'))
    got = {}
    cr.scan = lambda out, sport, d, half, thalf: got.update(d=d)      # just the game table
    getattr(cr, k)()
    d, o = got['d'], []
    P = lambda *a: o.append(' '.join(map(str, a)))
    lg = (d.hc == d.ac) & d.hc.notna()
    yrs = sorted(d.season.unique())
    h = {b: won(d.y, d[b]) for b in ('open', 'close')}
    if k == 'cbb':
        v = {b: np.where(d.lean.isna() | (d.lean == 0), np.nan, np.where(d.lean > 0, h[b], 1 - h[b])) for b in h}
        g, big = d.lean.abs(), d.lean.abs() >= d.lean.abs()[d.season <= 2024].quantile(.75)
        P('== CBB worse net 3P%: all games', r(v['close']), 'all league games', r(v['close'][lg]), 'league games outside the Big Ten', r(v['close'][lg & (d.hc != 'Big Ten')]))
        for c in ('Big Ten', 'Big East', 'ACC', 'SEC', 'Big 12'):
            m = lg & (d.hc == c)
            P(c, 'close', r(v['close'][m]), 'open', r(v['open'][m]), 'same games open / close', r(v['open'][m & d.open.notna() & d.close.notna()]), r(v['close'][m & d.open.notna()]), '| big gaps', r(v['close'][m & big]), 'smaller gaps', r(v['close'][m & ~big]), {int(s): r(v['close'][m & (d.season == s)]) for s in yrs})
        m = lg & (d.hc == 'Big Ten')
        P('Big Ten: home side', r(v['close'][m & (d.lean > 0)]), 'road side', r(v['close'][m & (d.lean < 0)]), '| non-league Big Ten games', r(v['close'][~lg & ((d.hc == 'Big Ten') | (d.ac == 'Big Ten'))]))
        P('all league games by gap quarter', {q: r(v['close'][lg & (g > g[lg].quantile(q)) & (g <= g[lg].quantile(q + .25))]) for q in (0, .25, .5, .75)})
        away = 1 - h['close']
        for c in ('SoCon', 'Big East'):
            P('road teams', c, {int(s): r(away[lg & (d.hc == c) & (d.season == s)]) for s in yrs})
    else:
        for c in ('ACC', 'SEC', 'Big Ten', 'Big 12'):
            m = ((d.hc == c) != (d.ac == c)) & d.hc.notna() & d.ac.notna()
            opp = {b: np.where(d.hc == c, 1 - h[b], h[b]) for b in h}
            oth = np.where(d.hc == c, d.ac, d.hc)
            p4 = np.isin(oth, ['SEC', 'Big Ten', 'Big 12', 'Pac-12', 'ACC'])
            P('against', c, 'in non-league games: close', r(opp['close'][m]), 'open', r(opp['open'][m]), '| Power 4 opponents', r(opp['close'][m & p4]), 'others', r(opp['close'][m & ~p4]), {int(s): r(opp['close'][m & (d.season == s)]) for s in yrs})
    return '\n'.join(o)


if __name__ == '__main__':
    with ProcessPoolExecutor(2) as ex:
        for t in ex.map(job, ['cbb', 'cfb']):
            print(t, '\n')
