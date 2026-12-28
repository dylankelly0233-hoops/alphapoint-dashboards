"""
nba_props.py
AlphaPoint Sports: NBA player projections (minutes, points, rebounds, assists, threes). A PRIVATE TEST (Dylan, 2026-12-27):
logged encrypted, graded by itself, shown only on the login-gated Top Plays page. Never on the public site, the data branch
or the build log (counts only). No picks, no prop lines: it is judged on accuracy only.

HOW: minutes first, then each stat from those minutes (nba_props_model.npz, learned by nba_props_fit.py on
balldontlie's 2024-25 and 2025-26 box scores; nba_props_log.py keeps the log and the page).
Inputs: this season's box scores through yesterday, tonight's spread, rest, and who is out (balldontlie's roster and injury
list: Out, Doubtful or suspended = out; Questionable counts as playing; day-to-day
keeps his last-game status). No starting lineups and no game totals, because
our feeds don't carry them. No extra API calls: it reads what nba_dashboard.py already fetched.

RULES, written before the first live projection:
  Who counts: players with 20+ expected minutes and 5+ games this season who then played. Did not play = left out.
  Two projections a game, each written once and never changed:
    early  the first build after 10:30 AM ET on game day
    late   the first build inside 75 minutes of tip-off (the main one)
  Graded the first build after the box score is in, against the player's season average and last-10 average, each scaled by
  the constant learned in training (MULT). A stat is called useful only if, over at least 1,500 graded late projections, its
  average miss is 2%+ smaller than both, with the 95% range of the gain above 0 (minutes: 3%+). The model is not changed
  while the test runs.

Run: python nba_props.py --selftest   checks the model file and the feature code on made-up players
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, 'nba_props_model.npz')
ET = 'America/New_York'
STATS = ['pts', 'reb', 'ast', 'tpm']
ALL = ['minutes'] + STATS
RAW = ['minutes', 'pts', 'reb', 'ast', 'tpm', 'fga', 'tpa', 'fta']
EARLY_FROM, LATE_MIN = 10.5, 75

MIN_X = ['e4_minutes', 'e15_minutes', 'sa_minutes', 'm1', 'm2', 'm3', 'sd_min', 'pf36', 'mar', 'abs_mar', 'rest', 'home', 'away_days',
         'games_x', 'av_min', 'av_n', 'rk_min', 'out_min', 'out_new', 'missed']
COMMON = ['home', 'mar', 'rest', 'games_x', 'away_days', 'e4_minutes', 'e15_minutes', 'tm_pts', 'tm_fga', 'al_fga', 'out_new', 'out_fga',
          'out_min', 'pm', 'pm_chg', 'pm_stat']
X = {'pts': COMMON + ['al_pts'] + [f'{e}_{c}' for e in ('e4', 'e15') for c in ('pts', 'fga', 'tpa', 'fta')] + ['rate_pts'],
     'reb': COMMON + ['al_reb', 'out_reb', 'e4_reb', 'e15_reb', 'rate_reb'],
     'ast': COMMON + ['al_ast', 'out_ast', 'e4_ast', 'e15_ast', 'rate_ast'],
     'tpm': COMMON + ['al_tpm', 'al_tpa', 'e4_tpm', 'e15_tpm', 'e4_tpa', 'e15_tpa', 'rate_tpm']}


# ---------------- features: the same code for training and for tonight ----------------
def _ew(df, keys, col, hl):
    """Average of earlier rows only, newer rows counting more."""
    return df.groupby(keys)[col].transform(lambda x: x.shift(1).ewm(halflife=hl, ignore_na=True).mean())


def features(p, here):
    """
    p: one row per player per game he played (game_id, season, date, team, opp, home, mar = expected margin for his team, pid,
    RAW, pf), plus tonight's rows with empty stats. here: {(game_id, team): players available that night}, known before tip.
    """
    p = p.sort_values(['pid', 'date'], kind='stable').reset_index(drop=True)
    g = p.groupby('pid')
    for c in RAW:
        p[f'e4_{c}'], p[f'e15_{c}'] = _ew(p, 'pid', c, 4), _ew(p, 'pid', c, 15)
    for c in ALL:
        p[f'l10_{c}'] = g[c].transform(lambda x: x.shift(1).rolling(10, min_periods=5).mean())
        s = p.groupby(['pid', 'season'])[c]
        n, tot = s.cumcount(), s.transform(lambda x: x.shift(1).fillna(0).cumsum())
        p[f'sa_{c}'] = (tot + 5 * p[f'e15_{c}']) / (n + 5)
        p[f'rate_{c}'] = p[f'e15_{c}'] / p['e15_minutes'].clip(lower=5)
    for k in (1, 2, 3):
        p[f'm{k}'] = g['minutes'].shift(k)
    p['sd_min'] = g['minutes'].transform(lambda x: x.shift(1).rolling(10, min_periods=5).std())
    p['pf36'] = _ew(p, 'pid', 'pf', 15) / p['e15_minutes'].clip(lower=5) * 36
    p['games'], p['games_x'] = g.cumcount(), p.groupby(['pid', 'season']).cumcount()
    p['away_days'] = g['date'].diff().dt.days.clip(upper=60)
    t = p.groupby(['game_id', 'date', 'team', 'opp'], as_index=False)[RAW].sum(min_count=1).sort_values(['team', 'date'])
    t['rest'] = t.groupby('team')['date'].diff().dt.days.clip(upper=7)
    t['tm_pts'], t['tm_fga'] = _ew(t, 'team', 'pts', 10), _ew(t, 'team', 'fga', 10)
    d = t.sort_values(['opp', 'date']).copy()
    for c in STATS + ['fga', 'tpa']:
        d[f'al_{c}'] = _ew(d, 'opp', c, 12)
    p = p.merge(t[['game_id', 'team', 'rest', 'tm_pts', 'tm_fga']], on=['game_id', 'team']).merge(
        d[['game_id', 'team'] + [f'al_{c}' for c in STATS + ['fga', 'tpa']]], on=['game_id', 'team'])
    p['abs_mar'] = p['mar'].abs()
    return p.merge(_roles(p, here), on=['game_id', 'team', 'pid'])


def _roles(p, here):
    """Tonight's available teammates and absent regulars, from the last game each man played for the team."""
    cols = ['e4_minutes', 'e15_minutes', 'e15_fga', 'e15_ast', 'e15_reb']
    seen, seq, out = {}, {}, []
    for (_, gid, tm), g in p.sort_values(['date', 'game_id', 'team'], kind='stable').groupby(['date', 'game_id', 'team'], sort=True):
        s = seq[tm] = seq.get(tm, 0) + 1
        mine = dict(zip(g['pid'], g[cols].fillna(0).to_numpy()))
        on = set(here.get((gid, tm), ())) | set(mine)
        near = {k: v for k, v in seen.items() if v[0] == tm and s - v[1] <= 15}
        val = {q: mine[q] if q in mine else near[q][2] for q in on if q in mine or q in near}
        m = {q: .5 * v[0] + .5 * v[1] for q, v in val.items()}
        m12 = {q: v for q, v in m.items() if v >= 12}      # rotation men only: feeds differ on who else was available
        tot, ab = sum(m12.values()), [(v[2], s - v[1]) for q, v in near.items() if q not in on and v[2][1] >= 12]
        base = (sum(a[1] for a, _ in ab), sum(a[1] for a, n in ab if n <= 4), sum(a[2] for a, _ in ab), sum(a[3] for a, _ in ab), sum(a[4] for a, _ in ab))
        for q in mine:
            miss = min(s - seen[q][1] - 1, 20) if q in seen and seen[q][0] == tm else 0
            out.append((gid, tm, q, tot - m12.get(q, 0), len(m12), 1 + sum(v > m[q] for v in m12.values())) + base + (miss,))
            seen[q] = (tm, s, mine[q])
    return pd.DataFrame(out, columns=['game_id', 'team', 'pid', 'av_min', 'av_n', 'rk_min', 'out_min', 'out_new', 'out_fga', 'out_ast', 'out_reb', 'missed'])


