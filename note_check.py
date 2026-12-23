"""
note_check.py — AlphaPoint Sports: check Research Assistant notes before anyone reads them (Dylan, 2026-12-08, after a
'status for Florida' note on Duke's Georgia card).

Two levels:
  block   wrong or misleading: an earlier game's status, a QB start count the records contradict, betting advice, broken
          text. The site never shows it (gap_research.game_note / team_note), whatever the run did.
  fix     unclear or sloppy: facts that clash, jargon, research diary, too long, no source. Shown, but a run must fix it
          before it pushes.

Runs:  python3 note_check.py --since 3      notes stamped in the last 3 hours; exit code 1 while anything is left
Build: blocks(...) only. Standard library only: the cloud runs use it.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import note_fresh

SPORTS = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')
HERE = os.path.dirname(os.path.abspath(__file__))
BASIS = ('official', 'team', 'reported', 'unclear')
NUMS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten'.split())}
ADVICE = re.compile(r'\b(?:betting edge|value on|(?:good|best|strong) bet|bet (?:on|the)|we like|take the (?:points|over|under)|hammer|lock of)\b', re.I)
BROKEN = re.compile(r'\b(?:nan|undefined|TODO|lorem)\b|<[a-z/]|https?://|news\.google')
DIARY = re.compile(r'\b(?:re-?checked|we searched|search(?:es)? (?:found|returned)|as of (?:Dec|Nov|Jan|Feb|Mar|Apr|Oct|Sep)\w*\.? \d+ (?:pre-?game|morning)'
                   r'|the page (?:I|we) read|what_changed|played the last game|Injury Wire says)\b', re.I)
JARGON = re.compile(r"(?<!\w)(?:mpg|ppg|rpg|pts|IR|PUP|GTD|DNP|ATS|MRI results?|steam|sharp money|priced in|unaccounted for|[~≈]\s?\d)(?!\w)")
LINE = re.compile(r'(?<![\w-])[−-]\d+(?:\.5)?\b|\b\d+(?:\.\d+)?[- ]point (?:gap|difference|favorite)|still unexplained', re.I)
OUT = re.compile(r"\b(?:is|are|remains?|was ruled|ruled) out\b|will (?:miss|not play)|won't play|on injured reserve|out for the season", re.I)
IN = re.compile(r'\b(?:is|are) (?:back|active|available|cleared)\b|will (?:play|start|return)|has returned|returns (?:tonight|today|this)', re.I)
MAYBE = re.compile(r'\b(?:if|may|might|could|questionable|until|when|not)\b', re.I)
NAME = re.compile(r"\b[A-Z][\w'’.-]+ (?:[A-Z][\w'’-]+)(?: (?:Jr\.|Sr\.|II|III|IV))?")
STARTED = re.compile(r"(?:started|starting)[^.;]{0,25}?\b(?:last|past|previous)?\s*(\w+) (?:straight |consecutive )?(?:games|starts)|(\w+) straight starts", re.I)
SINCE = re.compile(r'\b(?:out|sidelined|on (?:injured reserve|IR))\b[^.;]{0,20}? since Week (\d+)', re.I)
TOTAL_SIDE = re.compile(r'\b(?:(?:lean|favou?rs?|points? to|value|play|back|like)(?:ing|s)?\s+(?:is\s+)?(?:on\s+|toward\s+)?the\s+(?:over|under)|(?:over|under) (?:is|looks|has) (?:the )?(?:play|value|right|good))\b|\blean (?:over|under)\b', re.I)
TOTAL_NUM = re.compile(r'\btotal (?:of|is|at|to|from) \d|\b\d+(?:\.\d+)?[- ]points? (?:gap|difference|higher|lower|below|above|fewer|more)\b', re.I)
DEBUT = re.compile(r"\b(?:debut|(?:has|had|have)(?:n't| not| yet to) play(?:ed)? (?:yet |a (?:game|minute) )?(?:this|all) (?:season|year)|yet to play)\b", re.I)
DEBUTED = re.compile(r'\b(?:made|since|after|in) (?:his|her|the|a) (?:\w+ )?debut\b', re.I)
_QB, _PLAYED = None, {}
COACH = re.compile(r'\b(?:coach(?:es|ed|ing)?|coordinator|play-?call(?:er|ing|s)?|calls? (?:the )?plays)\b', re.I)
COACH_DAYS = 35                                                # about five NFL games: after that the ratings have caught up


def coach_changes(sport, now):
    """{team: change} from coaching_changes.json, for changes in the last COACH_DAYS days (Dylan, 2026-12-17)."""
    try:
        rows = (json.load(open(os.path.join(HERE, 'coaching_changes.json'), encoding='utf-8')).get(sport) or {}).get('changes') or []
    except (OSError, ValueError, AttributeError):
        return {}
    first = (now - timedelta(days=COACH_DAYS)).date().isoformat()
    return {r['team']: r for r in sorted(rows, key=lambda r: str(r.get('date'))) if r.get('team') and str(r.get('date')) >= first}


_TOTALS = {}


def _cand_total(sport):
    """{gid: our total's facts} from gap_candidates_{sport}.json, when the run has that file (Dylan, 2026-12-18)."""
    if sport not in _TOTALS:
        _TOTALS[sport] = {}
        for d in ('/tmp/in', HERE):                            # the catch-up run keeps its inputs in /tmp/in
            try:
                c = json.load(open(os.path.join(d, f'gap_candidates_{sport}.json'), encoding='utf-8'))
                _TOTALS[sport] = {str(g.get('gid')): g['total'] for g in c.get('games') or [] if g.get('total')}
                break
            except (OSError, ValueError):
                continue
    return _TOTALS[sport]


def _qb_starts():
    """{team: [[week, quarterback, date], ...]} this season, from nflverse (written by note_audit.py twice a day)."""
    global _QB
    if _QB is None:
        try:
            _QB = json.load(open(os.path.join(HERE, 'reports', 'nfl_qb_starts.json'), encoding='utf-8'))
        except (OSError, ValueError):
            _QB = {}
    return _QB


def _played(sport):
    """{team: [players with minutes this season]}, from the rosters in injury_candidates_{sport}.json."""
    if sport not in _PLAYED:
        try:
            t = json.load(open(os.path.join(HERE, f'injury_candidates_{sport}.json'), encoding='utf-8')).get('teams') or {}
        except (OSError, ValueError):
            t = {}
        _PLAYED[sport] = {k: [p['name'] for p in v.get('roster') or [] if (p.get('mpg') or 0) > 0] for k, v in t.items()
                          if isinstance(v, dict)}
    return _PLAYED[sport]


def debut_issue(sport, teams, text):
    """'Has not played this season' / 'his debut' about someone who has already played (Solo Ball, UConn, 2026-12-11), or None."""
    for s in re.split(r'(?<=[.;])\s+', text):
        if not DEBUT.search(s) or DEBUTED.search(s):
            continue
        for t in teams:
            for p in _played(sport).get(t) or []:
                last = re.sub(r' (?:Jr\.|Sr\.|II|III|IV)$', '', p)
                if re.search(rf'\b{re.escape(last)}\b', s):
                    return f'{p} has already played this season'
    return None


def qb_issue(teams, text):
    """A start count or 'out since Week N' about a quarterback that the records contradict, or None."""
    for t in teams:
        rows = _qb_starts().get(t) or []
        played = [k for k in note_fresh._games('nfl')[1].get(t, []) if k < datetime.now(timezone.utc)]
        if not rows or (played and (max(played) - timedelta(hours=5)).date().isoformat() > rows[-1][2]):
            continue                                           # the records don't have his last game yet
        games = [(w, q) for w, q, _ in rows]
        for qb in {q for _, q in games}:
            last = re.sub(r' (?:Jr\.|Sr\.|II|III|IV)$', '', qb).split()[-1]
            for s in re.split(r'(?<=[.;])\s+', text):
                for m in SINCE.finditer(s):
                    before = s[:m.start()]
                    weeks = [w for w, q in games if q == qb and w > int(m.group(1))]
                    if weeks and _nearest(before, games) == last:
                        return f'{qb} started in Week {weeks[-1]}, so he has not been out since Week {m.group(1)}'
                for m in STARTED.finditer(s):
                    w = (m.group(1) or m.group(2) or '').lower()
                    n = int(w) if w.isdigit() else NUMS.get(w)
                    if not n or _nearest(s[:m.start()], games) != last or not re.search(r'last|past|straight|consecutive|previous', m.group(0), re.I):
                        continue
                    run = next((i for i, (_, q) in enumerate(reversed(games)) if q != qb), len(games))
                    if n > run:
                        return f'{qb} has started {run} straight, not {n}'
    return None


def _nearest(before, games):
    """Last name of the quarterback mentioned last before this point."""
    hits = [(before.rfind(n), n) for n in {re.sub(r' (?:Jr\.|Sr\.|II|III|IV)$', '', q).split()[-1] for _, q in games} if n in before]
    return max(hits)[1] if hits else None


_CLAUSE = re.compile(r'(?<=;)\s+|(?<=[a-z)\d]\.)\s+')


def report_fix(text, rows):
    """
    (text, [players changed]). rows: starters on this week's official NFL report. A note that has a player 'out' while the
    report lists him with no game status is usually last week's news ('Ed Ingram is out' next to 'returning', Dylan, 2026-12-23),
    so the sentence says what the report says. Quarterbacks and Questionable players are left alone: reporters know first.
    """
    out, hit = [], []
    for c in _CLAUSE.split(str(text or '')):
        for r in rows:
            if r.get('status') != 'Active' or r.get('pos') == 'QB' or not (r.get('missed_last') or not r.get('pending')):
                continue
            m = re.search(re.escape(r['name']) + r"(?: \([^)]*\))? (?:is|remains|was ruled|is ruled|has been ruled) out\b(?! (?:for the|indefinitely))( \([^)]*\))?", c)
            if not m:
                continue
            now = ('missed the last game and ' if r.get('missed_last') else '') + (
                'has no game status yet' if r.get('pending') else 'has no injury status for this game')
            tail = c[m.end():]
            if re.match(r', (?:which|so|hurting|weakening|leaving)\b', tail):
                tail = tail[-1] if tail[-1] in '.;' else ''
            c = c[:m.start()] + f"{r['name']} {now}{m.group(1) or ''}" + tail
            hit.append(r['name'])
        out.append(c)
    return (' '.join(out), hit) if hit else (text, [])


def blocks(sport, teams, text):
    """Why this sentence must not be shown, or None. teams: the team keys it is about."""
    text = str(text or '')
    m = ADVICE.search(text)
    if m:
        return f'"{m.group(0)}": notes never suggest a bet'
    m = TOTAL_SIDE.search(text)
    if m:
        return f'"{m.group(0)}": say more or less scoring, never a side'
    m = BROKEN.search(text)
    if m:
        return f'"{m.group(0)}": broken text'
    return qb_issue(teams, text) if sport == 'nfl' else debut_issue(sport, teams, text)


def _style(text, most, words=34):
    out = []
    for rx, why in ((JARGON, 'write it in plain words'), (DIARY, 'write about the team, not the search')):
        m = rx.search(text)
        if m:
            out.append(f'"{m.group(0)}": {why}')
    if len(text.split()) > most:
        out.append(f'{len(text.split())} words: keep it to {most}')
    long = max((len(s.split()) for s in re.split(r'(?<=[.!?;])\s+', text)), default=0)
    if long > words:
        out.append(f'a {long}-word sentence: split it')
    return out


def clashes(texts):
    """Players one sentence has out and another has playing."""
    out, play = set(), set()
    for s in (c for t in texts for c in re.split(r'[.;]\s+|, (?:and|but|so) |, ', str(t or ''))):
        names = NAME.findall(s)
        if len(names) != 1 or MAYBE.search(s):
            continue
        (out if OUT.search(s) else play if IN.search(s) else set()).add(names[0])
    return sorted(out & play)


def check(sport, n, now, since=None, games=None):
    """[(where, level, problem)] for one notes file. since: hours; only entries stamped inside them."""
    res, teams = [], n.get('teams') or {}
    recent = lambda e: since is None or (lambda c: c is not None and now - c <= timedelta(hours=since))(note_fresh.stamp(e.get('checked')))
    sched = games if games is not None else (note_fresh._games(sport)[0] if sport in note_fresh.SPORTS else {})
    upcoming = {}
    for gid, (k, h, a) in sorted(sched.items(), key=lambda x: x[1][0], reverse=True):
        if k > now:
            upcoming[h] = upcoming[a] = gid                    # each team's next game
    add = lambda where, text, tm, most: (lambda b: res.extend([(where, 'block', b)] if b else []) or res.extend((where, 'fix', x) for x in _style(text, most)))(blocks(sport, tm, text))
    for t, c in coach_changes(sport, now).items():
        e, g = teams.get(t) or {}, (n.get('games') or {}).get(upcoming.get(t)) or {}
        if not recent(e) and not recent(g):
            continue
        said = ' '.join(str(x or '') for x in [g.get('story'), g.get('why'), (e.get('tonight') or {}).get('text')] + [w.get('text') for w in e.get('watch') or []])
        if not COACH.search(said):
            res.append((f'teams/{t}', 'fix', f"coaching change not mentioned: {c.get('text')} Add a watch item, and put it in the game's story"))
    for t, e in teams.items():
        if not recent(e) or (sport in note_fresh.SPORTS and t not in upcoming):
            continue
        for i, w in enumerate(e.get('watch') or []):
            where = f'teams/{t}/watch[{i}]'
            add(where, str(w.get('text') or ''), [t], 40)
            if not w.get('url') or not w.get('date'):
                res.append((where, 'fix', 'no source link or date'))
            if sport in note_fresh.SPORTS and note_fresh.outdated(sport, upcoming[t], t, w):
                res.append((where, 'block', 'written for an earlier game: find his status now, rewrite or delete'))
        if (e.get('tonight') or {}).get('text'):
            add(f'teams/{t}/tonight', e['tonight']['text'], [t], 45)
    for gid, e in (n.get('games') or {}).items():
        if not recent(e) or (gid in sched and sched[gid][0] <= now):
            continue
        pair = list(sched[gid][1:]) if gid in sched else str(gid).split('_')[-2:]
        shown = [('why', 40), ('story', 80)]
        for f, most in shown:
            if e.get(f):
                add(f'games/{gid}/{f}', str(e[f]), pair, most)
        tot, want = e.get('total'), (_cand_total(sport).get(str(gid)) or {})
        if isinstance(tot, dict) and tot.get('why'):
            add(f'games/{gid}/total', str(tot['why']), pair, 45)
            if TOTAL_NUM.search(str(tot['why'])):
                res.append((f'games/{gid}/total', 'fix', 'no totals or gap sizes: the site adds them'))
        elif tot is not None:
            res.append((f'games/{gid}/total', 'fix', 'needs a why'))
        elif want.get('gap_flag'):
            res.append((f'games/{gid}', 'fix', f"our total is {want['ours']:g}, the market's {want['market']:g}: add total.why (see 'Total points')"))
        for t, x in (e.get('swings') or {}).items():
            add(f'games/{gid}/swings/{t}', str(x), pair, 40)
        if LINE.search(str(e.get('story') or '')):
            res.append((f'games/{gid}/story', 'fix', 'no lines, gap sizes or "still unexplained": the site adds them'))
        for i, r in enumerate(e.get('reasons') or []):
            b = blocks(sport, pair, r.get('text'))
            if b:
                res.append((f'games/{gid}/reasons[{i}]', 'block', b))
        why = str(e.get('why') or '')
        if e.get('verdict') == 'unexplained' and re.search(r'\bpart of the difference\b', why, re.I):
            res.append((f'games/{gid}/why', 'fix', "verdict is unexplained: end with 'The difference is still unexplained.', not 'Part of ...'"))
        if e.get('verdict') == 'explained' and re.search(r'still unexplained', why, re.I):
            res.append((f'games/{gid}/why', 'fix', "verdict is explained: drop 'still unexplained', or make it partly"))
        if len(re.findall(r'\bwhich (?:hurts|helps)\b', str(e.get('story') or ''), re.I)) > 1:
            res.append((f'games/{gid}/story', 'fix', "'which hurts / helps' more than once: lead with what matters most and say who it helps once"))
        if e.get('verdict') and not e.get('story'):
            res.append((f'games/{gid}', 'fix', 'no story'))
        if e.get('story') and e.get('basis') not in BASIS:
            res.append((f'games/{gid}', 'fix', f'basis must be one of {", ".join(BASIS)}'))
        if e.get('update') and not (isinstance(e['update'], dict) and e['update'].get('text') and note_fresh.stamp(e['update'].get('at'))):
            res.append((f'games/{gid}/update', 'fix', 'needs text and at (a time)'))
        elif e.get('update'):
            add(f'games/{gid}/update', e['update']['text'], pair, 22)
        texts = [e.get('why'), e.get('story'), (e.get('update') or {}).get('text') if isinstance(e.get('update'), dict) else '']
        texts += [w.get('text') for t in pair for w in (teams.get(t) or {}).get('watch') or []]
        texts += [((teams.get(t) or {}).get('tonight') or {}).get('text') for t in pair]
        res += [(f'games/{gid}', 'fix', f'{p} is out in one sentence and playing in another') for p in clashes(texts)]
    return res


def main():
    since = float(sys.argv[sys.argv.index('--since') + 1]) if '--since' in sys.argv else None
    now, total = datetime.now(timezone.utc), 0
    for sp in SPORTS:
        try:
            n = json.load(open(os.path.join(HERE, f'gap_notes_{sp}.json'), encoding='utf-8'))
        except (OSError, ValueError) as e:
            print(f'{sp}: BROKEN FILE, do not push it ({e})')
            total += 1
            continue
        for where, level, why in check(sp, n, now, since):
            total += 1
            print(f'{level.upper():5s} {sp} {where}: {why}')
    print(f'{total} to fix' if total else 'ALL CLEAR')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
