"""
ra_summary.py — AlphaPoint Sports: the Research Assistant block in a card's Full details, as a short written summary
(Dylan, 2026-12-08: 5-7 sentences that explain our line, the market and the gap, instead of lists; every sport, and games
where we agree with the market too).

Always in this order: our line and the market · the news and who it helps · what it is worth and what is still open ·
what else to know. Sentences with numbers are written here from live data on every build (class ranum, so a moving number
is not 'new research' to the since-last-visit script); the news comes from the notes: a game's `story`, or, for notes
without one, its `why` and the teams' Rating watch items.
"""
import re
from zoneinfo import ZoneInfo

import dashboard_theme as theme
import gap_research as gr
import totals_card

PRO = ('nfl', 'nba', 'nhl', 'epl')
_OPEN = re.compile(r'still unexplained|\bnothing (?:we |was |else )?found|does(?: not|n.t) show why|no (?:[a-z]+ ){0,4}news that explains|explains? (?:most of |part of )?(?:the|this) (?:small )?(?:gap|difference)', re.I)
_SENT = re.compile(r'(?<=[.!?])\s+(?=[A-Z"])')


def _the(sport, name, cap=False):
    return f'{"The" if cap else "the"} {name}' if sport in PRO else name


def _whose(sport, name, cap=False):
    """"the Pistons'" / "the Heat's": every player named with his team (Dylan, 2026-12-13)."""
    t = _the(sport, name, cap)
    return t if t.endswith("'s") else t + ("'" if t.endswith('s') else "'s")      # St. John's last three games


def _num(x, d=1):
    return f'{abs(x):.{d}f}'.rstrip('0').rstrip('.')


def _pts(x):
    n = _num(x)
    return 'half a point' if n == '0.5' else f'{n} point' + ('' if n == '1' else 's')


def _a(x):
    n = _num(x)
    return f'{"an" if n.split(".")[0] in ("8", "11", "18") else "a"} {n}-point difference'


def _list(xs):
    return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


def _end(t):
    t = t.strip()
    return t if not t or t[-1] in '.!?' else t + '.'


def line_text(sport, ours, market, home, away, probs=None, big=False):
    """Our line, the market's, and the gap in words. ours / market: home margins as the card shows them."""
    team = lambda m: _the(sport, home if m > 0 else away)
    lean = sport in gr.LEAN
    start = 'Going by how the market has rated these teams lately, ' if lean else 'We '
    if sport == 'nhl':
        if not probs or probs[0] is None or probs[0] != probs[0]:
            return ''
        p, q = probs
        fav = home if p >= 0.5 else away
        one = lambda x: f'{100 * (x if fav == home else 1 - x):.0f}%'
        out = f'{start}the {fav} would have a {one(p)} chance to win. '
        if not q or q != q:
            return out + 'No betting line is posted yet.'
        out += f'The current line gives them {one(q)}.'
        return out + (f' That is a real difference, with the market higher on the {home if q > p else away}.' if big else
                      ' The two agree.' if one(p) == one(q) else ' That is close.' if abs(p - q) < 0.05 else ' That is not a big difference.')
    if sport == 'epl':
        return ''
    if market is None or market != market:
        return (f'{start}{team(ours)} would be favored by {_num(ours)}. ' if lean and ours else f'We have {team(ours)} favored by {_num(ours)}. ' if ours else
                'We see this as an even game. ') + 'No betting line is posted yet.'
    who = 'the current line' if lean else 'the market'
    g = ours - market
    if not lean:
        # Sports-desk order (Dylan, 2026-12-21): the market's number, ours, then the gap and who it favors, in two sentences.
        mk = f'The market has {team(market)} by {_num(market)}' if market else 'The market sees an even game'
        if not g:
            return f'{mk}, and so do we.' if market else 'We and the market both see an even game.'
        same = ours and market and (ours > 0) == (market > 0)
        us = (f'we have them by {_num(ours)}' if same else
              f'we have {team(ours)} by {_num(ours)}' if ours else 'we see an even game')
        if not big:
            return f'{mk}, and {us}. ' + ('The two numbers mostly agree.' if abs(g) < 2 else f'That is {_pts(g)} apart, not a big difference.')
        return f'{mk}; {us}. That puts us {_pts(g)} higher on {team(g)}.'
    a = ((f'{start}{team(ours)} would be favored by {_num(ours)}' if ours else f'{start}this would be an even game') if lean else
         f'We have {team(ours)} favored by {_num(ours)}' if ours else 'We see this as an even game')
    if not g:
        return f'{a}, and {who} says the same.'
    if not market:
        b = f', while {who} has it even'
    elif ours and (ours > 0) == (market > 0):
        b = f', and {who} has {"them" if sport in PRO else "the same team"} favored by {_num(market)}'
    else:
        b = f', while {who} has {team(market)} favored by {_num(market)}'
    if not big:
        return f'{a}{b}. ' + (f'That is only {_pts(g)} apart, so ' + ('not much has changed.' if lean else 'we mostly agree.') if abs(g) < 2 else
                             f'That is {_pts(g)} apart, which is not a big difference.')
    if lean:
        return f'{a}{b}. That is {_a(g)}, which usually means something changed.'
    return f'{a}{b}. That is {_a(g)}, with our number higher on {team(g)}.'