def mbase(d):
    return .5 * d['e4_minutes'] + .5 * d['e15_minutes']


def who_counts(f):
    return f[(mbase(f) >= 20) & (f['games_x'] >= 5) & f['l10_pts'].notna() & f['l10_minutes'].notna()]


def with_minutes(d, pm, s):
    return d.assign(pm=pm, pm_chg=pm - mbase(d), pm_stat=pm * d[f'rate_{s}'])


def sbase(d, s):
    return (.5 * d[f'e15_{s}'] + .5 * d[f'sa_{s}']) * (d['pm'] / mbase(d)).clip(.5, 1.6)


# ---------------- the saved model: plain arrays, so the build needs no machine-learning package ----------------
class Trees:
    def __init__(self, z, name):
        self.a = {k: z[f'{name}|{k}'] for k in ('feat', 'thr', 'miss', 'left', 'right', 'val', 'root')}
        self.base = float(z[f'{name}|base'])

    def predict(self, x):
        a, x = self.a, np.asarray(x, float)
        out = np.full(len(x), self.base)
        for r in a['root']:
            at = np.full(len(x), r)
            while True:
                f = a['feat'][at]
                go = f >= 0
                if not go.any():
                    break
                v = x[np.arange(len(x)), np.where(go, f, 0)]
                left = np.where(np.isnan(v), a['miss'][at] == 1, v <= a['thr'][at])
                at = np.where(go, np.where(left, a['left'][at], a['right'][at]), at)
            out += a['val'][at]
        return out


