"""
gap_health.py — AlphaPoint Sports: is the Research Assistant keeping up? (Dylan, 2026-11-20: "make sure the research
assistant is working well across all sports, this is important to me")

For each sport compares the latest candidates (gap_candidates_{sport}.json, written by the dashboard build) with the
latest notes (gap_notes_{sport}.json, written by the scheduled Claude runs) and prints one line per sport:
  age of the notes, flagged gap games researched / flagged, teams with Rating watch items, swings explained / listed,
and a "Watch:" line for anything wrong (notes older than STALE_H hours on a day with games, flagged games or swings left
unexplained). Read by the 11 AM digest (refresh_cbb.md step 2g). Run: python gap_health.py
"""
import json
from datetime import datetime, timezone

STALE_H = 30
SPORTS = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')   # same as gap_todo.py


def _load(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def check(sport):
    c, n = _load(f'gap_candidates_{sport}.json'), _load(f'gap_notes_{sport}.json')
    if not c:
        return f'{sport.upper()}: no candidates file (dashboard not run here yet)', []
    games = c.get('games') or []
    if not games:
        return f'{sport.upper()}: no upcoming games to research', []
    warn = []
    if not n:
        return f'{sport.upper()}: NO NOTES YET ({len(games)} games waiting)', [f'{sport.upper()} Research Assistant has never run']
    gen = n.get('generated')
    try:
        age = max(0.0, (datetime.now(timezone.utc) - datetime.fromisoformat(gen)).total_seconds() / 3600)
    except (TypeError, ValueError):
        age = float('inf')
    notes = n.get('games') or {}
    flagged = [g for g in games if g.get('gap_flag', True)]
    done = [g for g in flagged if (notes.get(g['gid']) or {}).get('verdict')]
    sw = c.get('swings_to_explain') or []
    sw_done = [s for s in sw if ((notes.get(s['gid']) or {}).get('swings') or {}).get(s['team'])]
    watch = sum(1 for t in (n.get('teams') or {}).values() if t.get('watch'))
    line = (f'{sport.upper()}: notes {age:.0f}h old · gaps researched {len(done)}/{len(flagged)} · '
            f'rating-watch teams {watch} · swings explained {len(sw_done)}/{len(sw)}')
    if sport in ('nba', 'nhl'):
        gids = {str(g['gid']): g for g in games}
        have = sum(1 for t in (n.get('teams') or {}).values() if str((t.get('tonight') or {}).get('gid')) in gids)
        line += f' · team news for {have} teams in upcoming games'
    import gap_todo                       # same windows the catch-up uses (football 7 days, basketball 36 h, NBA / NHL game day)
    if age > STALE_H and sport not in gap_todo.LEAN:
        warn.append(f'{sport.upper()} Research Assistant notes are {age:.0f} hours old')
    td = gap_todo.todo(sport)
    if td['gaps']:
        warn.append(f"{sport.upper()}: {len(td['gaps'])} flagged gap games still not researched (the hourly catch-up should clear them)")
    if td['swings']:
        warn.append(f"{sport.upper()}: {len(td['swings'])} swings still not explained")
    return line, warn


if __name__ == '__main__':
    allw = []
    for sp in SPORTS:
        line, w = check(sp)
        print(line)
        allw += w
    print('\n'.join(f'Watch: {w}' for w in allw) if allw else 'No Research Assistant warnings.')
