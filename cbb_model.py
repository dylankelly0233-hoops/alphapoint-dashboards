"""
cbb_model.py
AlphaPoint Sports — our own college basketball rating, built for the spread
Dylan Kelly

Adjusted efficiency (KenPom-style) from collegebasketballdata.com box scores:
  offense / defense  points per 100 possessions, adjusted for opponent and home court:
                     eff(team vs opp) = μ + O[team] − D[opp] + h·home        (home = +1 / −1 / 0 neutral)
  tempo              possessions per game: poss = τ + T[team] + T[opp]
Both are weighted ridge regressions over every D1-vs-D1 game played so far, with recent games
weighted more (half-life HALF_LIFE days) and shrinkage RIDGE toward average.

The spread projection uses THIS game's tempo, not a league-wide average:
  possessions = τ + T[home] + T[away]
  margin      = possessions / 100 × [(O[home] − D[away]) − (O[away] − D[home]) + 2h]   (no h at a neutral site)
A 10-point efficiency gap is worth ~6 points between two slow teams but ~7.5 between two fast ones;
converting with one fixed possession count mis-sizes every slow-vs-slow and fast-vs-fast line.

Settings below were chosen by walk-forward backtest on the 2025-26 season (cbb_model_backtest.py).

Last-season starting point (since 2026-11-18): each team's offense, defense and tempo start from last season's
final ratings (cbb_prior_{season}.json, built from last season's box scores) and this season's games pull them
away, each prior worth PRIOR_W games. Walk-forward on 2025-26 and 2026-27: November gap to the close
7.4 -> 4.5 and 8.9 -> 4.9 points, November miss vs results 15.0 -> 13.3, December 12.6 -> 12.4, January on
unchanged (11.3), so the model can join the blend from opening night. Not a betting edge: 3+ point
disagreements with the close still win ~50%. Regressing the prior (60-90%) and capping blowouts tested worse.

Roster turnover (since 2026-11-24, cbb_prior_test.py): the starting point is adjusted for who is still on the roster,
from CollegeBasketballData rosters and player stats. prior EM = last EM x (a + b x returning-minutes share)
+ c x roster value change (this season's roster's last-season PORPAG, transfers included, vs the team's own, per
minute). Fit on one season's turnover, tested walk-forward on the other (pre-set rule: better in both seasons through
December, no worse after): average miss through Dec 9.70 -> 9.59 (2024-25) and 10.00 -> 9.92 (2025-26), after
January 8.85 -> 8.81 and 8.91 -> 8.86; 2026-27 so far 10.88 -> 10.68. The weights came out nearly the same in both
seasons (a 0.71 / 0.72, b 0.37 / 0.48, c 3.3 / 2.6); ROSTER_COEF is their average.
"""

import json
import os

from datetime import date

import numpy as np
import pandas as pd

HALF_LIFE = 120      # days
RIDGE     = 1.0      # shrinkage, in games' worth of evidence
MIN_POSS  = 50       # ignore box scores with implausible possession counts
PRIOR_W   = 6.0      # last season's rating counts as this many games (walk-forward best of 3 / 6 / 10)
PRIOR_PATH = 'cbb_prior_{season}.json'
ROSTER_COEF = (0.715, 0.42, 2.95)   # a, b, c above
MIN_ROSTERS = 330    # D1 teams with a CBBD roster before the roster adjustment runs (2026-27: 365)


def _games(box, teams, asof=None):
    """D1-vs-D1 team-game rows before `asof` with possessions and per-100 offensive efficiency."""
    g = box[box['team'].isin(teams) & box['opponent'].isin(teams) & (box['poss'] >= MIN_POSS)].copy()
    if asof is not None:
        g = g[g['date'] < str(asof)]
    g['eff'] = 100 * g['pts'] / g['poss']
    return g


def build_prior(box, teams):
    """Last season's final ratings (no recency weighting) as next season's starting point."""
    m = fit(box, teams, half_life=1000)
    if not m:
        return None
    pct = lambda d: float(np.percentile(list(d.values()), 15))     # teams new to D1 start near the bottom
    return {'O': m['O'], 'D': m['D'], 'T': m['T'], 'mu': m['mu'], 'tau': m['tau'], 'h': m['h'],
            'new_O': pct(m['O']), 'new_D': pct(m['D'])}