def _qb(sport, teams):
    """
    NFL quarterback changes, case by case (Dylan, 2026-12-08: about 2.5 points in general, more or less by player; the reader
    judges). How many of the last 8 games he started decides how much of it our rating already holds (nfl_qb_fade_test.py:
    the drop is bigger at 0-1 starts, smaller at 2+; that split failed the bar for a number, so it is words only).
    """
    rows = [(n, q) for k, n in teams for q in [gr.NFL_QB.get(k) or {}] if sport == 'nfl' and q.get('backup') and q.get('points')]
    if not rows:
        return ''
    size = _pts(abs(float(rows[0][1]['flat'] if rows[0][1].get('flat') else rows[0][1]['points'])))
    out = []
    for name, q in rows:
        if settled(q):
            s, n = q.get('streak') or 1, q.get('starts')
            did = f'the last {s} games' if s >= 2 else f'{n} of the last 8 games'
            out.append(f'{q["name"]} has started {did} for the {name}{for_(q)}, so our ratings already carry some of that change.')
        elif q.get('why') == 'wire':
            out.append(f'The {name} have a new starting quarterback, and our line does not adjust for him.')
        else:
            out.append(f'{q["name"]} has made only one recent start for the {name}{for_(q)}, so our ratings barely reflect the switch.')
    if len(rows) == 2 and not settled(rows[0][1]) and all(q.get('why') == 'wire' for _, q in rows):
        out = ["Both teams have a new starting quarterback, and our line does not adjust for either one."]
    # per quarterback where we can (nfl_qb_value_test.py, 2026-12-21): the line move the market usually makes for this switch
    each = [f'from {q["regular"]} to {q["name"]} typically moves the line about {_pts(abs(float(q["points"])))}'
            for _, q in rows if q.get('measured') and q.get('regular') and q.get('name') and q['regular'] != q['name']]
    if len(each) == len(rows):
        tail = ' Judging by how each quarterback has played, a switch ' + ', and one '.join(each) + '.'
    else:
        tail = f' Going to a backup typically costs a team about {size}, more or less depending on the player.'
    return (' '.join(out) if len(rows) == 2 else out[0]) + tail


def for_(q):
    """' in place of Michael Penix Jr.' when we know whom he replaces."""
    r = q.get('regular')
    return f' in place of {r}' if r and r != q.get('name') else ''


POS = {'QB': 'quarterback', 'RB': 'running back', 'FB': 'fullback', 'WR': 'receiver', 'TE': 'tight end', 'T': 'tackle', 'OT': 'tackle',
       'LT': 'left tackle', 'RT': 'right tackle', 'G': 'guard', 'OG': 'guard', 'LG': 'left guard', 'RG': 'right guard', 'C': 'center',
       'OL': 'offensive lineman', 'DE': 'defensive end', 'DT': 'defensive tackle', 'NT': 'nose tackle', 'DL': 'defensive lineman',
       'EDGE': 'pass rusher', 'LB': 'linebacker', 'ILB': 'linebacker', 'OLB': 'linebacker', 'MLB': 'linebacker', 'CB': 'cornerback',
       'DB': 'defensive back', 'S': 'safety', 'FS': 'safety', 'SS': 'safety', 'K': 'kicker', 'P': 'punter', 'LS': 'long snapper',
       'NB': 'nickel back', 'IOL': 'offensive lineman', 'KOS': 'kickoff specialist',
       'PG': 'point guard', 'SG': 'shooting guard', 'SF': 'small forward', 'PF': 'power forward', 'F': 'forward'}


def settled(q):
    return q.get('why') != 'wire' and (q.get('starts') or 0) >= 2


_UNSURE = re.compile(r'questionable|doubtful|game-time|day-to-day|may (?:or may )?not play|uncertain|\bout\b', re.I)


