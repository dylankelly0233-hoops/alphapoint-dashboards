"""
rollover.py
AlphaPoint Sports: automatic new-season preseason files (2026-12-02; Dylan: "build the rollover into the logic")

Each of our models needs a preseason file for the new season; without it the model returns no ratings. The hourly
build (build_site.py) calls ensure() first, which writes any missing file from public data the build can reach and
the build commits it. Settings and weights are never changed: last season's file is carried forward and only the
starting point (last season's final ratings, shrunk as before) and the season dates are new. The weekly tuning keeps
re-tuning home field and source weights as before.

  NFL  nfl_v2_params_{year}.json   from March (after the Super Bowl), once nflverse has the new schedule:
       last season's final ratings recomputed from nflverse x last file's shrink; season_start from the new schedule.
       (Same math as nfl_model.build_params, which needs the local research cache; rolled 2026: identical.)
  CFB  cfb_v2_params_{year}.json   from February (after the title game): last season's final ratings from the live
       CFBD caches x last file's prior_coefs with this season's returning production and talent (2 CFBD calls, at most
       once a day until posted). If they still aren't posted 3 weeks before the season, a partial start (average
       returning production and talent) is written and upgraded once they are, until the season starts.
       v3 (refresh_cfb_v3_2027.md) needs retrained stage-2 weights from the research cache and Dylan's OK, so the build
       never makes it; if that file is committed first, there is nothing to roll.
  CBB  cbb_prior_{season}.json     already built by cbb_dashboard (cbb_model.load_prior) when the season switches in
       August; this module only checks it (and cbb_model now refuses a broken one).
  CBB v2  cbb_v2_params_{season}.json   (shadow model, weekly email comparison; since 2026-12-02) from August: last
       season's final multi-stat ratings from the build's cached cbbv_box2 / cbbv_teams files (same math as
       cbb_model_v2_test.py --params; if the cache is gone, ~26 CBBD calls at most once a day), with settings and
       stage-2 weights carried forward from last season's file. check() compares its net efficiency with the live
       model's fit of the same games (cbb_model.build_prior). Rolled 2027 from 2026: identical to the hand-built file.

Every new file must pass check(): rank correlation with last season's final ratings and spread ratio inside fixed
bounds, the right team count, all values finite. A failing file is not written, and the reason goes to the digest.
health() lists preseason files still missing (or partial) within LEAD_DAYS of a season's start: python rollover.py
--health prints them for the daily digest (data branch rollover.txt).
"""
import glob
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

LEAD_DAYS = 21
STATE = 'rollover_state.json'      # last CFBD returning-production check and last refusals (GitHub cache)
NFL_GAMES = 'https://github.com/nflverse/nfldata/raw/master/data/games.csv'
# check() bounds: rank correlation of the new start with last season's final, and its spread / last season's spread.
# Rolled-forward current files (simulated 2026-12-02): NFL 1.00 / 0.44, CFB 0.98 / 0.61 (partial 1.00 / 0.55),
# CBB 0.98 / 0.90, CBB v2 vs the live model's fit 1.00 / 1.01. The simulation matched the hand-built files: NFL within 0.007 (nflverse data revisions), CFB within
# 0.00003, CBB within 0.03 points per 100 (CBBD roster updates).
BOUNDS = {'nfl': (0.95, 0.15, 1.0, 32, 32), 'cfb': (0.80, 0.35, 1.1, 120, 140), 'cbb': (0.80, 0.5, 1.2, 330, 380)}


# ---------- shared ----------
def _state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def _save_state(st):
    json.dump(st, open(STATE, 'w'), indent=1)


def _latest(pattern, year):
    """The newest file matching pattern ({year} placeholder) for a year before `year`, as (year, path) or None."""
    rx = re.compile(re.escape(pattern).replace(re.escape('{year}'), r'(\d{4})') + '$')
    found = [(int(m.group(1)), p) for p in glob.glob(pattern.replace('{year}', '*')) if (m := rx.search(os.path.basename(p)))]
    found = [x for x in found if x[0] < year]
    return max(found) if found else None


def _rank_corr(a, b):
    ra, rb = pd.Series(a).rank().values, pd.Series(b).rank().values
    return float(np.corrcoef(ra, rb)[0, 1])