def project(f, z):
    """The players who count, with a projection and likely range for each stat."""
    d = who_counts(f).copy()
    if d.empty:
        return d
    d['p_minutes'] = np.clip(mbase(d) + Trees(z, 'minutes').predict(d[MIN_X]), 0, 48)
    for s in STATS:
        e = with_minutes(d, d['p_minutes'], s)
        for n, q in (('p', 50), ('lo', 10), ('hi', 90)):
            d[f'{n}_{s}'] = np.clip(sbase(e, s) + Trees(z, f'{s}{q}').predict(e[X[s]]), 0, None)
    return d


# ---------------- live ----------------
def _rows(players, done, season=0):
    """The feed's player rows in the features' layout."""
    side = pd.concat([done.assign(team=done['home'], opp=done['away'], home_=1, mar=np.nan), done.assign(team=done['away'], opp=done['home'], home_=0, mar=np.nan)])
    p = players[players['minutes'] > 0].copy()
    p['reb'], p['tpm'], p['tpa'], p['pid'], p['season'] = p['oreb'] + p['dreb'], p['fg3m'], p['fg3a'], p['player'], season
    p = p.drop(columns=['date']).merge(side[['game_id', 'date', 'team', 'opp', 'home_', 'mar']].rename(columns={'home_': 'home'}), on=['game_id', 'team'])
    p['date'] = pd.to_datetime(p['date'].astype(str).str[:10])
    return p[['game_id', 'season', 'date', 'team', 'opp', 'home', 'mar', 'pid', 'pf'] + RAW].astype({c: float for c in RAW + ['pf']})


def tonight(players, done, games, roster, status, z):
    """games: [(game_id, date, home, away, home margin or NaN)] -> projections."""
    import nba_shadow
    p, new, here = _rows(players, done), [], {}
    last = p.sort_values('date').groupby('pid')['team'].last()
    for gid, date, home, away, mar in games:
        for tm, opp, h, sg in ((home, away, 1, 1), (away, home, 0, -1)):
            lg = p.loc[p['team'] == tm].sort_values('date')
            played = set(lg.loc[lg['game_id'] == lg['game_id'].iloc[-1], 'pid']) if len(lg) else set()
            # nba_shadow.tonight keeps a questionable player only if he played last time; here Questionable counts as playing
            on = {q for q in roster.get(tm, set()) if q in nba_shadow.tonight(tm, roster, played, status) or 'question' in str(status.get(q, '')).lower()}
            here[(gid, tm)] = on
            for q in on:
                if last.get(q) == tm:
                    new.append({'game_id': gid, 'season': 0, 'date': pd.Timestamp(date), 'team': tm, 'opp': opp, 'home': h, 'mar': sg * mar, 'pid': q})
    if not new:
        return None
    ids = {g[0] for g in games}
    f = features(pd.concat([p[~p['game_id'].isin(ids)], pd.DataFrame(new)], ignore_index=True), here)
    return project(f[f['game_id'].isin(ids)], z)


def _pack(d, mult):
    r1 = lambda v: round(float(v), 1)
    return [[r.pid, r.team] + [r1(getattr(r, f'p_{s}')) for s in ALL] + [r1(v) for s in STATS for v in (getattr(r, f'lo_{s}'), getattr(r, f'hi_{s}'))] +
            [round(mult[k][s] * float(getattr(r, f'{k}_{s}')), 2) for k in ('sa', 'l10') for s in ALL] for r in d.itertuples()]