def _injuries(sport, gid, team, name, wire, notes_text=''):
    """('The Bills are about 0.6 points weaker with ... out', points) apart from a backup quarterback (_qb)."""
    pts, who = gr.injury_points(sport, gid, team, wire)
    q = gr.NFL_QB.get(team) or {} if sport == 'nfl' else {}
    if q.get('backup') and q.get('points'):
        pts, who = round(pts - abs(float(q['points'])), 1), who[1:]
    out = ''
    if pts >= 0.5 and who:
        names = [(lambda t: t if t == w else t[0].lower() + t[1:])(gr.plain(w)) for w in who if w]
        names = names[:3] + ([f'{len(names) - 3} more'] if len(names) > 3 else [])
        # pts is only the part the line hasn't caught up with, not all he is worth
        verb = 'are without' if sport in PRO else 'is without'          # a school is singular
        if sport in gr.LEAN:            # doubtful is not out yet
            st = [str(x.get('status') or '').lower() for x in gr._pf(sport, team).get('out') or []]
            if st and any('doubtful' in s for s in st):
                verb = 'will likely be without' if all('doubtful' in s for s in st) else 'are without, or likely without,'
        out = (f'{_the(sport, name, True)} {verb} {_list(names)}, which our line does not fully count, so {"they are" if sport in PRO else name + " is"} about {_pts(pts)} worse than it shows.'
               if names else '')
    back = gr._pf(sport, team).get('back') or [] if sport in gr.LEAN else []
    # he may not play tonight (the feed or the notes say so): 'a game-time decision' and 'playing now' must not both show (2026-12-10)
    clauses = re.split(r'(?<=[.;])\s+', str(notes_text or ''))
    unsure = lambda x: bool(_UNSURE.search(str(x.get('status') or ''))) or any(x['player'].split()[-1] in c and _UNSURE.search(c) for c in clauses)
    for x in [x for x in back if unsure(x) and x['pts'] >= 0.5][:2]:
        out += (f' If {_whose(sport, name)} {x["player"]} plays, the {name} are about {_pts(x["pts"])} better than our line shows, because he missed some of the '
                f'games it is built on.')
    back = [x for x in back if not unsure(x)]
    if sum(x['pts'] for x in back) >= 0.5:
        # 'back' = playing now but missed some of the games behind our line; he may have returned a while ago (Dylan, 2026-12-08)
        new = all(x.get('status') == 'new to the team' for x in back)
        are = 'is' if len(back) == 1 else 'are'
        out += (f' {_whose(sport, name, True)} {_list([x["player"] for x in back[:3]])} {are} ' + ('new to the team' if new else 'playing again after missing some of the games our line is built on')
                + f', so the {name} are about {_pts(sum(x["pts"] for x in back))} better than it shows.')
    return out.strip()


def _left(sport, gap, after, verdict, rough=False):
    """What the injuries and the news leave open, from the live gap. rough: part of it is already in our line (a quarterback
    with 2+ starts), so say which way it points without a number."""
    moved = after is not None and abs(after - gap) >= 0.5 and sport not in ('nhl', 'epl')
    if verdict == 'explained':
        if not moved or abs(after) < 1 or (abs(after) < abs(gap) and after * gap > 0):
            return 'That accounts for most of the gap.'
        verdict = 'partly'      # the injury numbers say otherwise: counting them widens the gap (2026-12-13 Pistons @ Pacers)
    if rough and moved:
        if abs(after) < abs(gap):
            return 'That likely explains some of the gap' + (', but we found no clear reason for the rest.' if verdict else ', but not all of it.')
        return 'That cuts the other way, so it does not explain the gap.'
    if moved and after * gap < 0 and abs(after) >= 1:
        return 'Factor that in, and the gap flips the other way.'
    if moved and abs(after) < abs(gap):
        if abs(after) <= 1:
            return 'That covers most of the gap.'
        return f'Factor that in, and the gap shrinks to about {_pts(after)}' + ('; we found no clear reason for the rest.' if verdict else '.')
    if moved:
        return f'Factor that in, and the gap grows to about {_pts(after)}, so the injuries do not explain it.'
    return {'partly': 'That explains part of the gap; we found no clear reason for the rest.',
            'unexplained': 'We found no news that explains the gap, so it is an open question.'}.get(verdict, '')


def _names(t):
    return {w for w in re.findall(r"[A-Z][a-zA-Z'’.-]{3,}", t or '')}