def check(sport, new, last):
    """(ok, message): new = {team: start rating}, last = {team: last season's final}, in the same units."""
    rho_min, lo, hi, n_min, n_max = BOUNDS[sport]
    vals = np.array(list(new.values()), dtype=float)
    if not np.isfinite(vals).all():
        return False, 'non-finite values'
    if not n_min <= len(new) <= n_max:
        return False, f'{len(new)} teams (expected {n_min}-{n_max})'
    common = [t for t in new if t in last]
    if len(common) < n_min:
        return False, f'only {len(common)} teams match last season'
    a, b = np.array([new[t] for t in common]), np.array([last[t] for t in common])
    rho, ratio = _rank_corr(a, b), float(a.std() / b.std()) if b.std() > 0 else 0.0
    msg = f'{len(new)} teams, rank corr {rho:.2f} with last season, spread {ratio:.2f}x'
    ok = rho >= rho_min and lo <= ratio <= hi
    return ok, msg + ('' if ok else f' (allowed: corr >= {rho_min}, spread {lo}-{hi}x)')


def _round(x, nd):
    return [round(float(v), nd) for v in x]


# ---------- NFL ----------
def nfl_target(today):
    return today.year if today.month >= 3 else None


def nfl_build(year, template_path=None, games=None):
    """New params dict for `year` (or None, reason). template: last season's file (default: newest before year)."""
    import nfl_model as nm
    import nfl_model_fetch as nmf
    if template_path is None:
        t = _latest(nm.PARAMS, year)
        if not t:
            return None, 'no earlier nfl_v2_params file to carry forward'
        template_path = t[1]
    p = json.load(open(template_path, encoding='utf-8'))
    full = games if games is not None else pd.read_csv(NFL_GAMES, low_memory=False)
    sched, prev = full[full.season == year], full[full.season == year - 1]
    if sched.empty:
        return None, f'nflverse has no {year} schedule yet'
    if prev.empty or prev.home_score.isna().any():
        return None, f'{year - 1} season not finished in nflverse'
    g = prev[prev.home_score.notna()].copy()
    for c in ('home_team', 'away_team'):
        g[c] = g[c].replace(nm.FIX)
    g['date'], g['margin'], g['neutral'] = pd.to_datetime(g.gameday), g.home_score - g.away_score, g.location.eq('Neutral')
    tg = nmf._season(year - 1).copy()
    for c in ('team', 'opp'):
        tg[c] = tg[c].replace(nm.FIX)
    tg = tg.merge(g[['game_id', 'date', 'neutral']], on='game_id')
    teams, asof, k = p['teams'], g.date.max() + pd.Timedelta(days=1), p['shrink']
    final_m = nm._fit_margin(g, teams, asof, None, 0.0, p)
    prior = {'margin': _round(final_m * k['margin'], 5)}
    for s in p['stats']:
        O, D = nm._fit_stat(tg, teams, asof, s, None, 0.0, p)
        prior[s] = _round(np.concatenate([O, D]) * k[s], 6)
    new = {**p, 'year': year, 'season_start': str(pd.to_datetime(sched.gameday).min().date()), 'prior': prior,
           'rolled_from': os.path.basename(template_path), 'built': str(date.today())}
    last = dict(zip(teams, final_m))
    return (new, last), None


def nfl_start(year, games=None, today=None):
    if games is None and (today or date.today()) < date(year, 7, 1):
        return date(year, 9, 5)                 # only look the schedule up when it matters
    try:
        full = games if games is not None else pd.read_csv(NFL_GAMES, low_memory=False, usecols=['season', 'gameday'])
        d = pd.to_datetime(full[full.season == year].gameday)
        if len(d):
            return d.min().date()
    except Exception:
        pass
    return date(year, 9, 5)


# ---------- CFB ----------
def cfb_target(today):
    return today.year if today.month >= 2 else None


def cfb_final(g, adv, teams, settings, stats):
    """Last season's final ratings, no starting point (as cfb_model_v2_test.finals: stats unweighted by date)."""
    import cfb_model as cm
    end = g.date.max() + pd.Timedelta(days=1)
    out = {'margin': dict(zip(teams, cm.fit_margin(g, teams, end, None, 0.0, settings)))}
    flat = {**settings, 'HL': 10000}
    for s in stats:
        O, D = cm.fit_stat(g, adv, teams, end, s, None, 0.0, flat)
        out[s] = (dict(zip(teams, O)), dict(zip(teams, D)))
    return out