def roster_turnover(season, cbbd_get):
    """{team: (returning-minutes share, roster value change per minute)} from last season's player stats and this
    season's rosters (CollegeBasketballData). Empty if either can't be fetched."""
    stats = cbbd_get('/stats/player/season', {'season': season - 1}) or []
    rosters = cbbd_get('/teams/roster', {'season': season}) or []
    if not stats or not rosters:
        return {}
    pl = pd.DataFrame([{'athlete': r.get('athleteId'), 'team': r.get('team'), 'minutes': r.get('minutes') or 0,
                        'porpag': r.get('PORPAG')} for r in stats])
    pl = pl[pl.minutes > 0].copy()
    pl['val'] = pl.porpag.fillna(0).clip(-2, 8) * pl.minutes
    ro = pd.DataFrame([{'team': t['team'], 'athlete': p.get('id')} for t in rosters for p in t.get('players') or []])
    # 2026-12-02 (rollover.py): rosters trickle in over the summer; a team with no roster yet would count as losing
    # everyone, so wait until nearly every team has one, and adjust only teams that do.
    if ro.empty or ro['team'].nunique() < MIN_ROSTERS:
        return {}
    has_roster = set(ro['team'])
    team_min, team_val = pl.groupby('team').minutes.sum(), pl.groupby('team').val.sum()
    on = ro.merge(pl, on='athlete', how='left', suffixes=('', '_prev'))
    stay = on[on.team == on.team_prev].groupby('team').minutes.sum()
    roster_val = on.groupby('team').val.sum()
    out = {}
    for t, tm in team_min.items():
        if tm > 0 and t in has_roster:
            out[t] = (float(stay.get(t, 0.0) / tm), float((roster_val.get(t, 0.0) - team_val.get(t, 0.0)) / tm))
    return out


def adjust_for_roster(prior, turnover, coef=ROSTER_COEF):
    """Shift each team's starting offense and defense for roster turnover (half the change to each)."""
    a, b, c = coef
    O, D = dict(prior['O']), dict(prior['D'])
    for t, (ret, dval) in turnover.items():
        if t in O:
            em = O[t] + D[t]
            shift = (em * (a + b * ret) + c * dval - em) / 2
            O[t], D[t] = O[t] + shift, D[t] + shift
    return {**prior, 'O': O, 'D': D, 'roster_adjusted': True}


def _em(prior):
    return {t: prior['O'][t] + prior['D'][t] for t in prior['O']}


def _checked(adjusted, base):
    """The roster-adjusted start if it passes rollover.check against last season's final ratings, else None."""
    import rollover
    ok, msg = rollover.check('cbb', _em(adjusted), _em(base))
    print(f"  CBB season start {'adjusted for roster turnover' if ok else 'roster adjustment REFUSED'}: {msg}")
    return adjusted if ok else None


def _save_prior(path, prior):
    with open(path, 'w') as f:
        json.dump({k: ({t: round(v, 4) for t, v in x.items()} if isinstance(x, dict) else
                       (round(x, 4) if isinstance(x, float) else x)) for k, x in prior.items()}, f)


def load_prior(season, prev_box=None, prev_teams=None, cbbd_get=None):
    """
    This season's starting point: the saved file, or built from last season's box scores (and saved). With cbbd_get,
    a saved file that predates the roster adjustment is adjusted once and saved again.
    """
    path = PRIOR_PATH.format(season=season)
    if os.path.exists(path):
        with open(path) as f:
            prior = json.load(f)
        if prior.get('roster_adjusted') or cbbd_get is None:
            return prior
        turnover = roster_turnover(season, cbbd_get)
        adj = _checked(adjust_for_roster(prior, turnover), prior) if turnover else None
        if not adj:
            return prior
        _save_prior(path, adj)
        return adj
    if prev_box is None or prev_box.empty:
        return None
    prior = build_prior(prev_box, prev_teams)
    if not prior:
        return None
    import rollover
    ok, msg = rollover.check('cbb', _em(prior), _em(prior))      # team count, finite values
    if not ok:
        print(f'  ! CBB season start from {season - 1} box scores REFUSED: {msg}')
        return None
    if cbbd_get is not None:
        turnover = roster_turnover(season, cbbd_get)
        prior = (_checked(adjust_for_roster(prior, turnover), prior) or prior) if turnover else prior
    _save_prior(path, prior)
    return prior