def news(sport, gid, note, teams, sized=()):
    """(sentences, sources) from the notes. teams: ((key, name), ...) away first; sized: teams whose
    absences get their own sentence with a number, so 'may be worse' is not said twice."""
    esc, src, out = theme.esc, list(note.get('sources') or []) + list(note.get('reasons') or []), []
    story = gr.reword(note.get('story') or '')
    if story:
        out = [story]
    elif note.get('verdict'):
        out = [s for s in _SENT.split(gr.reword(note.get('why') or note.get('summary') or '')) if s and not _OPEN.search(s)]
    if sport == 'nhl':
        out = [s for t in out for s in _SENT.split(t) if not gr.wrong_starter(gid, s)]
    said = ' '.join(out)
    for key, name in teams:
        x = gr.team_note(sport, gid, key, name)
        tonight = gr._tonight(sport, gid, key, name) if sport in gr.LEAN else {}
        if tonight.get('text'):
            src.append(tonight)
            raw = gr.no_goalie_talk(tonight['text']) if sport == 'nhl' and gr.goalie_text(key, name, x) else tonight['text']
            t = ' '.join(s for s in _SENT.split(_end(gr.plain(raw))) if 'played the last game' not in s      # feed wording
                         and not (raw != tonight['text'] and re.match(r'(?:He|His|She|They)\b', s)))
            if t and not story and not (_names(t) - _names(name)) & _names(said):
                out.append(t if name.split()[-1] in t else f'{_the(sport, name, True)}: {t}')
        items = x.get('watch') or []
        src += items
        if story:
            continue
        # skip an item about a player the note already covers
        items = [i for i in items if not (_names(i.get('text')) - _names(name)) & _names(said)][:1 if said else 2]
        for i in items:
            t = _end(gr.plain(i.get('text', '')))
            out.append(t if name.split()[-1] in t else f'{_the(sport, name, True)}: {t}')
        d = {i.get('direction') for i in items}
        if len(d) == 1 and d <= {'too_low', 'too_high'} and not (key in sized and d == {'too_high'}) and not re.search(
                r'weaker|stronger|our (?:\w+ )?rating|(?:helps|hurts) ', ' '.join(i.get('text', '') for i in items), re.I):
            out.append(f'Our rating may not fully reflect that yet, so {_the(sport, name)} could be '
                       f'{"stronger" if d == {"too_low"} else "weaker"} than it shows.')
    links, seen = [], set()
    for s in src:
        url, label = s.get('url'), s.get('source') or 'source'
        if url and url not in seen and label not in seen and len(links) < 4:
            seen |= {url, label}
            links.append(f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>')
    return out, links


def trend_text(sport, key, name, g):
    """
    How the market priced a team against our ratings over its last three games, and whether that moved (Dylan, 2026-12-21).
    g: tonight's gap from this team's side (ours - market). '' when it is small.
    """
    t = gr.market_trend(sport, key) if sport in gr.TREND else None      # NFL, CFB, CBB only (EPL page failed on this, 2026-12-21)
    if not t:
        return ''
    step, last, prev = gr.TREND[sport], t['last3'], t['prev3']
    moved = prev is not None and abs(last - prev) >= step
    if abs(last) < step and not moved:
        return ''
    word = lambda x: 'higher' if x > 0 else 'lower'
    out = (f'In {_whose(sport, name)} last three games, the market rated them about {_pts(last)} {word(last)} than we did'
           if abs(last) >= 0.5 else f'In {_whose(sport, name)} last three games, the market and our ratings roughly agreed on them')
    if moved and abs(prev) >= 0.5:
        out += f', compared with about {_pts(prev)} {word(prev)} in the three before'
    elif moved:
        out += ', after roughly agreeing in the three before'
    same = abs(last) >= 0.5 and last * g < 0         # the market was already where it is tonight
    return out + ((', so the market had already warmed to them before this week.' if last > 0 else
                   ', so the market had already cooled on them before this week.') if same and moved else
                  ', so this gap is not new.' if same else '.')


def rest_text(sport, gid, teams, kick=None):
    """One sentence on rest when it is notable (Dylan, 2026-12-21). NFL rest is in our line; college rest is not."""
    r = {n: gr.rest(sport, gid, k, kick) for k, n in teams}
    if not all(r.values()):
        return ''
    (an, a), (hn, h) = r.items()
    if sport == 'nfl':
        da, dh = a['days'], h['days']
        if not (min(da, dh) <= 5 or max(da, dh) >= 10 or abs(da - dh) >= 3):
            return ''
        def desc(d):
            return ('coming off a bye' if d >= 13 else f'coming off extra rest ({d} days)' if d >= 10 else
                    f'on a short week ({d} days of rest)' if d <= 5 else 'on a normal week')
        return (f'The {an} are {desc(da)}, and the {hn} are {desc(dh)}. Our line already counts the rest difference, '
                'so it does not explain the gap.')
    if sport == 'cbb':
        ra, rh = a['rest'], h['rest']
        if not (a.get('third_in_5') or h.get('third_in_5') or (min(ra, rh) <= 1 and abs(ra - rh) >= 2)):
            return ''
        def desc(n, x):
            d = x['rest']
            s = (f'{n} played yesterday' if d == 0 else f'{n} has had one day off' if d == 1 else f'{n} has had {d} days off')
            return s + (', and this is its third game in five days' if x.get('third_in_5') else '')
        return f'{desc(an, a)}; {desc(hn, h)}. Our line does not account for rest.'
    if sport == 'cfb':
        if abs(a['days'] - h['days']) < 7:
            return ''
        fmt = lambda x: pd_day(x['last'])
        first, second = sorted(((an, a), (hn, h)), key=lambda x: x[1]['last'], reverse=True)
        return (f'{first[0]} last played {fmt(first[1])}, while {second[0]} has been off since {fmt(second[1])}. '
                'Our line does not account for rest or layoffs.')
    return ''


OPT_SHORT = {'draft': 'NFL draft', 'portal': 'transfer portal', 'injury': 'injury', 'other': 'not playing'}


def opt_text(sport, teams):
    """Bowl opt-outs from the sweep (Dylan, 2026-12-21): who each team is without and why, starters first. '' when none."""
    if sport != 'cfb':
        return ''
    out = []
    for k, n in teams:
        xs = gr.opt_outs(k)
        if not xs:
            continue
        top = [x for x in xs if x.get('starter')] or xs
        top = sorted(top, key=lambda x: not x.get('starter'))[:3]
        rest_n = len(xs) - len(top)
        p1 = lambda x: str(x.get('pos') or '').upper().split('/')[0]          # 'CB/PR' -> cornerback
        name = lambda x: (POS[p1(x)] + ' ' if p1(x) in POS else '') + x['player']
        bits = [f'{name(x)} ({OPT_SHORT.get(x.get("why"), "not playing")})' for x in top]
        more = f', plus {rest_n} other player{"" if rest_n == 1 else "s"}' if rest_n else ''
        out.append(f'{n} will be without {_list(bits)}{more}.')
    return (' '.join(out) + ' Our line does not account for opt-outs.') if out else ''


def pd_day(iso):
    from datetime import date
    d = date.fromisoformat(iso)
    return f'{d.strftime("%b")} {d.day}'


EARLY_H = 36          # an injury list says little about a game further out
SETTLED_OUT = 10      # games missed in a row: the line already counts it


def early(sport, gid, teams, kick):
    """
    The early look on an NBA / NHL game before its research is in (Dylan, 2026-12-11: no game that day should have nothing):
    (front of the card, [sentences for Full details]), written here from our own feeds on every build, so it costs no Claude
    usage. ('', []) once either team's notes are in, or when the game has started or is more than EARLY_H away.
    teams: (key, name) pairs, away first.
    """
    import pandas as pd
    import pro_facts
    if sport not in gr.LEAN or kick is None:
        return '', []
    now, kick = pd.Timestamp.now(tz=gr.ET), pd.Timestamp(kick)
    if pd.isna(kick):
        return '', []
    kick = kick.tz_localize(gr.ET) if kick.tzinfo is None else kick.tz_convert(gr.ET)
    if not now < kick < now + pd.Timedelta(hours=EARLY_H) or gr.game_note(sport, gid) or any(gr.team_note(sport, gid, k, n) for k, n in teams):
        return '', []
    front, full = [], []
    settled_ = lambda r: not r['pts'] and (r['never'] or r['missed'] >= SETTLED_OUT)      # pts = the part our line still misses
    before = str((kick - pd.Timedelta(days=1)).date())
    for k, n in teams:
        f = gr._pf(sport, k)
        if sport == 'nba' and pro_facts.WHO:
            rows = pro_facts.WHO.get(k) or []
            out = [r for r in rows if any(g in r['status'] for g in pro_facts.GONE)]
            new, old = [r['player'] for r in out if not settled_(r)], [r['player'] for r in out if settled_(r)]
            maybe = [r['player'] for r in rows if r not in out]
            cut = lambda xs: _list(xs[:3] + ([f'{len(xs) - 3} more'] if len(xs) > 3 else []))
            bits = []
            if new:
                bits.append(f'The {n} are without {cut(new)}.')
            if old:
                bits.append((f'{cut(old)} {"has" if len(old) == 1 else "have"}' if new else f'The {n} have been without {cut(old)}, who {"has" if len(old) == 1 else "have"}')
                            + ' been out a long time, so our line already counts that.')
            if maybe:
                bits.append(f'{cut(maybe)} {"is" if len(maybe) == 1 else "are"} questionable (may or may not play){"" if new or old else f" for the {n}"}.')
            full.append(' '.join(bits) or f'The {n} have no regular players on the injury list.')
            if new or maybe:
                front.append(f'{n}: ' + '; '.join(([f'{cut(new)} out'] if new else []) + ([f'{cut(maybe)} questionable'] if maybe else [])))
        elif sport == 'nhl':
            t = gr.goalie_text(k, n, {})
            if t:
                full.append(t)
                g = f.get('goalies') or []
                split = len(g) > 1 and gr.goalie_role(k, g[0]['name']) == 'shares'
                front.append((f'{g[0]["name"]} or {g[1]["name"]}' if split else g[0]['name']) + f' for the {n}')
        rec = f.get('recent_games') or []
        if sport == 'nba' and rec and rec[0]['date'] == before:
            full.append(f'The {n} played the night before, and our line already counts that.')
    form = []
    for k, n in teams:
        rec = gr._pf(sport, k).get('recent_games') or []
        if len(rec) == 3:
            w = sum(x['result'].startswith('W') for x in rec)
            form.append(f'The {n} {("lost their", "won one of their", "won two of their", "won their")[w]} last three games.')
    if not full:
        return '', []
    if sport == 'nhl':
        head = f"Starting goalies aren't known yet. The usual ones are {' and '.join(front)}." if front else ''
        tired = [n for k, n in teams if gr._pf(sport, k).get('played_yesterday') and gr._today_game(gid)]
        head += f' The {" and the ".join(tired)} played last night.' if tired else ''
    else:
        head = '. '.join(front) + '.' if front else 'Neither team has a new injury to a regular player.' if pro_facts.WHO else ''
    return head.strip(), full + form


SURE = {'official': 'confirmed by an official injury report', 'team': 'confirmed by the team or coach', 'reported': 'from news reports, not confirmed by the team',
        'unclear': 'not settled yet, so check again before the game'}
NEW_H = {'nfl': 48, 'cfb': 48}            # hours an update counts as new (other sports 18)


def newest(sport, gid, note, teams):
    """The newest news, first line of the summary (Dylan, 2026-12-08): the notes' `update`, or None. Not taken
    from the NFL report feed: its dates called a Nov 30 injury new."""
    up = note.get('update') or {}
    at = gr.note_fresh.stamp(up.get('at'))
    now = gr.note_fresh.datetime.now(gr.note_fresh.timezone.utc)
    if up.get('text') and at and 0 <= (now - at).total_seconds() / 3600 + 0.5 <= NEW_H.get(sport, 18):
        day = at.astimezone(ZoneInfo(gr.ET))
        when = 'today' if day.date() == now.astimezone(ZoneInfo(gr.ET)).date() else day.strftime('%A')
        return f'New {when}', _end(gr.plain(up['text']))
    return None


def gap_text(sport, ours, market, home, away, probs=None, big=False):
    """The gap in one short sentence: the card's numbers sit right above the write-up, so it doesn't repeat them."""
    lean = sport in gr.LEAN
    if sport == 'nhl':
        if not probs or any(x is None or x != x or not x for x in probs[:2]):
            return ''
        d = probs[0] - probs[1]
        return (f'The current line gives the {away if d > 0 else home} a better chance than these teams\' recent lines suggest.' if big else
                'The current line is close to what these teams\' recent lines suggest.')
    if sport == 'epl' or market is None or market != market:
        return ''
    g = ours - market
    if lean:
        return (f'The current line is {_pts(g)} higher on {_the(sport, away if g > 0 else home)} than these teams\' recent lines suggest.' if big else
                'The current line is close to what these teams\' recent lines suggest.' if abs(g) < 2 else
                f'The current line is {_pts(g)} away from what these teams\' recent lines suggest, not a big difference.')
    if big:
        return f'We are {_pts(g)} higher on {_the(sport, home if g > 0 else away)} than the market.'
    return ('We and the market have the same line.' if not g else 'We and the market mostly agree on this game.' if abs(g) < 2 else
            f'We and the market are {_pts(g)} apart, not a big difference.')


SHORT, LEAD = 75, 45       # words: a write-up up to SHORT is shown whole; a longer one leads with about LEAD words of news


def _count(xs):
    return len(re.sub(r'<[^>]+>', '', ' '.join(xs)).split())


def compose(new, gap, full, news, worth, look, left, more, total):
    """
    The write-up's paragraphs (Dylan, 2026-12-22: shorter). Up front: what is new, the gap in a sentence, the main news and
    whether it explains the gap. The rest is one tap away under "Read more", each part labeled. Nothing is dropped except
    the opening line that repeated the card's numbers.
    new, gap, full, left, total: HTML ('' when there is none); full: the opening line with every number, used when the
    write-up is short. news, worth (what the absences are worth), look (the early look): sentences; more: recent games, rest, line moves.
    """
    p = lambda xs: f'<p>{" ".join(x for x in xs if x)}</p>' if any(xs) else ''
    body, gap = [*news, *worth, *look], gap or full
    if _count([full, *body, left, *more, total]) <= SHORT:
        return p([new]) + p([full]) + p([*body, left]) + p(more) + p([total])
    # 'Factor that in' needs the number it points to next to it; with several absences the verdict stands on its own
    size = worth[-1:] if 'Factor that in' in left and news and (len(worth) == 1 or worth[-1:] and 'Judging by how' in worth[-1]) else []
    first = [x for x in body if x not in size]
    n = 1
    while n < len(first) and (_count(first[:n + 1] + size) <= LEAD or re.match(r'(?:<[^>]+>)?(?:That|This|It|He|She|They|His|Her|Their) ', first[n]) and _count(first[:n + 1] + size) <= LEAD + 20):
        n += 1              # a sentence that leans on the one before stays with it
    rest = first[n:]
    alone = left if size or not rest else re.sub(r'>Factor that in, and ', '>Counting the lineup news, ', re.sub(r'>That (?=accounts|covers|likely|cuts|explains)', '>The news ', left))
    lead = p([new]) + p([gap, *first[:n], *size, alone])
    total = re.sub(r'>For total points, (\w)', lambda m: '>' + m[1].upper(), total)          # its label says so
    more = more if any(re.search(r'the market|The line has moved', x) for x in more) else [x.replace('>Worth watching: ', '>') for x in more]
    trend = re.search(r'the market|The line has moved', ' '.join(more))
    parts = [(a, b, xs) for a, b, xs in (('news', 'More news', rest), ('market trend' if trend else 'also worth knowing', 'Market trend' if trend else 'Also worth knowing', more),
                                         ('totals', 'Total points', [total] if total else [])) if xs]
    if _count([x for _, _, xs in parts for x in xs]) < 25:
        return lead + ''.join(p(xs) for _, _, xs in parts)
    return (lead + f'<details class="ramore"><summary><span class="ranum">Read more: {", ".join(a for a, _, _ in parts)}</span></summary>'
            + ''.join(p([f'<b class="ranum">{b}:</b>', *xs]) for _, b, xs in parts) + '</details>')


def block(sport, gid, ours, market, home, away, home_name, away_name, wire=None, opened=None, probs=None, kick=None):
    """The whole block, or '' when there is nothing beyond the two lines to say."""
    no_line = market is None or market != market
    raw = 0.0 if no_line else ours - market
    big = not no_line and abs(raw) >= gr.GAP_MIN[sport]
    shown = ours if sport in ('nhl', 'epl') else theme.round_half(ours)
    if big and sport not in ('nhl', 'epl') and abs(shown - market) < gr.GAP_MIN[sport]:
        big = False                                   # the card shows the rounded line
    note = gr.game_note(sport, gid)
    teams = ((away, away_name), (home, home_name))
    live = lambda t: f'<span class="ranum">{theme.esc(t)}</span>'
    sized = {k for k, n in teams if 'worse than it shows' in _injuries(sport, gid, k, n, wire) or _qb(sport, ((k, n),))}
    told, links = news(sport, gid, note, teams, sized)
    qb = [t for t in (_qb(sport, teams),) if t]
    said = ' '.join(told + early(sport, gid, teams, kick)[1] + [str((gr._tonight(sport, gid, k, n) or {}).get('text') or '') for k, n in teams if sport in gr.LEAN])
    inj = [t for t in (_injuries(sport, gid, k, n, wire, said) for k, n in teams) if t]
    if sport == 'nhl':
        inj += [f'The {n} played yesterday, so their backup goalie is more likely to start.' for k, n in teams
                if gr._pf(sport, k).get('played_yesterday') and gr._today_game(gid)
                and not gr.team_note(sport, gid, k, n).get('goalie')]      # the notes already name tonight's goalie
    worth, left = [t for t in (opt_text(sport, teams),) if t] + qb + inj, ''
    look = early(sport, gid, teams, kick)[1]
    if big:
        net = lambda t: gr.lineup_net(sport, gid, t, wire) if sport in gr.LEAN else gr.injury_points(sport, gid, t, wire)[0]
        hp, ap = net(home), net(away)
        left = _left(sport, shown - market, shown - market - hp + ap if hp or ap else None, note.get('verdict'),
                     any(settled(gr.NFL_QB.get(k) or {}) and (gr.NFL_QB.get(k) or {}).get('backup') for k, _ in teams) if sport == 'nfl' else False)
        if not note.get('verdict') and not look:
            left = 'Not researched yet. The front of the card says when the notes arrive.'
    more, swings = [], []
    for k, n, g in ((away, away_name, -raw), (home, home_name, raw)):
        h = None if no_line else gr.history(sport, k, g)
        tr = trend_text(sport, k, n, g) if big else ''
        if tr:
            more.append(tr)
        elif big and sport not in gr.LEAN and gr.history_text(h, n, sport):
            side = 'higher' if h['avg'] > 0 else 'lower'
            same = (h['avg'] > 0) == (g > 0)          # the same way as tonight's gap: part of it is an old disagreement, not news
            more.append(f'We have been {side} on {_the(sport, n)} than the market in {h[side]} of their last {h["n"]} games'
                        + (', so part of this gap is a long-running difference of opinion, not news.' if same else '.'))
        if h and abs(h.get('swing') or 0) >= gr.SWING[sport]:
            why = (note.get('swings') or {}).get(k) or (note.get('swings') or {}).get(n)
            # a game's story or verdict already covers it
            if why and not note.get('story') and not big and not swings and not re.match(r'nothing (?:was )?found', why, re.I):
                swings.append(theme.esc(_end(gr.plain(why))))
    rt = rest_text(sport, gid, teams, kick) if big or sport != 'nfl' else ''      # NFL rest is in our line: only to rule it out
    if rt:
        more.append(rt)
    if not no_line and opened is not None and opened == opened and abs(market - opened) >= 1 and sport not in ('nhl', 'epl'):
        a, b = abs(shown - market), abs(shown - opened)
        if (opened - shown) * (market - shown) < 0 and min(a, b) >= 0.25:
            more.append(f'The line has moved {_pts(market - opened)} since we first saw it and is now on the other side of our number.')   # crossed our line (Dylan, 2026-12-11)
        else:
            way = '' if abs(a - b) < 0.25 else f' {"toward" if a < b else "away from"} our number'
            more.append(f'The line has moved {_pts(market - opened)}{way} since we first saw it.')
    maybe = []
    for x in gr.if_out_game(sport, gid, home, away, ours, wire)[:2]:
        pos = POS.get(str(x.get('pos') or '').upper(), str(x.get('pos') or '').lower()) + ' ' if x.get('pos') else ''
        maybe.append(f'{home_name if x["team"] == home else away_name} {pos}{x["player"]} (about {_pts(x["pts"])})')
    if maybe:
        more.append(f'Worth watching: {_list(maybe)} {"is" if len(maybe) == 1 else "are"} questionable, and the line could move if {"he sits" if len(maybe) == 1 else "either sits"}.')
    checked = note.get('verdict') or told or all(gr.team_note(sport, gid, k, n) for k, n in teams)
    if not (look or told or worth or left or swings or maybe or checked or newest(sport, gid, note, teams) or totals_card.sentences(sport, gid, note)[0]):      # a line move alone is on the card's Line row
        return ''
    if not told and not note.get('verdict') and checked:
        told = ['We found no other big news on either team.' if sport == 'nhl' else 'We checked both teams and found no big news.']
    t_live, t_why, _ = totals_card.sentences(sport, gid, note)
    new = newest(sport, gid, note, teams)
    goalies = [t for t in (gr.goalie_text(k, n, gr.team_note(sport, gid, k, n)) for k, n in teams) if t] if sport == 'nhl' and checked else []
    each = lambda ts, f: [f(x) for t in ts for x in theme.sentences(t)]
    text = compose(f'<b>{theme.esc(new[0])}:</b> {theme.esc(new[1])}' if new else '', live(gap_text(sport, shown, market, home_name, away_name, probs, big)),
                   ' '.join(live(t) for t in (['Early look, before our full research.'] if look else []) + [line_text(sport, shown, market, home_name, away_name, probs, big)]),
                   each(goalies, live) + each(told, theme.esc), each(worth, live), each(look, live), live(left) if left else '', swings + [live(t) for t in more],
                   ' '.join(x for x in (live(t_live) if t_live else '', theme.esc(_end(gr.plain(t_why))) if t_why else '') if x))
    gen = gr.last_verified(sport, gid, (home, home_name), (away, away_name)) if checked else None
    sure = SURE.get(note.get('basis')) if note.get('story') else None
    foot = ' · '.join(([f'How sure: {sure}'] if sure else []) + ([f'Sources: {", ".join(links)}'] if links else []) + ([f'Checked {theme.esc(gr.when_text(gen))}'] if gen else []))
    if look:
        when = gr.check_text(sport, gid, kick, teams)[1].replace('Research Assistant notes arrive', 'Full research arrives').replace('Research Assistant notes', 'Full research')
        foot = f'Written automatically from the injury list, scores and stats we have now. {when}'.strip().rstrip('.')
    foot = (foot + '. ' if foot else '') + ('Written with AI, so check the sources before relying on it. News does not change our line.' if links else '')
    text = re.sub(r'(\b(?:Jr|Sr|St|[A-Z])\.)\.(?=\s|<|$)', r'\1', text)
    return (f'<div class="lmove gapwhy">{theme.k("Research Assistant")}' + text
            + (f'<div><span class="hint">{foot.strip()}</span></div>' if foot else '') + '</div>')