def cfb_last_season(year, get):
    """(games, adv) for season year-1 in the live model's format, from the CFBD caches (fetch_live)."""
    import cfb_model as cm
    graw, adv, box = cm.fetch_live(get, year - 1)
    if graw.empty or adv.empty:
        return None, None
    g = cm.parse_games(graw.to_dict('records'))
    adv = cm.add_box(adv, box) if len(box) else adv
    return g, cm.add_ppd(adv, g)


def cfb_zmaps(returning, talent):
    ret = {r['team']: r.get('percentPPA') for r in returning or [] if r.get('percentPPA') is not None}
    tal = {r['team']: r['talent'] for r in talent or [] if r.get('talent') is not None}
    rv, tv = np.array(list(ret.values()), dtype=float), np.array(list(tal.values()), dtype=float)
    if len(rv) < 50 or len(tv) < 50:
        return None
    return ({t: (v - rv.mean()) / rv.std() for t, v in ret.items()}, {t: (v - tv.mean()) / tv.std() for t, v in tal.items()})


def cfb_build(year, g, adv, zm, template_path=None):
    """New params dict for `year` (or None, reason). zm: (returning z, talent z), or None for a partial start."""
    import cfb_model as cm
    if template_path is None:
        t = _latest(cm.PARAMS, year)
        if not t:
            return None, 'no earlier cfb_v2_params file to carry forward'
        template_path = t[1]
    p = json.load(open(template_path))
    co = p.get('prior_coefs')
    stats = p.get('stats', cm.STATS)
    if not co or any(f'{s}:O' not in co for s in stats):
        return None, f'{os.path.basename(template_path)} has no prior_coefs to carry forward'
    teams = sorted(set(g.homeTeam) | set(g.awayTeam))
    fin = cfb_final(g, adv, teams, p['settings'], stats)
    rz, tz = zm or ({}, {})

    def mk(key, vals):
        a, b, c = co[key][:3]
        return {t: round(float(a * v + b * v * rz.get(t, 0.0) + c * tz.get(t, 0.0)), 5) for t, v in vals.items()}
    prior = {'margin': mk('margin', fin['margin'])}
    for s in stats:
        prior[s] = {'O': mk(f'{s}:O', fin[s][0]), 'D': {} if s in cm.SYMMETRIC else mk(f'{s}:D', fin[s][1])}
    new = {**p, 'year': year, 'prior': prior, 'rolled_from': os.path.basename(template_path),
           'built': str(date.today()), 'prior_partial': zm is None}
    return (new, fin['margin']), None


def cfb_start(year):
    return date(year, 8, 23)          # week 0 is the last Saturday of August or so; the model reads games itself


# ---------- CBB ----------
def cbb_target(today):
    return today.year + 1 if today.month >= 8 else None     # cbb_dashboard builds it when its season switches


def cbb_start(season):
    return date(season - 1, 11, 3)


# ---------- CBB v2 (shadow model) ----------
CBB2_PARAMS = 'cbb_v2_params_{year}.json'
CBB2_MIN_ROWS = 10000      # D1 team-game rows in a full season's box scores (2025-26: 12,634)


def cbb2_last_season(season, get=None):
    """(box, teams) for season-1: the build's cached cbbv_box2 / cbbv_teams files, else fetched from CBBD with get
    (about 25 weekly box-score calls + 1 team call). (None, None) if neither is there."""
    import cbb_value_metrics as vm
    prev = season - 1
    bp, tp = f'cbbv_box2_{prev}.csv', f'cbbv_teams_{prev}.csv'
    if (not os.path.exists(bp) or not os.path.exists(tp)) and get is not None:
        keep = vm.SEASON
        try:
            vm.SEASON = prev
            if not os.path.exists(tp):
                vm.d1_teams()
            if not os.path.exists(bp) and len(vm.fetch_box(force=True)) < CBB2_MIN_ROWS:
                os.remove(bp)                   # failed or partial pull: try again tomorrow, don't keep it
        finally:
            vm.SEASON = keep
    if not os.path.exists(bp) or not os.path.exists(tp):
        return None, None
    box, teams = pd.read_csv(bp), sorted(set(pd.read_csv(tp)['team']))
    return (box, teams) if len(box) >= CBB2_MIN_ROWS and teams else (None, None)


