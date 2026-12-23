"""
gap_todo.py — AlphaPoint Sports: what the Research Assistant still owes, right now (Dylan, 2026-11-22: "for a real
website we need to not have a day lag at any given point").

Read by the catch-up cloud run (refresh_catchup.md), ra_trigger.py (fires that run when there is work) and gap_health.py. For each sport it compares the latest
candidates (gap_candidates_{sport}.json, from the hourly build) with the latest notes (gap_notes_{sport}.json) and lists:
  gaps    flagged gap games (gap_flag) with no verdict yet, kicking off within the sport's window
  swings  swings_to_explain entries with no sentence yet, same window
          NFL / CFB / CBB: a note from before either team's last game no longer counts (the card hides it, note_fresh.py),
          and a game isn't listed until both teams' previous games are over
  stale   teams playing within STALE_SOON hours when the sport's notes are older than STALE_H hours (their Rating
          watch needs a fresh look before the game). CBB: also both teams of a Power 4 / Big East game (candidate
          'power') the scheduled runs missed (power_missed)
  final   games showing research that start within FINAL_H hours and were not verified inside that window: the
          pre-game check (statuses, inactives, late scratches) every card gets before kickoff
Windows: football 7 days (lines post a week ahead), basketball 36 hours (lines post the day before).

Run: python gap_todo.py [--json] [--dir DIR]   (DIR = where the candidates files are; default: here)
Exit code 0 always; prints 'NOTHING TO DO' when every list is empty.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import note_check
import note_fresh

SPORTS = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')   # EPL is 'coming soon' and gets no Research Assistant work until it returns
# NBA / NHL (Dylan, 2026-12-06: research back on, mindful of usage): only the big gaps, once, on game day when the
# injury reports and goalies are known (from 2 PM ET for that day's slate, or 5 hours before a matinee). No swings.
# Every team playing that day also gets one check (Dylan, 2026-12-06: news on all games, like NFL): the 'stale' list. Their pre-game re-checks can start a run, but wait for
# the normal spacing between runs so a night's games batch (ra_trigger.py).
LEAN = ('nba', 'nhl')
LEAN_HOUR, LEAN_H = 14, 5
LEAN_FINAL_FIRES = True      # an NBA / NHL pre-game re-check may start a run, at the normal spacing (Dylan OK'd 2026-12-06)
WINDOW_H = {'nfl': 24 * 7, 'cfb': 24 * 7, 'nba': 36, 'cbb': 36, 'nhl': 36, 'epl': 72}
STALE_H, STALE_SOON = 12, 12
POWER_H, POWER_FRESH_H = 5, 40       # POWER_FRESH_H: same as gap_research.check_text for CBB
POWER_EVE_HOUR = 18                  # Power 4 / Big East games are due from 6 PM ET the evening before (Dylan, 2026-12-11)
FINAL_H = 2          # every game showing research is re-verified within its last 2 hours before kickoff


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _kick(g):
    try:
        k = datetime.fromisoformat(g['kick'])
        return k if k.tzinfo else k.replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


def _latest(stamps):
    best = None
    for s in stamps:
        try:
            t = datetime.fromisoformat(s)
            t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
            best = t if best is None or t > best else best
        except (TypeError, ValueError):
            continue
    return best


def power_missed(games, teams, notes, now):
    """
    CBB (Dylan, 2026-12-07: the bigger games must get notes; 2026-12-11: earlier, especially Saturdays): teams of a
    Power 4 / Big East game, from POWER_EVE_HOUR ET the evening before its tip-off day (or within POWER_H hours), when
    nobody has looked at it since its teams' last games. Games with no line yet are included (news only). 20+ point
    games are not candidates, so never here, except NCAA tournament games: every one is 'power' (Dylan, 2026-12-14).
    """
    out, tz = [], ZoneInfo('America/New_York')
    for gid, g in games.items():
        k = _kick(g)
        if not g.get('power') or k is None or not now < k:
            continue
        kd = k.astimezone(tz)
        eve = (kd.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)).replace(hour=POWER_EVE_HOUR)
        if now < eve and not k <= now + timedelta(hours=POWER_H):
            continue
        pair = (g.get('home'), g.get('away'))
        last = _latest([(notes.get(gid) or {}).get('checked')] + [c for t in pair for c in [(teams.get(t) or {}).get('checked')]
                                                                 if note_fresh.fresh('cbb', gid, c, t, now)])      # since its last game
        if last is None or last < k - timedelta(hours=POWER_FRESH_H):
            out += pair
    return out


def todo(sport, cand_dir='.', now=None):
    """{'gaps': [...], 'swings': [...], 'stale': [...], 'notes_age_h': float|None} for one sport."""
    now = now or datetime.now(timezone.utc)
    c = _load(os.path.join(cand_dir, f'gap_candidates_{sport}.json')) or {}
    n = _load(f'gap_notes_{sport}.json') or {}
    notes = n.get('games') or {}
    games = {str(g['gid']): g for g in c.get('games') or [] if g.get('gid') is not None}
    upcoming = lambda g, h: (lambda k: k is not None and now <= k <= now + timedelta(hours=h))(_kick(g))
    win = WINDOW_H.get(sport, 36)
    if sport in LEAN:
        et = now.astimezone(ZoneInfo('America/New_York'))
        mid = (et + timedelta(days=1)).replace(hour=3, minute=0)          # tonight's slate, late West Coast starts included
        win = max(LEAN_H, (mid - et).total_seconds() / 3600 if et.hour >= LEAN_HOUR else 0)
    every = notes                                      # the pre-game check below looks at every note, shown or not
    if sport in note_fresh.SPORTS:
        notes = {k: x for k, x in notes.items() if note_fresh.fresh(sport, k, x.get('checked'), now=now)}
    ready = lambda g: sport not in note_fresh.SPORTS or (note_fresh.ready_at(sport, g['gid']) or now) <= now
    gaps = [g for g in games.values() if g.get('gap_flag') and upcoming(g, win) and ready(g)
            and not (notes.get(str(g['gid'])) or {}).get('verdict')]
    # researched but no one-line 'why' for the card (Dylan, 2026-11-30: a card showed a news line instead of an answer)
    nowhy = [g for g in games.values() if upcoming(g, win) and (notes.get(str(g['gid'])) or {}).get('verdict')
             and not (notes.get(str(g['gid'])) or {}).get('why')]
    swings = []
    for s in ([] if sport in LEAN else c.get('swings_to_explain') or []):
        g = games.get(str(s['gid']))
        if g and upcoming(g, win) and ready(g) and not ((notes.get(str(s['gid'])) or {}).get('swings') or {}).get(s['team']):
            swings.append({**s, 'game': f"{g.get('away')} @ {g.get('home')}", 'kick': g.get('kick')})
    try:
        age = (now - datetime.fromisoformat(n['generated'])).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        age = None
    # final pre-game check (Dylan, 2026-11-22: 'an absolute must'): a game whose card shows research (a game entry or a
    # Rating watch item on either team) and starts within FINAL_H hours must be verified inside that window
    teams = n.get('teams') or {}
    final = []
    for gid, g in games.items():
        k = _kick(g)
        if k is None or not (now < k <= now + timedelta(hours=FINAL_H)):
            continue
        entry = every.get(gid) or {}
        tw = [teams.get(g.get('home')) or {}, teams.get(g.get('away')) or {}]
        if not (entry.get('verdict') or entry.get('swings') or entry.get('story') or any(t.get('watch') for t in tw)):
            continue
        last = _latest([entry.get('checked')] + [t.get('checked') for t in tw]) or _latest([n.get('generated')])
        if last is None or last < k - timedelta(hours=FINAL_H):
            final.append({'gid': gid, 'game': f"{g.get('away')} @ {g.get('home')}", 'kick': g.get('kick'),
                          'last_verified': last.isoformat() if last else None})
    stale, no_inj = [], []
    if sport not in LEAN and (age is None or age > STALE_H):
        for g in games.values():
            if upcoming(g, STALE_SOON):
                stale += [g.get('away'), g.get('home')]
    if sport == 'cbb':
        stale += power_missed(games, teams, notes, now)
    if sport in LEAN:                                 # each team once per game day, in the same window as the gaps
        for g in games.values():
            for t, nm in ((g.get('away'), g.get('away_name')), (g.get('home'), g.get('home_name'))) if upcoming(g, win) else ():
                e = teams.get(t) or teams.get(nm) or {}
                chk = _latest([e.get('checked')])
                if chk is None or chk < _kick(g) - timedelta(hours=12) or str((e.get('tonight') or {}).get('gid')) != str(g['gid']):
                    stale.append(t)
                elif sport == 'nhl' and not e.get('injuries'):      # goalie only: the injury page was skipped (2026-12-07)
                    no_inj.append({'gid': g['gid'], 'team': t})
    # fact-check flags (note_audit.py, run by GitHub Actions twice a day): sentences still in the notes exactly as flagged
    audit = []
    au = _load(os.path.join('reports', 'note_audit.json')) or {}
    texts = {json.dumps(n, ensure_ascii=False)}
    audited = _latest([au.get('generated')])
    stamped = [(f, audited) for f in au.get('items') or []] + [(f, _latest([c.get('generated')])) for f in c.get('audit') or []]
    for f, audited in stamped:                        # c['audit']: NBA / NHL, checked in the hourly build
        if f.get('sport') == sport and f.get('text') and json.dumps(f['text'], ensure_ascii=False)[1:-1] in next(iter(texts)):
            # already re-checked since this audit ran: don't redo it every hour until the next audit (2026-11-29)
            parts = (f.get('where') or '').split('/')
            entry = ((n.get(parts[0]) or {}).get(parts[1]) or {}) if len(parts) > 1 and parts[0] in ('games', 'teams') else {}
            chk = _latest([entry.get('checked')])
            if audited and chk and chk > audited:
                continue
            audit.append({'where': f.get('where'), 'issues': f.get('issues'), 'text': f.get('text')})
    # Rating watch items written for an earlier game: hidden on the card until rewritten. Not a reason to start a run
    # (ra_trigger.py ignores it), just work for the next one.
    old = [{'team': t, 'game': f"{g.get('away')} @ {g.get('home')}", 'text': i.get('text')} for g in games.values() if upcoming(g, win) and ready(g)
           for t in (g.get('away'), g.get('home')) for i in (teams.get(t) or {}).get('watch') or [] if note_fresh.outdated(sport, g['gid'], t, i) or note_check.blocks(sport, [t], i.get('text'))]
    old += [{'team': f, 'game': f"{g.get('away')} @ {g.get('home')}", 'text': str(x)} for g in games.values() if upcoming(g, win)
            for f in ('why', 'story') for x in [(every.get(str(g['gid'])) or {}).get(f)] if x and note_check.blocks(sport, [g.get('home'), g.get('away')], x)]
    inj = (_load(os.path.join(cand_dir, 'injury_candidates_nfl.json')) or {}) if sport == 'nfl' else {}
    for g in games.values():                          # 'is out' in a note, no game status on the official report: look again
        p = str(g['gid']).split('_')
        if inj and upcoming(g, win) and len(p) > 1 and p[1].isdigit() and int(p[1]) == inj.get('week'):
            rows = [r for t in (g.get('away'), g.get('home')) for r in ((inj.get('teams') or {}).get(t) or {}).get('starters_on_report') or []]
            e = every.get(str(g['gid'])) or {}
            old += [{'team': 'story', 'game': f"{g.get('away')} @ {g.get('home')}", 'text': str(e[f]), 'report': f"{', '.join(hit)}: no game status on the official report"}
                    for f in ('why', 'story') if e.get(f) for hit in [note_check.report_fix(e[f], rows)[1]] if hit]
    return {'outdated': old, 'audit': audit, 'gaps': [{'gid': g['gid'], 'game': f"{g.get('away')} @ {g.get('home')}", 'kick': g.get('kick'),
                      'gap': g.get('gap')} for g in sorted(gaps, key=lambda g: -abs(g.get('gap') or 0))],
            'nowhy': [{'gid': g['gid'], 'game': f"{g.get('away')} @ {g.get('home')}", 'kick': g.get('kick')} for g in nowhy],
            'swings': swings, 'stale': sorted({t for t in stale if t}), 'final': final, 'no_injuries': no_inj, 'notes_age_h': age}


if __name__ == '__main__':
    cdir = sys.argv[sys.argv.index('--dir') + 1] if '--dir' in sys.argv else '.'
    out = {sp: todo(sp, cdir) for sp in SPORTS}
    if '--json' in sys.argv:
        print(json.dumps(out, indent=1, ensure_ascii=False))
    else:
        any_ = False
        for sp, t in out.items():
            if t['gaps'] or t['swings'] or t['stale'] or t['final'] or t['audit'] or t['nowhy'] or t['no_injuries'] or t['outdated']:
                any_ = True
                print(f"{sp.upper()}: {len(t['gaps'])} gap games to research, {len(t['swings'])} swings to explain, "
                      f"{len(t['stale'])} teams playing soon that need a fresh check, "
                      f"{len(t['final'])} games due their pre-game check, {len(t['audit'])} fact-check flags, "
                      f"{len(t['nowhy'])} researched games with no one-line why")
                for g in t['gaps']:
                    print(f"  gap    {g['gid']}  {g['game']}  {g['kick']}  gap {g['gap']}")
                for s in t['swings']:
                    print(f"  swing  {s['gid']}  {s['team']}  ({s['game']}, {s['kick']})")
                if t['stale']:
                    print('  stale  ' + ', '.join(t['stale']))
                if t['no_injuries']:
                    print('  injuries  ' + ', '.join(x['team'] for x in t['no_injuries']) + '  (no `injuries` text yet)')
                for x in t['outdated']:
                    print(f"  outdated  {x['team']}  ({x['game']})  {x['text'][:120]}")
                for a in t['audit']:
                    print(f"  audit  {a['where']}  {'; '.join(a['issues'] or [])}")
                for g in t['nowhy']:
                    print(f"  nowhy  {g['gid']}  {g['game']}  {g['kick']}")
                for g in t['final']:
                    print(f"  final  {g['gid']}  {g['game']}  {g['kick']}  last verified {g['last_verified']}")
        if not any_:
            print('NOTHING TO DO')
