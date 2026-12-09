"""
note_audit.py
AlphaPoint Sports — nightly fact-check of the Research Assistant notes (Dylan, 2026-11-23: "Yes, do both").

A note written from search snippets once claimed a Nevada loss that never happened, and the first full audit found four
more wrong or outdated facts. This runs every day in GitHub Actions (.github/workflows/audit.yml), which can reach
the results feeds (nflverse, CFBD and CollegeBasketballData for NFL / CFB / CBB; ESPN for NBA, NHL, EPL), and checks every note in gap_notes_{sport}.json:
  1. every score / record ("59-10", "1-5") against both teams' completed results, this season and last;
  2. every result named in words ("beat Iowa", "loss at Houston") against the teams' actual opponents this season;
  3. every games-missed count ("missed six games") whose entry hasn't been re-checked in STALE_COUNT_DAYS: counts go
     out of date as games are played, so those are listed for re-verification.
Anything it can't confirm goes to reports/note_audit.json (read by gap_todo.py, so the hourly cloud catch-up fixes it)
and reports/note_audit.md (read by the daily digest). An entry can list numbers a run has confirmed by hand in
"verified_numbers" (e.g. a conference record), and the audit then skips them.

Run: python note_audit.py   (writes the two reports; exit code 0 always)
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

SPORTS = ('nfl', 'cfb', 'cbb')      # NBA / NHL: see PRO
H = 'https://site.api.espn.com/apis/site/v2/sports/'
PATH = {'nfl': 'football/nfl', 'cfb': 'football/college-football', 'cbb': 'basketball/mens-college-basketball',
        'nba': 'basketball/nba', 'nhl': 'hockey/nhl', 'epl': 'soccer/eng.1'}
SEASONS = {'nfl': [2026, 2025], 'cfb': [2026, 2025], 'cbb': [2027, 2026], 'nba': [2027, 2026], 'nhl': [2027, 2026],
           'epl': [2026, 2025]}
STALE_COUNT_DAYS = 3
IDLE_DAYS = 7          # a team with no upcoming game and none in this many days is not checked
SRC = {'nfl': 'nflverse', 'cfb': 'CFBD', 'cbb': 'CollegeBasketballData', 'nba': 'balldontlie', 'nhl': 'PuckAPI'}
NUM = re.compile(r'(?<![\d.$#])(\d{1,3})-(\d{1,3})(?![\d%])')
NOT_A_RESULT = re.compile(r'^\s*(\+|weeks?|days?|months?|pts|points|point|mpg|minutes|min|yards|yds|goals?|games? (?:out|away)|'
                          r'percent|%|ft|feet|inches|lbs|mph|seasons?)\b', re.I)
BEFORE_NOT_RESULT = re.compile(r'(weeks?|games?|days?|by|about|around|roughly|top|No\.|\+)\s*$', re.I)
SPLIT = re.compile(r'^\s*(ATS|against the spread|in (conference|league|the [A-Z]|Big|SEC|ACC|CUSA|MAC|AAC)|at home|on the road|'
                   r'road|home|away|since|over (its|their|the)|straight up|SU|O/U|vs\.?|against|in (his|its|their)|when|with|without|'
                   r'in one-score|in close|in games|in league|conference)', re.I)
VERB = re.compile(r'\b(beat|beating|lost to|loss to|losses to|win over|wins over|fell to|defeated|upset|routed|blew out|edged|'
                  r'swept|drew with|draw with|lost at|won at|loss at|win at)\s+(?:No\.\s*\d+\s+)?', re.I)
MISSED = re.compile(r'\bmiss(?:ed|ing)?\s+(?:the\s+)?(?:last\s+)?(\w+)\s+(?:straight\s+|consecutive\s+)?games\b', re.I)
NFL_GID = re.compile(r'^\d{4}_\d{2}_([A-Z]{2,3})_([A-Z]{2,3})$')
S = requests.Session()


def get(url, **params):
    for _ in range(3):
        try:
            r = S.get(url, params={k: v for k, v in params.items() if v is not None}, timeout=30)
            if r.ok:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1)
    return {}


# ---- NFL / CFB / CBB: nflverse, CFBD and CollegeBasketballData (2026-11-23, off ESPN). Team ids are our team keys.
PRO = ('nba', 'nhl')        # checked inside the hourly build from the saved licensed feeds (gap_research.write_candidates);
                            # what they flag travels in gap_candidates_{sport}.json, and no scores file is published
PRO_GID = re.compile(r'^\d{8}_([A-Z]{2,4})_([A-Z]{2,4})$')
PICKY = re.compile(r'\b(betting edge|an edge|value on|good bet|best bet|strong bet|fade|we lean|lean(?:s)? (?:to|toward) (?:the )?[A-Z]\w+ [+−-]\d)')
OWN = ('nfl', 'cfb', 'cbb') + PRO
_OWN = {}
_TEAMS_OF = {}      # sport -> {game id: (home, away)} for every game, played or not


def _own_games(sp):
    """[(game id, date, home, away, home pts, away pts, season order)] for this season (0) and last (1)."""
    out, both = [], _TEAMS_OF.setdefault(sp, {})
    if sp in PRO:
        import pandas as pd
        g = pd.read_csv('nbav_feed_games.csv' if sp == 'nba' else 'nhl_feed_scores.csv')
        if sp == 'nba':
            g = g[g['final'] == 1].rename(columns={'home_pts': 'hs', 'away_pts': 'as_'})
        else:
            g = g.rename(columns={'home_goals': 'hs', 'away_goals': 'as_'})
        out = [(f"{str(r.date)[:10].replace('-', '')}_{r.away}_{r.home}", str(r.date)[:10], r.home, r.away, int(r.hs), int(r.as_), 0)
               for r in g.itertuples()]
    elif sp == 'nfl':
        import pandas as pd
        g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
        g['home_team'] = g['home_team'].replace({'STL': 'LA', 'SD': 'LAC', 'OAK': 'LV'})
        g['away_team'] = g['away_team'].replace({'STL': 'LA', 'SD': 'LAC', 'OAK': 'LV'})
        for n, yr in enumerate(SEASONS['nfl']):
            for r in g[g.season == yr].itertuples():
                both[r.game_id] = (r.home_team, r.away_team)
            for r in g[(g.season == yr) & g.home_score.notna()].itertuples():
                out.append((r.game_id, r.gameday, r.home_team, r.away_team, int(r.home_score), int(r.away_score), n))
    elif sp == 'cfb':
        import cfb_value_metrics as vm
        for n, yr in enumerate(SEASONS['cfb']):
            for st in ('regular', 'postseason'):
                for x in vm.cfbd_get('/games', params={'year': yr, 'seasonType': st}) or []:
                    both[str(x['id'])] = (x['homeTeam'], x['awayTeam'])
                    if x.get('completed') and x.get('homePoints') is not None and x.get('awayPoints') is not None:
                        out.append((str(x['id']), x['startDate'][:10], x['homeTeam'], x['awayTeam'],
                                    int(x['homePoints']), int(x['awayPoints']), n))
    else:
        import cbb_value_metrics as vm
        for n, yr in enumerate(SEASONS['cbb']):
            for lo, hi in (('10-15', '12-01'), ('12-01', '01-15'), ('01-15', '03-01'), ('03-01', '04-15')):
                a, b = f'{yr - 1 if lo >= "10" else yr}-{lo}', f'{yr - 1 if hi >= "10" else yr}-{hi}'
                for x in vm.cbbd_get('/games', {'season': yr, 'startDateRange': a, 'endDateRange': b}) or []:
                    both[str(x.get('sourceId') or x['id'])] = (x['homeTeam'], x['awayTeam'])
                    if str(x.get('status', '')).lower() == 'final' and x.get('homePoints') is not None:
                        out.append((str(x.get('sourceId') or x['id']), x['startDate'][:10], x['homeTeam'],
                                    x['awayTeam'], int(x['homePoints']), int(x['awayPoints']), n))
    return sorted(set(out), key=lambda r: (r[6], r[1]))


def _own_index(sp):
    idx = {}
    if sp in PRO:
        tm = json.load(open('pro_teams.json', encoding='utf-8'))[sp]
        loc = [t['location'] for t in tm]
        for t in tm:
            for k in (t['abbr'], t['name'], t['short'], t['location'] if loc.count(t['location']) == 1 else None):
                if k:
                    idx.setdefault(k.lower(), t['abbr'])
    elif sp == 'nfl':
        import nfl_value_metrics as nv
        for ab, full in nv.NFL_TEAMS.items():
            for k in (ab, full, full.rsplit(' ', 1)[0], full.rsplit(' ', 1)[-1]):
                idx.setdefault(k.lower(), ab)
    elif sp == 'cfb':
        import cfb_value_metrics as vm
        for t in vm.cfbd_get('/teams/fbs', params={'year': SEASONS['cfb'][0]}) or []:
            for k in [t.get('school'), t.get('abbreviation'), t.get('mascot') and f"{t['school']} {t['mascot']}"] + \
                     list(t.get('alternateNames') or []):
                if k:
                    idx.setdefault(k.lower(), t['school'])
    else:
        import cbb_value_metrics as vm
        for t in vm.cbbd_get('/teams', {'season': SEASONS['cbb'][0]}) or []:
            for k in (t.get('school'), t.get('abbreviation'), t.get('displayName'), t.get('shortDisplayName')):
                if k:
                    idx.setdefault(k.lower(), t['school'])
    known = set(idx.values())
    for g in _OWN[sp]['games']:                       # opponents of listed teams (FCS, non-D1) by name
        if g[2] in known or g[3] in known:
            for t in g[2:4]:
                idx.setdefault(t.lower(), t)
    return idx


def _own(sp):
    if sp not in _OWN:
        _OWN[sp] = {'games': _own_games(sp)}
        _OWN[sp]['idx'] = _own_index(sp)
    return _OWN[sp]


def team_index(sp):
    if sp in OWN:
        return _own(sp)['idx'] if _own(sp)['games'] else {}
    d = get(H + PATH[sp] + '/teams', limit=1000, groups=50 if sp == 'cbb' else None)
    idx = {}
    for lg in ((d.get('sports') or [{}])[0].get('leagues') or []):
        for t in lg.get('teams', []):
            t = t['team']
            for k in ('abbreviation', 'location', 'shortDisplayName', 'displayName', 'nickname'):
                if t.get(k):
                    idx.setdefault(t[k].lower(), t['id'])
    return idx


_SCHED = {}


def schedule(sp, tid):
    """(score pairs both orders, running W-L records, opponent ids this season) for one team."""
    if (sp, tid) in _SCHED:
        return _SCHED[(sp, tid)]
    pairs, recs, opps = set(), set(), set()
    if sp in OWN:
        wl = {}
        for gid, d, h, a, hs, as_, n in _own(sp)['games']:
            if tid not in (h, a):
                continue
            pairs |= {(hs, as_), (as_, hs)}
            w, l = wl.get(n, (0, 0))
            win = hs > as_ if tid == h else as_ > hs
            wl[n] = (w + 1, l) if win else (w, l + 1)
            recs.add('%d-%d' % wl[n])
            if n == 0:
                opps.add(a if tid == h else h)
        _SCHED[(sp, tid)] = (pairs, recs, opps)
        return _SCHED[(sp, tid)]
    for n, season in enumerate(SEASONS[sp]):
        for st in ([2, 3] if sp != 'epl' else [None]):
            d = get(H + PATH[sp] + f'/teams/{tid}/schedule', season=season, seasontype=st)
            w = l = 0
            for e in d.get('events', []):
                c = e['competitions'][0]
                if not c.get('status', {}).get('type', {}).get('completed'):
                    continue
                sc, win = [], False
                for cp in c['competitors']:
                    s = cp.get('score')
                    s = s.get('value') if isinstance(s, dict) else s
                    try:
                        sc.append(int(float(s)))
                    except (TypeError, ValueError):
                        pass
                    if cp.get('team', {}).get('id') == str(tid):
                        win = bool(cp.get('winner'))
                    elif n == 0:
                        opps.add(cp.get('team', {}).get('id'))
                if len(sc) == 2:
                    pairs |= {(sc[0], sc[1]), (sc[1], sc[0])}
                    w, l = (w + 1, l) if win else (w, l + 1)
                    recs.add(f'{w}-{l}')
    _SCHED[(sp, tid)] = (pairs, recs, opps)
    return _SCHED[(sp, tid)]


def game_teams(sp, gid, idx):
    m = NFL_GID.match(str(gid)) or (PRO_GID.match(str(gid)) if sp in PRO else None)
    if m:
        return [idx.get(a.lower()) for a in m.groups() if idx.get(a.lower())]
    if sp in OWN:
        return list(_TEAMS_OF.get(sp, {}).get(str(gid), ()))
    d = get(H + PATH[sp] + '/summary', event=gid)
    try:
        return [c['team']['id'] for c in d['header']['competitions'][0]['competitors']]
    except (KeyError, IndexError, TypeError):
        return []


def _age_days(stamp, now):
    try:
        t = datetime.fromisoformat(stamp)
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        return (now - t).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


def items(n):
    """(where, entry, text, subject team keys, gid) for every sentence in a notes file."""
    for t, v in (n.get('teams') or {}).items():
        for i, w in enumerate(v.get('watch') or []):
            yield f'teams/{t}/watch[{i}]', v, w.get('text', ''), [t], None
        if (v.get('tonight') or {}).get('text'):
            if v['tonight'].get('new'):
                yield f'teams/{t}/tonight/new', v, v['tonight']['new'], [t], v['tonight'].get('gid')
            yield f'teams/{t}/tonight', v, v['tonight']['text'], [t], v['tonight'].get('gid')
    for g, v in (n.get('games') or {}).items():
        for fld in ('why', 'summary', 'story'):
            if v.get(fld):
                yield f'games/{g}/{fld}', v, v[fld], [], g
        for i, r in enumerate(v.get('reasons') or []):
            yield f'games/{g}/reasons[{i}]', v, r.get('text', ''), [], g
        for t, x in (v.get('swings') or {}).items():
            yield f'games/{g}/swings/{t}', v, x, [t], g
        for i, r in enumerate(v.get('returning') or []):
            yield f'games/{g}/returning[{i}]', v, r.get('text', ''), [], g


def _live_scope(sp, now):
    """
    (game ids that have kicked off, team keys with nothing left to check) from projections_{sp}.csv (Dylan, 2026-12-06
    audit: the check kept flagging notes on finished games and on CFB teams whose season was over, which spent Research
    Assistant runs). A team counts as done when it has no upcoming game logged and its last one is over IDLE_DAYS old;
    a game or team the log doesn't know is still checked.
    """
    import csv
    started, last, upcoming = set(), {}, set()
    try:
        rows = list(csv.DictReader(open(f'projections_{sp}.csv', encoding='utf-8')))
    except OSError:
        return set(), set()
    for r in rows:
        try:
            k = datetime.fromisoformat(r['kickoff'])
        except (TypeError, ValueError, KeyError):
            continue
        k = k if k.tzinfo else k.replace(tzinfo=timezone.utc)
        for t in (r.get('home'), r.get('away')):
            if k > now:
                upcoming.add(t)
            else:
                last[t] = max(last.get(t, k), k)
        if k <= now:
            started.add(str(r['game_id']))
    done = {t for t, k in last.items() if t not in upcoming and (now - k).days > IDLE_DAYS}
    return started, done


def audit(sp, now):
    try:
        n = json.load(open(f'gap_notes_{sp}.json', encoding='utf-8'))
    except (OSError, ValueError):
        return []
    started, idle = _live_scope(sp, now)
    idx = team_index(sp)
    if not idx:
        return [{'sport': sp, 'where': '-', 'text': '', 'issues': ['team list or results unavailable: audit skipped']}]
    names = sorted((k for k in idx if len(k) > 3), key=len, reverse=True)
    out = []
    for where, entry, text, keys, gid in items(n):
        if (gid is not None and str(gid) in started) or (gid is None and keys and all(k in idle for k in keys)):
            continue                     # a finished game, or a team with no game left to research
        nums = [m for m in NUM.finditer(text)
                if not NOT_A_RESULT.match(text[m.end():]) and not BEFORE_NOT_RESULT.search(text[:m.start()])]
        named = [m for m in VERB.finditer(text)]
        missed = MISSED.findall(text)
        picky = PICKY.search(text) if sp in PRO else None
        if not (nums or named or missed or picky):
            continue
        tids = game_teams(sp, gid, idx) if gid else []
        tids += [idx[k.lower()] for k in keys if k.lower() in idx]
        subjects = list(dict.fromkeys(tids))
        mentioned = [idx[nm] for nm in names if re.search(r'\b' + re.escape(nm) + r'\b', text.lower())]
        issues = [f'"{picky.group(0)}": NBA / NHL notes explain a gap and never suggest a side'] if picky else []
        ok_nums = set(entry.get('verified_numbers') or [])
        if nums:
            pairs, recs = set(), set()
            for tid in list(dict.fromkeys(subjects + mentioned))[:8]:
                p, r, _ = schedule(sp, tid)
                pairs |= p
                recs |= r
            for m in nums:
                a, b = m.groups()
                s = f'{a}-{b}'
                if s in ok_nums or (int(a), int(b)) in pairs or s in recs:
                    continue
                kind = 'a split record (conference / since / ATS)' if SPLIT.match(text[m.end():]) else 'a score or record'
                issues.append(f'{s}: not found as {kind} in {SRC.get(sp, "ESPN")} results')
        for m in named:
            rest = text[m.end():m.end() + 40].lower()
            opp = next((nm for nm in names if rest.startswith(nm)), None)
            # the team that played it can be the game's team or another team named in the sentence ('Buffalo beat ...')
            players = [t for t in dict.fromkeys(subjects + mentioned) if t != idx.get(opp)]
            if not opp or not players:
                continue
            if not any(idx[opp] in schedule(sp, s)[2] for s in players):
                issues.append(f'"{m.group(0).strip()} {opp}": no such game this season in {SRC.get(sp, "ESPN")} results')
        if missed:
            age = _age_days(entry.get('checked'), now)
            if age is None or age > STALE_COUNT_DAYS:
                issues.append(f'games-missed count ("missed {missed[0]} games") last verified '
                              f'{"never" if age is None else f"{age:.0f} days ago"}: re-count it from the game log')
        if issues:
            out.append({'sport': sp, 'where': where, 'text': text, 'issues': issues})
    return out


def main():
    now = datetime.now(timezone.utc)
    flagged = []
    for sp in SPORTS:
        flagged += audit(sp, now)
    os.makedirs('reports', exist_ok=True)
    json.dump({'generated': now.isoformat(timespec='seconds'), 'items': flagged},
              open('reports/note_audit.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    lines = [f'Date: {now.astimezone().strftime("%Y-%m-%d %H:%M")}',
             f'Flagged: {len(flagged)} note sentences could not be confirmed against the results feeds', '']
    for f in flagged:
        lines.append(f"{f['sport'].upper()} {f['where']}: " + '; '.join(f['issues']))
        lines.append(f"    \"{f['text'][:220]}\"")
    open('reports/note_audit.md', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    write_scores()
    write_qb_starts()


def write_qb_starts():
    """reports/nfl_qb_starts.json: {team: [[week, quarterback, date], ...]} this season (nflverse), for note_check.py."""
    import pandas as pd
    try:
        g = pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv', low_memory=False)
        import nfl_model
        g = nfl_model.true_starters(g[(g.season == SEASONS['nfl'][0]) & g.home_score.notna()].sort_values(['gameday', 'gametime']), SEASONS['nfl'][0])
    except Exception as e:
        print(f'  ! nfl_qb_starts: {e}')
        return
    out = {}
    for r in g.itertuples():
        for t, q in ((r.home_team, r.home_qb_name), (r.away_team, r.away_qb_name)):
            if isinstance(q, str):
                out.setdefault(t, []).append([int(r.week), q, r.gameday])
    if out:
        json.dump(out, open('reports/nfl_qb_starts.json', 'w', encoding='utf-8'), ensure_ascii=False)


def write_scores():
    """reports/scores_{nfl,cfb,cbb}.csv: this season's finals from nflverse / CFBD / CollegeBasketballData, so the cloud
    Research Assistant runs can verify results from feeds we may use instead of ESPN's API (2026-11-29)."""
    import csv
    for sp in SPORTS:
        try:
            games = [g for g in _own(sp)['games'] if g[6] == 0]
        except Exception as e:
            print(f'  ! scores_{sp}: {e}')
            continue
        if not games:
            continue
        with open(f'reports/scores_{sp}.csv', 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['game_id', 'date', 'home', 'away', 'home_pts', 'away_pts'])
            w.writerows(g[:6] for g in games)


if __name__ == '__main__':
    main()