def update(days, players, done, names, now=None):
    """Called by nba_dashboard after its data is in: grade finished games, then log tonight's. Never raises; prints counts only."""
    try:
        import nba_props_log as pl
        import pro_feeds as pf
        if not pl.tp.ready() or players is None or not os.path.exists(MODEL):
            print('  NBA player projections: off (no key, stats or model)')
            return
        now = now or pd.Timestamp.now(tz=ET)
        z = np.load(MODEL)
        mult = json.loads(str(z['mult']))
        log = pl.read()                                # stops here, writing nothing, if any line can't be read
        have = {(r['type'], r['gid']) for r in log}
        new = []
        box = {g: x.drop_duplicates('player').set_index('player') for g, x in
               players[players['minutes'] > 0].assign(reb=lambda d: d['oreb'] + d['dreb']).groupby('game_id')}
        for r in log:                                  # grades: the actual line for each projected player who played
            if r['type'] in ('early', 'late') and r['gid'] in box and ('g_' + r['type'], r['gid']) not in have:
                b = box[r['gid']]
                act = {q: [int(v) for v in b.loc[q, ['minutes', 'pts', 'reb', 'ast', 'fg3m']]] for q in {x[0] for x in r['p']} if q in b.index}
                new.append({'type': 'g_' + r['type'], 'gid': r['gid'], 'a': act})
        due = {}
        for _, gs in days:
            for g in gs:
                k = pd.Timestamp(g['kick'])
                k = (k if k.tzinfo else k.tz_localize('UTC')).tz_convert(ET)
                mins, gid = (k - now).total_seconds() / 60, pf.game_id(k.strftime('%Y-%m-%d'), g['away'], g['home'])
                if g['score'] or mins <= 0 or k.date() != now.date():
                    continue
                kind = 'late' if mins <= LATE_MIN else 'early' if now.hour + now.minute / 60 >= EARLY_FROM else None
                if kind and (kind, gid) not in have:
                    m = g.get('market')
                    due[gid] = (kind, k, (gid, k.strftime('%Y-%m-%d'), g['home'], g['away'], float(m) if m is not None and m == m else np.nan))
        n = 0
        if due:
            roster, feed = pf.nba_rosters(), pf.nba_injuries(names)
            if not roster or not feed:
                print('  ! NBA player projections: no roster or injury list')
            else:
                status = {i['athlete']['displayName']: i['status'] for t in feed for i in t['injuries']}
                out = tonight(players, done, [v[2] for v in due.values()], roster, status, z)
                for gid, x in (out.groupby('game_id') if out is not None and len(out) else []):
                    kind, k, g = due[gid]
                    new.append({'type': kind, 'gid': gid, 'at': now.isoformat(timespec='minutes'), 'tip': k.isoformat(timespec='minutes'), 'home': g[2], 'away': g[3],
                                'mar': None if g[4] != g[4] else g[4], 'p': _pack(x, mult)})
                    n += len(x)
        pl.append(new)
        print(f'  NBA player projections (private): {n} players logged in {sum(r["type"] in ("early", "late") for r in new)} games, '
              f'{sum(r["type"].startswith("g_") for r in new)} graded')
    except Exception as e:
        print(f'  ! NBA player projections skipped: {type(e).__name__}')


def _selftest():
    z, rng = np.load(MODEL), np.random.default_rng(1)
    teams, rows, sched = ['AAA', 'BBB'], [], []
    for d in range(12):
        gid = f'202611{d + 1:02d}_AAA_BBB'
        sched.append({'game_id': gid, 'date': f'2026-11-{d + 1:02d}', 'home': 'BBB', 'away': 'AAA'})
        for t in teams:
            for i in range(9):
                if (t, i) == ('AAA', 0) and d >= 9:
                    continue                           # AAA's top man gets hurt
                m = [36, 34, 32, 30, 28, 24, 20, 18, 14][i] + rng.integers(-3, 4)
                rows.append(dict(game_id=gid, date=f'2026-11-{d + 1:02d}', team=t, player=f'{t}{i}', minutes=m, pts=m // 2, fga=m // 3, fg3m=m // 15, fg3a=m // 8,
                                 fta=2, oreb=1, dreb=m // 8, ast=m // 9, pf=2))
    roster, st = {t: {f'{t}{i}' for i in range(9)} for t in teams}, {'AAA0': 'Out', 'BBB1': 'Questionable'}
    o = tonight(pd.DataFrame(rows), pd.DataFrame(sched), [('20261115_AAA_BBB', '2026-11-15', 'BBB', 'AAA', 4.0)], roster, st, z)
    assert 'AAA0' not in set(o['pid']) and {'BBB1', 'AAA1'} <= set(o['pid']) and o[[f'p_{s}' for s in ALL]].notna().all().all()
    assert (o.loc[o['team'] == 'AAA', 'out_min'] > 25).all() and (o.loc[o['team'] == 'BBB', 'out_min'] == 0).all()
    assert o['p_minutes'].between(12, 44).all() and (o['lo_pts'] <= o['hi_pts']).all()
    print('nba_props self-test passed:', len(o), 'players')


if __name__ == '__main__' and '--selftest' in sys.argv:
    _selftest()
