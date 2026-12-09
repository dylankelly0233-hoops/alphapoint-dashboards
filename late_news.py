"""
late_news.py — AlphaPoint Sports: late news our notes missed (Dylan, 2026-12-08: track it before deciding on paying for X).

Run twice a day by audit.yml, on games that started 5 to 60 hours ago and that the Research Assistant had covered. Two signs:
  missed   CBB: a regular (24+ minutes a game, played the team's last game) who sat, and whose name was nowhere in the notes or
           the Injury Wire as they stood at tip-off (read from git history, so later edits don't count)
  move     every sport: the line moved MOVE+ in about the last 4 hours and the notes on that game didn't change in that time.
           A hint that news broke, not proof.
reports/late_news.csv: one row per covered game, so misses have a denominator. summary() goes in the weekly email.
Neither sign says whether X would have had it: that is checked by hand before deciding (a short list).
"""
import csv
import json
import os
import re
import subprocess

import pandas as pd

OUT = os.path.join('reports', 'late_news.csv')
COLS = ['date', 'sport', 'game_id', 'game', 'move', 'missed']
MOVE = {'nfl': 1.5, 'cfb': 2.0, 'cbb': 2.0, 'nba': 2.0, 'nhl': 5.0}      # points; NHL: win chance
LATE_H, REGULAR_MIN = 4, 24


def _at(path, t):
    """The file as committed on main at time t, as JSON ({} when there is none)."""
    rev = subprocess.run(['git', 'rev-list', '-1', f'--before={t.isoformat()}', 'HEAD', '--', path], capture_output=True, text=True).stdout.strip()
    if not rev:
        return {}
    try:
        return json.loads(subprocess.run(['git', 'show', f'{rev}:{path}'], capture_output=True).stdout.decode('utf-8'))
    except ValueError:
        return {}


def _entry(n, r):
    """What the notes held for this game: its own entry and both teams'."""
    return [(n.get('games') or {}).get(r.game_id) or {}] + [(n.get('teams') or {}).get(t) or {} for t in (r.away, r.home)]


def _text(x):
    """The words in an entry, without the check times."""
    if isinstance(x, dict):
        return ' '.join(_text(v) for k, v in x.items() if k not in ('checked', 'at', 'date', 'url', 'numbers'))
    return ' '.join(_text(v) for v in x) if isinstance(x, list) else str(x or '')


def _covered(entries, kick):
    ok = []
    for e in entries:
        c = pd.to_datetime(e.get('checked'), utc=True, errors='coerce')
        ok.append(not pd.isna(c) and c >= kick - pd.Timedelta(hours=40))
    return ok[0] or (ok[1] and ok[2])


def _sat(pg, team, day):
    """Regulars who played the team's last game and not this one."""
    x = pg[pg.team == team]
    days = sorted(x.date[x.date <= day].unique())
    if len(days) < 3 or days[-1] != day:
        return []
    now, prev = set(x.player[(x.date == day) & (x.minutes > 0)]), x[x.date.isin(days[:-1])]
    if len(now) < 5:
        return []                                  # box score not in yet
    mpg = prev[prev.minutes > 0].groupby('player').minutes.mean()
    last = set(prev.player[(prev.date == days[-2]) & (prev.minutes > 0)])
    return [p for p in last - now if mpg[p] >= REGULAR_MIN]


def check(sport, now, seen, pg=None):
    p = pd.read_csv(f'projections_{sport}.csv', dtype={'game_id': str}).dropna(subset=['market_last'])
    p['k'] = pd.to_datetime(p.kickoff, utc=True, errors='coerce')
    p = p[(p.k < now - pd.Timedelta(hours=5)) & (p.k > now - pd.Timedelta(hours=60)) & ~p.game_id.isin(seen)]
    if p.empty:
        return []
    h = pd.read_csv(f'line_history_{sport}.csv', dtype={'game_id': str}).dropna(subset=['market'])
    h['ts'] = pd.to_datetime(h.ts, utc=True, format='ISO8601')
    memo, out = {}, []

    def notes(path, t):
        if (path, t) not in memo:
            memo[path, t] = _at(path, t)
        return memo[path, t]
    for r in p.itertuples():
        path, early = f'gap_notes_{sport}.json', r.k - pd.Timedelta(hours=LATE_H)
        end = _entry(notes(path, r.k), r)
        if not _covered(end, r.k):
            continue
        x = h[(h.game_id == r.game_id) & (h.ts <= r.k)].sort_values('ts')
        was = x[x.ts <= early]
        mv = float(x.market.iloc[-1] - was.market.iloc[-1]) if len(was) else 0.0
        same = _text(end) == _text(_entry(notes(path, early), r))
        gone = []
        if pg is not None and len(pg):
            day = r.k.tz_convert('America/New_York').strftime('%Y-%m-%d')
            known = (_text(end) + ' ' + _text(notes(f'injury_wire_{sport}.json', r.k))).lower()
            last_name = lambda n: re.sub(r' (?:jr|sr|ii|iii|iv)\.?$', '', n.lower()).split()[-1]
            for t in (r.away, r.home):
                gone += [f'{n} ({t})' for n in _sat(pg, t, day) if last_name(n) not in known]
        out.append({'date': str(r.k.tz_convert('America/New_York'))[:10], 'sport': sport, 'game_id': r.game_id, 'game': f'{r.away} @ {r.home}',
                    'move': f'{abs(mv):g}' if abs(mv) >= MOVE[sport] and same else '', 'missed': '; '.join(gone)})
    return out


def summary(days=7):
    """Lines for the weekly email."""
    try:
        d = pd.read_csv(OUT, dtype=str).fillna('')
    except (OSError, ValueError):
        return ['  Nothing logged yet.']
    out = []
    for label, x in (('Last 7 days', d[d.date >= str(pd.Timestamp.now() - pd.Timedelta(days=days))[:10]]), ('Since Dec 8', d)):
        out.append(f'  {label}: ' + '; '.join(f'{s.upper()} {len(g)} covered games'
                   + (f', {(g.missed != "").sum()} where a regular sat and our notes did not mention him' if s == 'cbb' else '')
                   + f', {(g.move != "").sum()} with a late line move and no new note' for s, g in x.groupby('sport')))
    week = d[(d.date >= str(pd.Timestamp.now() - pd.Timedelta(days=days))[:10]) & ((d.missed != '') | (d.move != ''))]
    return out + [f'    {r.date} {r.sport.upper()} {r.game}: ' + ', '.join(b for b in (f'missed {r.missed}' if r.missed else '', f'line moved {r.move} late' if r.move else '') if b)
                  for r in week.tail(12).itertuples()]


def main():
    now = pd.Timestamp.now(tz='UTC')
    try:
        old = list(csv.DictReader(open(OUT, encoding='utf-8')))
    except OSError:
        old = []
    seen, new = {r['game_id'] for r in old}, []
    for sp in MOVE:
        try:
            pg = None
            if sp == 'cbb':
                import cbb_value_metrics as vm
                import gap_research as gr
                pg = gr._cbb_player_games(vm.SEASON)
            new += check(sp, now, seen, pg)
        except Exception as e:
            print(f'  ! late news {sp}: {e}')
    with open(OUT, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(old + new)
    print(f'Late news: {len(new)} covered games checked')
    print('\n'.join(summary()))


if __name__ == '__main__':
    main()