def cbb2_build(season, box, teams, template_path=None):
    """
    New cbb_v2_params dict for `season` (or None, reason): last season's final multi-stat ratings (as
    cbb_model_v2_test.py --params: one fit of every game, no recency weighting, no starting point), with settings and
    stage-2 weights carried forward from last season's file (retraining stage 2 needs the local research walk).
    Also returns, for check(), last season's final efficiency margin from the live CBB model (cbb_model.build_prior).
    """
    import cbb_model as cm
    import cbb_model_v2 as cm2
    if template_path is None:
        t = _latest(CBB2_PARAMS, season)
        if not t:
            return None, 'no earlier cbb_v2_params file to carry forward'
        template_path = t[1]
    p = json.load(open(template_path))
    if not p.get('stage2'):
        return None, f'{os.path.basename(template_path)} has no stage-2 weights to carry forward'
    b = cm2.derive(box, set(teams))
    if b.empty:
        return None, f'no {season - 1} D1 box scores'
    b['_d'] = (pd.to_datetime(b.date) - pd.Timestamp(f'{season - 2}-10-01')).dt.days
    fit_, T, tau = cm2.solve(b, teams, b._d.max() + 1, None, hl=1000)
    r5 = lambda d: {k: round(float(v), 5) for k, v in d.items()}
    pr = {s: {'O': r5(v['O']), 'D': r5(v['D']), 'mu': v['mu'], 'h': v['h'], 'newO': v['newO'], 'newD': v['newD']}
          for s, v in cm2.to_prior(fit_, T, tau).items() if s in cm2.STATS}
    pr['T'], pr['tau'] = r5(T), tau
    new = {**p, 'season': season, 'prior': pr, 'rolled_from': os.path.basename(template_path),
           'built': str(date.today())}
    v1 = cm.build_prior(box, set(teams))
    last = cm._em(v1) if v1 else {}
    return (new, last), None


def cbb2_net(par):
    """Net efficiency per 100 (D is defense, higher = better, as in cbb_model._em)."""
    e = par['prior']['eff']
    return {t: e['O'][t] + e['D'][t] for t in e['O']}


# ---------- the build step ----------
def _write(path, obj, indent=None):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=indent)


