"""
injury_line_test.py (research, 2026-11-30): does adding injury values to our projected line bring it closer to actual
results (not just the close)? Rule fixed before running (copied here from the pre-registration):

CBB (player values, cbb_players)
- Games: projections_cbb.csv rows with a final in results_cbb.csv, ours_last and market_last present.
- Who was out (hindsight proxy for the out/doubtful report): from CBBD player box scores this season, a player is
  'out' for game g if he played in at least one earlier game of his team this season, averaged 10+ minutes in those
  games, and has no minutes in game g.
- Points: value = cbb_players.player_values() value (season-to-date PORPAG blended with last season; uses games after
  g too: a known leak in the size, not the result). Counted = value x (1 - priced_in), priced_in = share of the
  team's earlier games he missed x min(1, team's earlier games / 10): the live 'counted tonight' rule.
- Adjusted line (home margin) = ours_last - counted_home + counted_away.
- Metric: mean absolute error vs the actual home margin. Close (market_last) MAE shown for information only.
- Adopt into Projected only if ALL hold: (1) affected games (|counted_home - counted_away| >= 0.5) n >= 300;
  (2) adjusted MAE < unadjusted MAE on affected games in BOTH halves by kickoff date; (3) paired bootstrap (2,000
  resamples, seed 0) 95% low end of (MAE_unadj - MAE_adj) on affected games > 0; (4) MAE on all games not worse.
NFL: projections_nfl.csv has too few logged games for the 300 bar; reported, not adopted.

Writes injury_line_test.txt (summary). Player boxes cached in research_cache/cbb_pbox_{season}.json.
"""
import json
import os

import numpy as np
import pandas as pd

import cbb_players as cp
import cbb_value_metrics as vm

MIN_MPG, AFFECTED, BAR_N, BOOT = 10.0, 0.5, 300, 2000


def player_boxes():
    path = f'research_cache/cbb_pbox_{vm.SEASON}.json'
    if os.path.exists(path) and (pd.Timestamp.now() - pd.Timestamp(os.path.getmtime(path), unit='s')).total_seconds() < 6 * 3600:
        return json.load(open(path, encoding='utf-8'))
    rows = {}
    for a, b in vm._windows(vm.SEASON):
        for g in vm.cbbd_get('/games/players', {'season': vm.SEASON, 'startDateRange': a, 'endDateRange': b}):
            rows[f"{g['gameId']}|{g['team']}"] = {
                'gid': g['gameId'], 'date': g['startDate'], 'team': g['team'], 'opp': g['opponent'],
                'played': {p['name']: p.get('minutes') or 0 for p in g.get('players') or []}}
    os.makedirs('research_cache', exist_ok=True)
    json.dump(list(rows.values()), open(path, 'w', encoding='utf-8'))
    return list(rows.values())


def counted_by_game(boxes, values):
    """{(team, opp, utc date): counted points the team was missing}, by the rule above."""
    val = {(r.team, cp._norm(r.name)): float(r.value) for r in values.itertuples()}
    df = pd.DataFrame(boxes)
    df['t'] = pd.to_datetime(df['date'], utc=True)
    out, detail = {}, []
    for team, g in df.sort_values('t').groupby('team'):
        hist = {}                              # name -> [games played, minutes]
        n_before = 0
        for r in g.itertuples():
            on = {k for k, m in r.played.items() if m and m > 0}
            tot = 0.0
            if n_before:
                for name, (gp, mins) in hist.items():
                    if name in on or mins / gp < MIN_MPG:
                        continue
                    v = val.get((team, cp._norm(name)))
                    if v is None:
                        continue
                    priced = (n_before - gp) / n_before * min(1.0, n_before / cp.FULL_DISCOUNT_GAMES)
                    tot += v * (1 - priced)
                    detail.append((team, name, v))
            out[(team, r.opp, r.t.strftime('%Y-%m-%d'))] = round(tot, 2)
            for k, m in r.played.items():
                if m and m > 0:
                    h = hist.setdefault(k, [0, 0.0])
                    h[0] += 1
                    h[1] += m
            n_before += 1
    return out