def fit(box, teams, asof=None, half_life=HALF_LIFE, ridge=RIDGE, prior=None, prior_w=PRIOR_W):
    """
    Fit offense, defense and tempo for every team in `teams` from games before `asof` (default: all).
    prior: last season's ratings (load_prior); each team is pulled toward it with the weight of prior_w games.
    Returns dict(O, D, T: {team: value}, mu, tau, h, n_games: {team: games}, prior: bool).
    """
    teams = sorted(set(teams))
    g = _games(box, set(teams), asof)
    if g.empty and not prior:
        return None
    if prior is None:
        prior_w = 0.0
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    ref = pd.Timestamp(asof or date.today())
    w = 0.5 ** ((ref - pd.to_datetime(g['date'])).dt.days.clip(lower=0).values / half_life)
    sw = np.sqrt(w)

    # Efficiency: one row per team-game (each game appears twice, once from each side)
    ti, oi = g['team'].map(idx).to_numpy(dtype=int), g['opponent'].map(idx).to_numpy(dtype=int)   # int even when empty (pandas 3)
    X = np.zeros((len(g), 2 * n + 2))
    X[np.arange(len(g)), ti] = 1                  # offense of the team
    X[np.arange(len(g)), n + oi] = -1             # defense of the opponent (higher D = better defense)
    X[:, 2 * n] = g['home'].values                # home court
    X[:, 2 * n + 1] = 1                           # league average
    reg = np.full(2 * n + 2, ridge + prior_w)
    reg[2 * n:] = 1e-6
    target = np.zeros(2 * n + 2)                  # reg * target = prior_w * last season (the ridge still pulls to 0)
    if prior:
        target[:n] = [prior['O'].get(t, prior['new_O']) for t in teams]
        target[n:2 * n] = [prior['D'].get(t, prior['new_D']) for t in teams]
        target[:2 * n] *= prior_w / (ridge + prior_w)
        target[2 * n], target[2 * n + 1] = prior['h'], prior['mu']
    A = X * sw[:, None]
    beta = np.linalg.solve(A.T @ A + np.diag(reg), A.T @ (g['eff'].values * sw) + reg * target)
    O, D = beta[:n], beta[n:2 * n]
    O, D = O - O.mean(), D - D.mean()

    # Tempo: one row per game
    one = g.drop_duplicates('game_id')
    ti, oi = one['team'].map(idx).to_numpy(dtype=int), one['opponent'].map(idx).to_numpy(dtype=int)
    w1 = np.sqrt(0.5 ** ((ref - pd.to_datetime(one['date'])).dt.days.clip(lower=0).values / half_life))
    Xt = np.zeros((len(one), n + 1))
    Xt[np.arange(len(one)), ti] += 1
    Xt[np.arange(len(one)), oi] += 1
    Xt[:, n] = 1
    regt = np.full(n + 1, ridge + prior_w)
    regt[n] = 1e-6
    tt = np.zeros(n + 1)
    if prior:
        tt[:n] = [prior['T'].get(t, 0.0) * prior_w / (ridge + prior_w) for t in teams]
        tt[n] = prior['tau']
    At = Xt * w1[:, None]
    bt = np.linalg.solve(At.T @ At + np.diag(regt), At.T @ (one['poss'].values * w1) + regt * tt)
    T = bt[:n] - bt[:n].mean()
    games = g.groupby('team').size().to_dict()
    few = len(g) < 200                            # opening days: league home edge / pace from last season
    return {'O': dict(zip(teams, O)), 'D': dict(zip(teams, D)), 'T': dict(zip(teams, T)),
            'mu': float(beta[2 * n + 1]), 'h': prior['h'] if prior and few else float(beta[2 * n]),
            'tau': prior['tau'] if prior and few else float(bt[n] + 2 * bt[:n].mean()),
            'n_games': games, 'prior': bool(prior)}


def project(model, home, away, neutral=False):
    """Projected home margin (points) and possessions for one game; (nan, nan) if a team is unrated."""
    if not model or home not in model['O'] or away not in model['O']:
        return np.nan, np.nan
    O, D, T = model['O'], model['D'], model['T']
    poss = model['tau'] + T[home] + T[away]
    em = (O[home] - D[away]) - (O[away] - D[home]) + (0 if neutral else 2 * model['h'])
    return poss / 100 * em, poss


def team_ratings(model):
    """One number per team for the power table: adjusted efficiency margin at league-average tempo, in points."""
    if not model:
        return {}
    return {t: (model['O'][t] + model['D'][t]) * model['tau'] / 100 for t in model['O']}


def style(model):
    """{team: dict(adj_o, adj_d, tempo)} in readable units (per-100 efficiencies, possessions per game)."""
    if not model:
        return {}
    return {t: {'adj_o': model['mu'] + model['O'][t], 'adj_d': model['mu'] - model['D'][t],
                'tempo': model['tau'] + model['T'][t]} for t in model['O']}     # possessions vs an average opponent