def ensure(today=None, log=print):
    """Write any missing preseason file (NFL, CFB, CBB v2). Never raises: problems are logged and kept for health()."""
    today = today or date.today()
    st = _state()
    st.setdefault('refused', {})
    # NFL
    y = nfl_target(today)
    if y and not os.path.exists(f'nfl_v2_params_{y}.json'):
        try:
            res, why = nfl_build(y)
            if res:
                new, last = res
                ok, msg = check('nfl', dict(zip(new['teams'], new['prior']['margin'])), last)
                if ok:
                    _write(f'nfl_v2_params_{y}.json', new, indent=1)
                    st['refused'].pop('nfl', None)
                    log(f'  Rollover: wrote nfl_v2_params_{y}.json ({msg}, season starts {new["season_start"]})')
                else:
                    st['refused']['nfl'] = msg
                    log(f'  ! Rollover: NFL {y} start refused: {msg}')
            else:
                log(f'  Rollover: NFL {y} waiting: {why}')
        except Exception as e:
            log(f'  ! Rollover: NFL {y}: {e}')
    # CFB
    y = cfb_target(today)
    path = f'cfb_v2_params_{y}.json' if y else None
    if y:
        cur = None
        if os.path.exists(path):
            try:
                cur = json.load(open(path))
            except ValueError:
                pass
        need = not os.path.exists(path) or (cur and cur.get('prior_partial') and today < cfb_start(y))
        if need:
            try:
                import cfb_value_metrics as vm
                zm, checked = None, st.get('cfb_returning_checked')
                if checked != str(today):          # 2 CFBD calls, at most once a day
                    zm = cfb_zmaps(vm.cfbd_get('/player/returning', params={'year': y}),
                                   vm.cfbd_get('/talent', params={'year': y}))
                    st['cfb_returning_checked'] = str(today)
                    if zm is None:
                        log(f'  Rollover: CFB {y} returning production / talent not posted yet')
                late = today >= cfb_start(y) - timedelta(days=LEAD_DAYS)
                if zm is not None or (late and not os.path.exists(path)):
                    g, adv = cfb_last_season(y, vm.cfbd_get)
                    if g is None:
                        log(f'  ! Rollover: CFB {y}: no {y - 1} game data')
                    else:
                        res, why = cfb_build(y, g, adv, zm)
                        if res:
                            new, last = res
                            ok, msg = check('cfb', new['prior']['margin'], last)
                            if ok:
                                _write(path, new)
                                st['refused'].pop('cfb', None)
                                log(f'  Rollover: wrote {path} ({msg}{", partial: returning production not posted" if zm is None else ""})')
                            else:
                                st['refused']['cfb'] = msg
                                log(f'  ! Rollover: CFB {y} start refused: {msg}')
                        else:
                            st['refused']['cfb'] = why
                            log(f'  ! Rollover: CFB {y}: {why}')
            except Exception as e:
                log(f'  ! Rollover: CFB {y}: {e}')
    # CBB v2 shadow model
    y = cbb_target(today)
    path = CBB2_PARAMS.format(year=y) if y else None
    if y and not os.path.exists(path):
        try:
            import cbb_value_metrics as vm
            cached = os.path.exists(f'cbbv_box2_{y - 1}.csv') and os.path.exists(f'cbbv_teams_{y - 1}.csv')
            get = None
            if not cached and st.get('cbb2_fetched') != str(today):      # ~26 CBBD calls, at most once a day
                get, st['cbb2_fetched'] = vm.cbbd_get, str(today)
            box, teams = cbb2_last_season(y, get)
            if box is None:
                log(f'  Rollover: CBB v2 {y} waiting: no {y - 1} box scores' + ('' if cached or get else ' (CBBD retried tomorrow)'))
            else:
                res, why = cbb2_build(y, box, teams)
                if res:
                    new, last = res
                    ok, msg = check('cbb', cbb2_net(new), last)
                    if ok:
                        _write(path, new)
                        st['refused'].pop('cbb v2', None)
                        log(f'  Rollover: wrote {path} ({msg} vs the live model; stage 2 carried from {new["rolled_from"]})')
                    else:
                        st['refused']['cbb v2'] = msg
                        log(f'  ! Rollover: CBB v2 {y} start refused: {msg}')
                else:
                    st['refused']['cbb v2'] = why
                    log(f'  ! Rollover: CBB v2 {y}: {why}')
        except Exception as e:
            log(f'  ! Rollover: CBB v2 {y}: {e}')
    try:
        _save_state(st)
    except OSError:
        pass


def health(today=None):
    """Warnings for the daily digest: a preseason file missing or partial within LEAD_DAYS of the season's start."""
    today = today or date.today()
    out, refused = [], _state().get('refused', {})
    checks = [('NFL', 'nfl_v2_params_{}.json', nfl_target, nfl_start), ('CFB', 'cfb_v2_params_{}.json', cfb_target, cfb_start),
              ('CBB', 'cbb_prior_{}.json', lambda d: d.year + 1 if d.month >= 5 else None, cbb_start),
              ('CBB v2', CBB2_PARAMS.replace('{year}', '{}'), cbb_target, cbb_start)]
    for name, pat, target, start in checks:
        y = target(today)
        if not y:
            continue
        s = start(y, today=today) if name == 'NFL' else start(y)
        if not (s - timedelta(days=LEAD_DAYS) <= today < s + timedelta(days=14)):
            continue
        path = pat.format(y)
        why = refused.get(name.lower())
        if not os.path.exists(path):
            what = "the shadow v2 model (and the weekly email's model comparison) has" if name == 'CBB v2' else 'the model has'
            out.append(f'{name}: no preseason file {path} and the season starts {s:%b %d}; {what} no ratings '
                       f'until it exists{f" (last attempt refused: {why})" if why else ""}. The hourly build makes it once the data is out.')
            continue
        try:
            d = json.load(open(path))
        except ValueError:
            out.append(f'{name}: {path} is not valid JSON')
            continue
        if d.get('prior_partial'):
            out.append(f'{name}: {path} has a partial start (CFBD returning production / talent not posted); it is '
                       f'rebuilt automatically once they are, until {s:%b %d}.')
        if name == 'CBB' and not d.get('roster_adjusted') and today >= s - timedelta(days=7):
            out.append(f'CBB: {path} is not adjusted for roster turnover yet (CBBD rosters not posted or incomplete).')
    return out


if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    if '--health' in sys.argv:
        w = health()
        print('PRESEASON FILES')
        print('\n'.join(f'  ! {x}' for x in w) if w else '  all OK')
    else:
        ensure()