def mae(x):
    return float(np.mean(np.abs(x)))


def cbb():
    proj = pd.read_csv('projections_cbb.csv')
    res = pd.read_csv('results_cbb.csv')
    d = proj.merge(res[['game_id', 'result']], on='game_id').dropna(subset=['ours_last', 'market_last', 'result'])
    counted = counted_by_game(player_boxes(), cp.player_values())
    rows = []
    for r in d.itertuples():
        day = pd.Timestamp(r.kickoff).tz_convert('UTC')
        keys = [day.strftime('%Y-%m-%d'), (day - pd.Timedelta(days=1)).strftime('%Y-%m-%d'),
                (day + pd.Timedelta(days=1)).strftime('%Y-%m-%d')]
        h = next((counted[(r.home, r.away, k)] for k in keys if (r.home, r.away, k) in counted), None)
        a = next((counted[(r.away, r.home, k)] for k in keys if (r.away, r.home, k) in counted), None)
        if h is None or a is None:
            continue
        rows.append({'kick': day, 'result': r.result, 'ours': r.ours_last, 'close': r.market_last,
                     'adj': r.ours_last - h + a, 'net': a - h})
    x = pd.DataFrame(rows).sort_values('kick').reset_index(drop=True)
    lines = [f'CBB: {len(d)} logged games with a final; {len(x)} matched to player boxes.']

    def block(df, label):
        e0, e1, ec = df['ours'] - df['result'], df['adj'] - df['result'], df['close'] - df['result']
        return (f'  {label}: n={len(df)}  MAE ours {mae(e0):.2f}  ours+injuries {mae(e1):.2f}  '
                f'(gain {mae(e0) - mae(e1):+.3f})  close {mae(ec):.2f}  |  distance to close: ours '
                f'{mae(df["ours"] - df["close"]):.2f}, ours+inj {mae(df["adj"] - df["close"]):.2f}')
    aff = x[x['net'].abs() >= AFFECTED].reset_index(drop=True)
    lines.append(block(x, 'All games'))
    lines.append(block(aff, f'Affected (|net| >= {AFFECTED})'))
    half = len(aff) // 2
    h1, h2 = aff.iloc[:half], aff.iloc[half:]
    lines += [block(h1, 'Affected, first half'), block(h2, 'Affected, second half')]
    rng = np.random.default_rng(0)
    d0, d1 = (aff['ours'] - aff['result']).abs().values, (aff['adj'] - aff['result']).abs().values
    gains = [np.mean(d0[i] - d1[i]) for i in (rng.integers(0, len(aff), len(aff)) for _ in range(BOOT))] if len(aff) else [0]
    lo, hi = np.percentile(gains, [2.5, 97.5])
    lines.append(f'  Bootstrap 95% CI of MAE gain on affected games: {lo:+.3f} to {hi:+.3f}')
    gain = lambda df: mae(df['ours'] - df['result']) - mae(df['adj'] - df['result'])
    checks = {'n >= 300': len(aff) >= BAR_N, 'both halves better': len(aff) > 1 and gain(h1) > 0 and gain(h2) > 0,
              'CI low end > 0': lo > 0, 'all games not worse': gain(x) >= 0}
    lines.append('  Rule: ' + ', '.join(f'{k} {"PASS" if v else "FAIL"}' for k, v in checks.items())
                 + f'  ->  {"ADOPT" if all(checks.values()) else "do not adopt"}')
    return lines


def nfl():
    p = pd.read_csv('projections_nfl.csv')
    res = pd.read_csv('results_nfl.csv')
    n = len(p.merge(res[['game_id']], on='game_id'))
    return [f'NFL: {len(p)} logged games, {n} with a final: below the {BAR_N}-game bar; not testable on logged lines yet.']


if __name__ == '__main__':
    out = cbb() + nfl()
    open('injury_line_test.txt', 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    print('\n'.join(out))
