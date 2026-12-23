"""
injury_wire.py
AlphaPoint Sports — Injury Wire (betting-relevant injury news only)
Dylan Kelly

Not an injury report. Only news that could move a line:
  QB         — any status change for a team's starting QB (out, questionable, returning)
  CLUSTER    — 2+ starters out in the same unit (OL, secondary, receivers, front seven)
  KEY        — a high-snap starter newly out or doubtful
  RETURNING  — a starter back after missing games (the line may still price him out)
  NEWS       — CFB headlines (no structured injury data exists for college)

Two layers:
  1. Rules (this file) build a candidate list every run:
       NFL — ESPN's injury feed + nflverse snap counts (who actually starts)
       CFB — Google News injury headlines per team
     and save it to injury_candidates_{sport}.json.
  2. During a scheduled refresh, Claude reads the candidates, keeps only what matters for
     betting, and writes injury_wire_{sport}.json (see refresh_*.md). The dashboards use
     that curated file when it's fresh for the current week, otherwise the rule-based list.
"""

import html
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import pandas as pd
import requests

ESPN_NFL_PAGE     = 'https://www.espn.com/nfl/injuries'
# NFL (Dylan, 2026-11-23: off ESPN before the paid tier): the league's official weekly injury report and weekly
# rosters (injured reserve), both from nflverse (free, CC BY 4.0). The report starts with Wednesday's practice report;
# it has statuses and practice participation, no notes.
NFL_REPORT_URL    = 'https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.parquet'
NFL_ROSTER_URL    = 'https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{season}.parquet'
NFL_PAGE          = 'https://www.nfl.com/injuries/'
NFL_SOURCE        = 'NFL injury report'
PRACTICE = {'Did Not Participate In Practice': 'did not practice', 'Limited Participation in Practice': 'limited in practice',
            'Full Participation in Practice': 'full practice'}
SNAPS_URL         = 'https://github.com/nflverse/nflverse-data/releases/download/snap_counts/snap_counts_{season}.parquet'
GNEWS_RSS         = 'https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en'

CURATED_MAX_AGE_H = 48     # older curated files fall back to the rule-based list
NEWS_CACHE_H      = 2
STARTER_PCT       = 0.60   # share of snaps (offense or defense) that makes a player a starter
KEY_PCT           = 0.75   # starters at or above this share can be a KEY item on their own
FRESH_DAYS        = 10     # KEY items only for news updated within this many days
RETURN_DAYS       = 7

OUTISH   = {'Out', 'Doubtful', 'Injured Reserve', 'Suspension'}
UNITS    = {
    'OL': {'T', 'OT', 'G', 'OG', 'C', 'OL'},
    'secondary': {'CB', 'S', 'FS', 'SS', 'DB'},
    'receivers': {'WR'},
    'front seven': {'DE', 'DT', 'NT', 'DL', 'LB', 'OLB', 'ILB', 'MLB', 'EDGE'},
}
TAG_ORDER = {'QB': 0, 'CLUSTER': 1, 'RETURNING': 2, 'KEY': 3, 'NEWS': 4}
INJURY_WORDS = re.compile(
    r'injur|\bout\b|questionable|doubtful|status|return|back from|available|availability|sidelined|'
    r'surgery|torn|\bacl\b|concussion|week-to-week|day-to-day|season-ending|ruled out|miss(es|ing)?\b|'
    r'quarterback|\bqb\b|starter', re.I)


# Bowl news: who won't play or coach. The Injury Wire and Rating watch items that say so are repeated on the card front.
BOWL_NEWS = re.compile(r"\bopt(?:s|ed|ing)?[ -]?outs?\b|\bopting out\b|\bportal\b|\bfired\b|\bparted ways\b|\bhired\b|\bhires\b|\binterim\b|"
                       r"\bcoaching (?:change|search|move)|\bnew (?:head )?coach\b|\bresign(?:s|ed)\b|\b(?:won't|will not|not) coach\b|"
                       r"\bleft for\b|\bleaving for\b|\bskip(?:s|ping)? the (?:bowl|game)|\bsit(?:s|ting)? out the bowl", re.I)


def _now():
    return datetime.now(timezone.utc)


def _norm(name):
    s = re.sub(r"[^a-z ]", '', str(name).lower().replace('-', ' '))
    s = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b', '', s)
    return ' '.join(s.split())


def _clip(text, n=170):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= n else text[:n - 1].rsplit(' ', 1)[0] + '…'


def _cache_fresh(path, hours):
    return os.path.exists(path) and (time.time() - os.path.getmtime(path)) / 3600 < hours


# ==========================================
# NEWS HEADLINES (Google News RSS)
# ==========================================
def google_news(query, days=5, limit=4, cache_file='news_cache.json', also=None):
    """Recent injury-related headlines for a query: [{title, source, url, date}]. Cached NEWS_CACHE_H hours. also: a second pattern to keep."""
    cache = {}
    if os.path.exists(cache_file):
        try:
            with open(cache_file, encoding='utf-8') as f:
                cache = json.load(f)
        except Exception:
            cache = {}
    hit = cache.get(query)
    if hit and time.time() - hit['t'] < NEWS_CACHE_H * 3600:
        return hit['items']

    items = []
    try:
        url = GNEWS_RSS.format(q=quote_plus(f'{query} when:{days}d'))
        for attempt in range(3):   # the feed occasionally drops a connection; retry briefly
            try:
                r = requests.get(url, timeout=20)
                r.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(1.5)
        for block in re.findall(r'<item>(.*?)</item>', r.text, re.S):
            title = html.unescape(re.sub(r'<[^>]+>', '', (re.search(r'<title>(.*?)</title>', block, re.S) or [None, ''])[1]))
            link = (re.search(r'<link>(.*?)</link>', block, re.S) or [None, ''])[1].strip()
            pub = (re.search(r'<pubDate>(.*?)</pubDate>', block, re.S) or [None, ''])[1]
            src = html.unescape((re.search(r'<source[^>]*>(.*?)</source>', block, re.S) or [None, ''])[1])
            if src and title.endswith(' - ' + src):
                title = title[: -len(src) - 3]
            if not (INJURY_WORDS.search(title) or also and also.search(title)):
                continue
            try:
                date = datetime.strptime(pub[:25], '%a, %d %b %Y %H:%M:%S').strftime('%Y-%m-%d')
            except ValueError:
                date = ''
            items.append({'title': title, 'source': src, 'url': link, 'date': date})
            if len(items) >= limit:
                break
        time.sleep(0.4)   # be gentle with the feed
    except Exception as e:
        print(f'  ! news fetch failed for {query!r}: {e}')
        return hit['items'] if hit else []

    cache[query] = {'t': time.time(), 'items': items}
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    return items


# ==========================================
# NFL RULES
# ==========================================
def _nfl_snaps(season):
    path = f'nfl_snaps_{season}.csv'
    if _cache_fresh(path, 12):
        return pd.read_csv(path)
    try:
        cols = ['week', 'player', 'position', 'team', 'offense_snaps', 'offense_pct', 'defense_pct']
        s = pd.read_parquet(SNAPS_URL.format(season=season), columns=cols)
        s.to_csv(path, index=False)
        return s
    except Exception as e:
        print(f'  ! snap counts unavailable: {e}')
        return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame()


def _nfl_starters(snaps):
    """
    Per (team, normalized name): snap share, games, missed recent games.
    Also each team's QB1 set (QBs with ≥40% of the team's season QB snaps or the most snaps lately).
    """
    if snaps.empty:
        return {}, {}
    s = snaps.copy()
    s['pct'] = s[['offense_pct', 'defense_pct']].max(axis=1)
    s = s[s['pct'] > 0]
    s['key'] = s['player'].map(_norm)
    last3 = {t: set(sorted(g['week'].unique())[-3:]) for t, g in s.groupby('team')}
    last1 = {t: max(w) for t, w in last3.items()}
    team_weeks = {t: sorted(g['week'].unique()) for t, g in s.groupby('team')}
    info = {}
    for (team, key), g in s.groupby(['team', 'key']):
        weeks = set(g['week'])
        info[(team, key)] = {
            'pct': float(g['pct'].mean()), 'games': int(g['week'].nunique()),
            'missed_recent': len(last3[team] - weeks),
            'missed_last': int(last1[team] not in weeks),   # sat out the team's most recent game
            'missed': sum(1 for w in team_weeks[team] if w > max(weeks)),   # straight games missed since he last played
            'team_games': len(team_weeks[team]),
            'pos': g['position'].iloc[-1],
        }
    qbs = {}
    for team, g in s[s['position'] == 'QB'].groupby('team'):
        season = g.groupby('key')['offense_snaps'].sum()
        recent = g[g['week'].isin(last3[team])].groupby('key')['offense_snaps'].sum()
        keep = set(season[season >= 0.4 * season.sum()].index)
        if not recent.empty:
            keep.add(recent.idxmax())
        qbs[team] = keep
    return info, qbs


def nfl_candidates(season, week, games, team_names):
    """
    games: list of (away_abbr, home_abbr). team_names: abbr → full name.
    Returns the candidate dict written to injury_candidates_nfl.json.
    """
    abbr_by_name = {v: k for k, v in team_names.items()}
    playing = {t for g in games for t in g}
    info, qbs = _nfl_snaps_info(season)

    now = _now()
    teams = {}
    for r in _nfl_report_rows(season, week, playing):
        st = info.get((r['team'], _norm(r['name'])), {})
        r.update({'pos': r['pos'] or st.get('pos', ''), 'date': now.strftime('%Y-%m-%d'),
                  'pct': round(st.get('pct', 0.0), 2), 'missed_recent': st.get('missed_recent', 0),
                  'missed_last': st.get('missed_last', 0), 'missed': st.get('missed'),
                  'team_games': st.get('team_games'), 'qb1': _norm(r['name']) in qbs.get(r['team'], set())})
        teams.setdefault(r.pop('team'), []).append(r)

    it = lambda *a: _item(*a, source=NFL_SOURCE, url=NFL_PAGE)
    out = {'sport': 'nfl', 'week': week, 'collected': now.isoformat(timespec='minutes'), 'games': games, 'teams': {}}
    for abbr in sorted(playing):
        rows = teams.get(abbr, [])
        items, used = [], set()

        # QB: any non-active starting QB, or a starting QB back after missing time
        for r in rows:
            if not r['qb1'] and not (r['pos'] == 'QB' and r['pct'] >= 0.4):
                continue
            used.add(r['name'])
            if r['status'] != 'Active':
                items.append(it(abbr, 'QB', f"QB {r['name']} {r['status'].lower()}"
                                   f"{' (' + r['injury'].lower() + ')' if r['injury'] else ''} — {r['note']}", r))
            elif r['days_old'] <= RETURN_DAYS and r['missed_last'] and not r.get('pending'):
                items.append(it(abbr, 'RETURNING', f"QB {r['name']} back after missing time — {r['note']}", r))

        # CLUSTER: 2+ starters out in one unit
        for unit, positions in UNITS.items():
            hits = [r for r in rows if r['name'] not in used and r['pos'] in positions
                    and r['status'] in OUTISH and r['pct'] >= STARTER_PCT]
            if len(hits) >= 2:
                used.update(r['name'] for r in hits)
                who = ', '.join(f"{r['name']} ({r['pos']}, {r['status']})" for r in sorted(hits, key=lambda r: -r['pct']))
                newest = min(hits, key=lambda r: r['days_old'])
                items.append(it(abbr, 'CLUSTER', f"{len(hits)} {unit} starters out: {who}", newest))

        # KEY: high-snap starter newly out/doubtful, or questionable if he's an every-down player
        keys = [r for r in rows if r['name'] not in used and r['days_old'] <= FRESH_DAYS and (
                (r['status'] in OUTISH and r['pct'] >= KEY_PCT) or (r['status'] == 'Questionable' and r['pct'] >= 0.85))]
        for r in sorted(keys, key=lambda r: -r['pct'])[:2]:
            used.add(r['name'])
            items.append(it(abbr, 'KEY', f"{r['pos']} {r['name']} {r['status'].lower()}"
                               f"{' (' + r['injury'].lower() + ')' if r['injury'] else ''} — {r['note']}", r))

        # RETURNING: starter who sat out the last game and is now active or questionable
        rets = [r for r in rows if r['name'] not in used and r['status'] in ('Active', 'Questionable')
                and r['days_old'] <= RETURN_DAYS and r['missed_last'] and r['pct'] >= STARTER_PCT and not r.get('pending')]
        for r in sorted(rets, key=lambda r: -r['pct'])[:2]:
            items.append(it(abbr, 'RETURNING', f"{r['pos']} {r['name']} trending back — {r['note']}", r))

        # Raw notes for the curation step: every starter on the report, plus QBs
        raw = [r for r in rows if r['pct'] >= STARTER_PCT or r['pos'] == 'QB']
        news = google_news(f'"{team_names[abbr]}" injury', cache_file='news_cache_nfl.json') if items or raw else []
        unit_of = lambda r: next((u for u, ps in UNITS.items() if r['pos'] in ps), None)
        card = card_entries(rows, lambda r: r['qb1'] or r['pct'] >= KEY_PCT, lambda r: r['pct'] >= STARTER_PCT,
                            OUTISH, {'Questionable'},
                            lambda r: (r['status'] in ('Active', 'Questionable') and r['missed_last'] and (r.get('missed') or 0) >= 1
                                       and r['days_old'] <= RETURN_DAYS and r['pct'] >= STARTER_PCT), unit_of)
        out['teams'][abbr] = {'name': team_names[abbr], 'items': items, 'starters_on_report': raw, 'headlines': news,
                              'card': card}
    return out


def _nfl_parquet(url, path, cols):
    """Download an nflverse file, keeping a local copy for outages."""
    try:
        d = pd.read_parquet(url, columns=cols)
        d.to_csv(path, index=False)
        return d
    except Exception as e:
        print(f'  ! {os.path.basename(url)} unavailable: {e}')
        return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame(columns=cols)


def _nfl_report_rows(season, week, playing):
    """
    One row per player for this week from the official injury report, plus players on injured reserve (or PUP / NFI)
    from the latest weekly roster. Players on the report with no game status are listed as Active.
    days_old: 0 for a status new this week, else about 7 per straight week with the same status (so long-term
    absences don't read as fresh news).
    """
    rep = _nfl_parquet(NFL_REPORT_URL.format(season=season), f'nfl_injuries_{season}.csv',
                       ['week', 'team', 'gsis_id', 'position', 'full_name', 'report_primary_injury',
                        'report_status', 'practice_primary_injury', 'practice_status'])
    ros = _nfl_parquet(NFL_ROSTER_URL.format(season=season), f'nfl_rosters_{season}.csv',
                       ['week', 'team', 'gsis_id', 'position', 'full_name', 'status', 'status_description_abbr'])
    for d in (rep, ros):
        d['team'] = d['team'].replace({'LAR': 'LA', 'JAC': 'JAX'})
    rep['report_status'] = rep['report_status'].fillna('Active')
    seen = {}                                      # (gsis, status) -> weeks listed
    for w, g in rep[rep.week <= week].groupby('week'):
        for k in zip(g.gsis_id, g.report_status):
            seen.setdefault(k, set()).add(int(w))

    def streak(k, last):
        n = 0
        while last - n - 1 in seen.get(k, ()):
            n += 1
        return n

    # a team's game statuses come out near the end of the week; until then 'no status' says nothing (Dylan, 2026-12-23:
    # Ed Ingram, not practicing, was shown as 'returning')
    final = set(rep[(rep.week == week) & rep.report_status.ne('Active')].team)

    rows, have = [], set()
    rw = int(ros[ros.week <= week + 1].week.max()) if not ros.empty else week
    res = ros[ros.status.eq('RES')]
    on_res = set(res[res.week == rw].gsis_id)          # injured reserve beats the week's report (placed after it)
    for r in rep[(rep.week == week) & rep.team.isin(playing)].itertuples():
        injury = r.report_primary_injury or r.practice_primary_injury or ''
        injury = '' if str(injury).lower().startswith('not injury') or str(injury) == 'nan' else str(injury)
        prac = PRACTICE.get(r.practice_status, '')
        note = '; '.join(x for x in (f'{r.report_status} on the Week {week} report' if r.report_status != 'Active' else
                                     f'on the Week {week} report with no game status', prac) if x)
        status, old = r.report_status, 7 * streak((r.gsis_id, r.report_status), week)
        if r.gsis_id in on_res:
            status, note, old = 'Injured Reserve', f'on injured reserve ({note})', 0 if rw > week else old
        rows.append({'team': r.team, 'name': r.full_name, 'pos': r.position or '', 'status': status,
                     'injury': injury, 'note': note, 'detail': '', 'days_old': old, 'practice': prac,
                     'pending': status == 'Active' and (r.team not in final or prac == PRACTICE['Did Not Participate In Practice'])})
        have.add(r.gsis_id)
    if not ros.empty:
        first = res.groupby('gsis_id').week.min()
        for r in res[(res.week == rw) & res.team.isin(playing) & ~res.gsis_id.isin(have)].itertuples():
            code = str(r.status_description_abbr)
            label = {'R04': 'PUP list', 'R05': 'non-football injury list'}.get(code, 'injured reserve')
            rows.append({'team': r.team, 'name': r.full_name, 'pos': r.position or '', 'status': 'Injured Reserve',
                         'injury': '', 'note': f'on {label}' + (' (designated to return)' if code == 'R48' else ''),
                         'detail': '', 'days_old': 7 * max(0, rw - int(first[r.gsis_id]))})
    return rows


def _nfl_snaps_info(season):
    return _nfl_starters(_nfl_snaps(season))


def card_entries(rows, is_key, is_regular, out_statuses, maybe_statuses, is_returning, unit_of=None, limit=3):
    """
    The game card's injury row for one team, from the official report: key players out or questionable, a
    cluster when 2+ regulars (in one unit, for football) are out, and players returning. Every entry carries
    'missed' (games missed so far; for returning players, the games they missed) and 'team_games' when known.
    """
    def entry(kind, r):
        return {'kind': kind, 'name': r['name'], 'pos': r.get('pos', ''), 'status': r.get('status', ''),
                'missed': r.get('missed'), 'team_games': r.get('team_games')}
    out, used = [], set()
    for r in sorted((r for r in rows if is_key(r) and r['status'] in out_statuses | maybe_statuses),
                    key=lambda r: (r['status'] not in out_statuses, -(r.get('missed') or 0))):
        out.append(entry('out' if r['status'] in out_statuses else 'maybe', r))
        used.add(r['name'])
    groups = {}
    for r in rows:
        if r['name'] not in used and is_regular(r) and r['status'] in out_statuses:
            groups.setdefault(unit_of(r) if unit_of else 'regulars', []).append(r)
    for unit, hits in groups.items():
        if unit and len(hits) >= 2:
            used.update(r['name'] for r in hits)
            out.append({'kind': 'cluster', 'unit': unit, 'players': [entry('out', r) for r in hits]})
    for r in rows:
        if r['name'] not in used and is_returning(r):
            # pending: missed the last game and the team has not said yet whether he plays
            out.append({**entry('waiting', r), 'practice': r.get('practice', '')} if r.get('pending') else entry('returning', r))
    return out[:limit]


def _item(team, tag, text, row, source='ESPN', url=ESPN_NFL_PAGE):
    return {'team': team, 'tag': tag, 'text': _clip(text, 260), 'source': source, 'url': url, 'date': row.get('date', '')}


# ==========================================
# CFB RULES (headlines only)
# ==========================================
def cfb_candidates(week, games, mascots, bowls=False):
    """games: list of (away, home) CFBD names. mascots: school → mascot (for better news searches)."""
    # bowls: opt-outs, the transfer portal and coaching changes too (still one search per team)
    return news_candidates('cfb', week, games, mascots, 'football', bowls=bowls)


def cbb_candidates(day_key, games, mascots, focus):
    """
    College basketball: the same headline scan, for the Power 4 + Big East teams in `focus` only (their
    opponents are mostly small schools with little coverage). day_key (YYYYMMDD) plays the role of
    the week, so a curated file only counts on the day it was written.
    """
    return news_candidates('cbb', day_key, games, mascots, 'basketball', focus)


NBA_INJ_PAGE      = 'https://www.nba.com/players/injury-report'
NBA_STAR_MPG      = 28     # minutes per game that make a player a KEY item on his own
NBA_ROTATION_MPG  = 20     # rotation players: two or more out at once is a CLUSTER
NBA_OUT           = {'Out', 'Doubtful', 'Suspension'}


def nba_candidates(day_key, games, team_names, players):
    """
    games: [(away, home)] ESPN abbreviations. team_names: abbr → full name. players: per-game minutes
    (nba_value_metrics) — the NBA has no snap counts, so minutes per game decide who matters.
    day_key (YYYYMMDD) plays the role of the week.
    """
    abbr_by_name = {v: k for k, v in team_names.items()}
    playing = {t for g in games for t in g}
    mpg, in_last, missed, team_n = {}, set(), {}, {}
    if players is not None and not players.empty:
        p = players.assign(key=[(t, _norm(n)) for t, n in zip(players['team'], players['player'])])
        mpg = p.groupby('key')['minutes'].mean().to_dict()
        p['gid'] = p['game_id'].str[:8].astype(int)          # ids start with the date; one game a day per team
        in_last = set(p.loc[p['gid'] == p.groupby('team')['gid'].transform('max'), 'key'])
        team_games = {t: sorted(g['gid'].unique()) for t, g in p.groupby('team')}
        team_n = {t: len(v) for t, v in team_games.items()}
        played = p[p['minutes'] > 0].groupby('key')['gid'].max()
        missed = {k: sum(1 for x in team_games.get(k[0], []) if x > g) for k, g in played.items()}   # straight games missed
    try:
        import pro_feeds
        feed = pro_feeds.nba_injuries(team_names)
    except Exception as e:
        print(f'  ! NBA injury feed unavailable: {e}')
        feed = []

    now = _now()
    out = {'sport': 'nba', 'week': day_key, 'collected': now.isoformat(timespec='minutes'), 'games': games, 'teams': {}}
    by_team = {abbr_by_name.get(t.get('displayName')): t.get('injuries', []) for t in feed}
    for abbr in sorted(playing):
        rows = []
        for i in by_team.get(abbr, []):
            a = i.get('athlete', {})
            name = a.get('displayName', '')
            try:
                updated = datetime.fromisoformat(i.get('date', '').replace('Z', '+00:00'))
            except ValueError:
                updated = None
            key = (abbr, _norm(name))
            rows.append({'name': name, 'pos': (a.get('position') or {}).get('abbreviation', ''),
                         'status': i.get('status', ''), 'note': _clip(i.get('shortComment'), 220),
                         'days_old': (now - updated).days if updated else 99,
                         'date': updated.strftime('%Y-%m-%d') if updated else '',
                         'mpg': round(mpg.get(key, 0.0), 1), 'missed_last': key in mpg and key not in in_last,
                         'missed': missed.get(key, team_n.get(abbr, 0) if key not in mpg else 0),
                         'team_games': team_n.get(abbr)})
        items, used = [], set()

        # KEY: a star (by minutes) out, doubtful, questionable or day-to-day
        for r in sorted((r for r in rows if r['mpg'] >= NBA_STAR_MPG and r['status'] != 'Active'), key=lambda r: -r['mpg'])[:3]:
            used.add(r['name'])
            items.append(_item(abbr, 'KEY', f"{r['name']} ({r['pos']}, {r['mpg']:.0f} min/game) {r['status'].lower()} — "
                               f"{r['note']}", r, source='balldontlie', url=NBA_INJ_PAGE))
        # CLUSTER: two or more other rotation players out
        hits = [r for r in rows if r['name'] not in used and r['status'] in NBA_OUT and r['mpg'] >= NBA_ROTATION_MPG]
        if len(hits) >= 2:
            used.update(r['name'] for r in hits)
            who = ', '.join(f"{r['name']} ({r['mpg']:.0f} min)" for r in sorted(hits, key=lambda r: -r['mpg']))
            items.append(_item(abbr, 'CLUSTER', f'{len(hits)} rotation players out: {who}',
                               min(hits, key=lambda r: r['days_old']), source='balldontlie', url=NBA_INJ_PAGE))
        # RETURNING: a rotation player who missed the last game and is now day-to-day or probable
        for r in rows:
            if (r['name'] not in used and r['missed_last'] and r['mpg'] >= NBA_ROTATION_MPG and r['days_old'] <= RETURN_DAYS
                    and r['status'] in ('Day-To-Day', 'Questionable', 'Probable')):
                items.append(_item(abbr, 'RETURNING', f"{r['name']} ({r['mpg']:.0f} min/game) trending back — {r['note']}",
                                   r, source='balldontlie', url=NBA_INJ_PAGE))
        # Raw notes for the curation step: rotation players, and anyone out who hasn't played yet this season
        raw = [r for r in rows if r['mpg'] >= 15 or (r['mpg'] == 0 and r['status'] in NBA_OUT)]
        card = card_entries(rows, lambda r: r['mpg'] >= NBA_STAR_MPG, lambda r: r['mpg'] >= NBA_ROTATION_MPG,
                            {'Out', 'Doubtful', 'Suspension'}, {'Questionable', 'Day-To-Day'},
                            lambda r: (r['status'] in ('Probable', 'Available') or (r['status'] in ('Day-To-Day', 'Questionable')
                                       and r['missed_last'])) and (r.get('missed') or 0) >= 1 and r['mpg'] >= NBA_ROTATION_MPG
                            and r['days_old'] <= RETURN_DAYS)
        out['teams'][abbr] = {'name': team_names.get(abbr, abbr), 'items': items, 'rotation_on_report': raw, 'headlines': [],
                              'card': card}
    return out


ESPN_NHL_INJURIES = 'https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries'
ESPN_NHL_PAGE     = 'https://www.espn.com/nhl/injuries'
NHL_KEY_TOI       = 18.0   # skaters averaging this many minutes a night are KEY on their own
NHL_ROTATION_TOI  = 14.0   # two or more regulars at this ice time out at once is a CLUSTER
NHL_OUT           = {'Out', 'Injured Reserve', 'Doubtful', 'Suspension', 'Day-To-Day'}


def nhl_candidates(day_key, games, team_names, toi, goalie_starts, gp=None, team_gp=None):
    """
    games: [(away, home)] ESPN abbreviations. toi: {(abbr, normalized name): minutes per game} for skaters.
    goalie_starts: {(abbr, normalized name): share of the team's starts}. A goalie who has made 40%+ of
    his team's starts is KEY; other goalies are left to the starting-goalie row on the game cards.
    """
    abbr_by_name = {v: k for k, v in team_names.items()}
    playing = {t for g in games for t in g}
    try:
        feed = requests.get(ESPN_NHL_INJURIES, timeout=30).json().get('injuries', [])
    except Exception as e:
        print(f'  ! ESPN NHL injury feed unavailable: {e}')
        feed = []
    now = _now()
    out = {'sport': 'nhl', 'week': day_key, 'collected': now.isoformat(timespec='minutes'), 'games': games, 'teams': {}}
    by_team = {abbr_by_name.get(t.get('displayName')): t.get('injuries', []) for t in feed}
    for abbr in sorted(playing):
        rows = []
        for i in by_team.get(abbr, []):
            a = i.get('athlete', {})
            name = a.get('displayName', '')
            try:
                updated = datetime.fromisoformat(i.get('date', '').replace('Z', '+00:00'))
            except ValueError:
                updated = None
            key = (abbr, _norm(name))
            pos = (a.get('position') or {}).get('abbreviation', '')
            rows.append({'name': name, 'pos': pos, 'status': i.get('status', ''), 'note': _clip(i.get('shortComment'), 220),
                         'days_old': (now - updated).days if updated else 99,
                         'date': updated.strftime('%Y-%m-%d') if updated else '',
                         'toi': round(toi.get(key, 0.0), 1), 'start_share': round(goalie_starts.get(key, 0.0), 2),
                         'missed': (team_gp or {}).get(abbr, 0) - (gp or {}).get(key, 0) if gp and team_gp else None,
                         'team_games': (team_gp or {}).get(abbr), 'season_total': True})
        items, used = [], set()
        for r in rows:            # KEY: a starting goalie, or a top skater by ice time
            if r['status'] not in NHL_OUT:
                continue
            if r['pos'] == 'G' and r['start_share'] >= 0.4:
                used.add(r['name'])
                items.append(_item(abbr, 'KEY', f"G {r['name']} ({r['start_share']:.0%} of starts) {r['status'].lower()} — "
                                   f"{r['note']}", r, url=ESPN_NHL_PAGE))
            elif r['toi'] >= NHL_KEY_TOI:
                used.add(r['name'])
                items.append(_item(abbr, 'KEY', f"{r['pos']} {r['name']} ({r['toi']:.0f} min/game) {r['status'].lower()} — "
                                   f"{r['note']}", r, url=ESPN_NHL_PAGE))
        hits = [r for r in rows if r['name'] not in used and r['status'] in NHL_OUT and r['toi'] >= NHL_ROTATION_TOI]
        if len(hits) >= 2:
            who = ', '.join(f"{r['name']} ({r['toi']:.0f} min)" for r in sorted(hits, key=lambda r: -r['toi']))
            items.append(_item(abbr, 'CLUSTER', f'{len(hits)} regulars out: {who}', min(hits, key=lambda r: r['days_old']),
                               url=ESPN_NHL_PAGE))
        raw = [r for r in rows if r['toi'] >= 12 or r['pos'] == 'G']
        card = card_entries(rows, lambda r: r['toi'] >= NHL_KEY_TOI or (r['pos'] == 'G' and r['start_share'] >= 0.4),
                            lambda r: r['toi'] >= NHL_ROTATION_TOI, {'Out', 'Injured Reserve', 'Suspension'},
                            {'Day-To-Day', 'Doubtful'}, lambda r: False)
        for e in card:                     # NHL: the count is games missed this season, not necessarily in a row
            for x in (e.get('players') or [e]):
                x['season_total'] = True
        out['teams'][abbr] = {'name': team_names.get(abbr, abbr), 'items': items[:3], 'regulars_on_report': raw, 'headlines': [],
                              'card': card}
    return out


def epl_candidates(day_key, games, team_names):
    """
    Premier League: no usable injury feed, so the same headline scan as college sports, searched by club name
    ("Arsenal" Premier League injury) and keyed by ESPN abbreviation. day_key (YYYYMMDD) plays the role of the week.
    """
    playing = sorted({t for g in games for t in g})
    out = {'sport': 'epl', 'week': day_key, 'collected': _now().isoformat(timespec='minutes'), 'games': games, 'teams': {}}
    for abbr in playing:
        name = team_names.get(abbr, abbr)
        news = google_news(f'"{name}" Premier League injury', cache_file='news_cache_epl.json')
        items = [{'team': abbr, 'tag': 'NEWS', 'text': n['title'], 'source': n['source'], 'url': n['url'], 'date': n['date']}
                 for n in news[:2]]
        out['teams'][abbr] = {'name': name, 'items': items, 'headlines': news}
    return out


# Headlines about another sport (or the women's team) that a school-name search drags in
OTHER_SPORT = {
    'basketball': re.compile(
        r"football|quarterback|\bQBs?\b|linebacker|receiver|running back|\bRBs?\b|\bWRs?\b|tight end|cornerback|"
        r"offensive line|defensive (end|line|back|coordinator)|kicker|punter|touchdown|bowl game|\bCFP\b|gridiron|\bNFL\b|"
        r"soccer|volleyball|baseball|softball|hockey|lacrosse|women[’']s|\bWBB\b|\blady |\bWeek \d+\b", re.I),
    'football': re.compile(r"basketball|hoops|\bNBA\b|\bmpg\b|soccer|volleyball|baseball|softball|hockey|lacrosse|"
                           r"women's", re.I),
}
# "Florida" must not match "Florida State", "Texas" not "Texas Tech", and so on
LONGER_NAME = (r"(?!\s+(State|St\.|A&M|Tech|Atlantic|International|Gulf|Southern|Christian|Baptist|Wesleyan|Northern|"
               r"Western|Eastern|Central|Southeastern|Northwestern|\(OH\)|\(FL\)|Rio Grande|Pacific|Mountain)|-Corpus)")

# Names the press uses for a school besides its full name and mascot
SHORT_NAMES = {'North Carolina': ['UNC'], 'Florida State': ['FSU'], 'Pittsburgh': ['Pitt'], 'NC State': ['N.C. State'],
               'Connecticut': ['UConn'], 'Mississippi': ['Ole Miss'], 'Southern California': ['USC'], 'USC': ['Trojans'],
               'Louisiana State': ['LSU'], 'Brigham Young': ['BYU'], 'Texas Christian': ['TCU'], 'Southern Methodist': ['SMU'],
               'Central Florida': ['UCF'], 'Virginia Tech': ['Hokies'], "Saint John's": ["St. John's"],
               "St. John's": ['Red Storm', 'Johnnies'], 'Miami': ['Miami (FL)'], 'Michigan State': ['Spartans']}


def _about(title, team, mascot, sport_word):
    """Keep a headline only if it names this team and isn't about another sport."""
    if sport_word in OTHER_SPORT and OTHER_SPORT[sport_word].search(title):
        return False
    names = [team] + ([mascot] if mascot else []) + SHORT_NAMES.get(team, [])
    return any(re.search(r'(?<![\w&])' + re.escape(n) + LONGER_NAME, title, re.I) for n in names)


HOOPS_SIGNAL = re.compile(r"basketball|hoops|\bmen[’']s\b|\bMBB\b|\bguard\b|\bforward\b|\bcenter\b|\bmpg\b|"
                          r"\bminutes\b|\bpoints per game\b|\bppg\b", re.I)


COMMON_SURNAMES = set('''brown smith johnson williams jones davis miller wilson moore taylor anderson thomas jackson white harris
martin thompson robinson clark lewis walker hall allen young king wright scott green baker adams hill mitchell carter turner
phillips evans edwards collins stewart morris bell cooper reed bailey ward howard james wood brooks price bennett gray watson
hughes washington butler simmons foster bryant russell griffin hayes myers ford graham jenkins perry long ross powell
sanders'''.split())   # a surname this common needs the full player name to count


def hoops_filter(cands, rosters):
    """
    College basketball: a school-name search also returns football news that never says "football" ("Initial
    injury report ahead of hosting Duke"). Keep a headline only if it reads as basketball or names a player on
    the team's roster. rosters: team -> list of {'name': ...}.
    """
    for team, d in cands['teams'].items():
        names = set()
        for p in rosters.get(team) or []:
            full = str(p.get('name') or '').strip()
            if full:
                names.add(full)
                last = full.split()[-1].rstrip('.')
                if len(last) >= 4 and last.lower() not in COMMON_SURNAMES:
                    names.add(last)
        keep = [h for h in d.get('headlines') or []
                if HOOPS_SIGNAL.search(h['title']) or any(re.search(r'\b' + re.escape(n) + r'\b', h['title'], re.I) for n in names)]
        d['headlines'] = keep
        d['items'] = [it for it in d.get('items') or [] if it.get('tag') != 'NEWS'] + [
            {'team': team, 'tag': 'NEWS', 'text': n['title'], 'source': n['source'], 'url': n['url'], 'date': n['date']}
            for n in keep[:2]]
    return cands


def news_candidates(sport, week, games, mascots, sport_word, only=None, bowls=False):
    """Injury headlines per team for the games shown. only = restrict the searches to these teams."""
    playing = sorted({t for g in games for t in g if only is None or t in only})
    out = {'sport': sport, 'week': week, 'collected': _now().isoformat(timespec='minutes'), 'games': games, 'teams': {}}
    for team in playing:
        topic = '(injury OR "opt out" OR "transfer portal" OR "interim coach")' if bowls else 'injury'
        query = f'"{team}" {mascots.get(team, "")} {sport_word} {topic}'.replace('  ', ' ')
        news = [n for n in google_news(query, limit=8, cache_file=f'news_cache_{sport}.json',
                                        also=BOWL_NEWS if bowls else None)
                if _about(n['title'], team, mascots.get(team, ''), sport_word)]
        items = [{'team': team, 'tag': 'NEWS', 'text': n['title'], 'source': n['source'], 'url': n['url'], 'date': n['date']}
                 for n in news[:2]]
        out['teams'][team] = {'name': team, 'items': items, 'headlines': news}
    return out


# ==========================================
# CANDIDATES / CURATED FILES
# ==========================================
def write_candidates(sport, cands):
    if sport == 'nba':          # this file goes on the public data branch: our items only, not the feed's rows (licensed)
        cands = {**cands, 'teams': {t: {'name': d['name'], 'items': d['items']} for t, d in cands['teams'].items()}}
    with open(f'injury_candidates_{sport}.json', 'w', encoding='utf-8') as f:
        json.dump(cands, f, indent=1, ensure_ascii=False)


def load_wire(sport, week, cands):
    """
    Items to show: the curated file if it's for this week and under CURATED_MAX_AGE_H hours old,
    otherwise the rule-based candidates. Returns dict(items_by_team, movers, mode, as_of).
    """
    path = f'injury_wire_{sport}.json'
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                cur = json.load(f)
            gen = datetime.fromisoformat(cur['generated'])
            if gen.tzinfo is None:
                gen = gen.astimezone()
            if int(cur.get('week', -1)) == int(week) and _now() - gen < timedelta(hours=CURATED_MAX_AGE_H):
                return {'items': cur.get('teams', {}), 'movers': cur.get('movers', []), 'mode': 'curated',
                        'as_of': gen.astimezone().strftime('%b %d, %I:%M %p').replace(' 0', ' ')}
        except Exception as e:
            print(f'  ! curated injury file unreadable, using rules: {e}')

    items = {t: d['items'] for t, d in cands.get('teams', {}).items() if d['items']}
    ranked = sorted((i for its in items.values() for i in its if i['tag'] != 'NEWS'),
                    key=lambda i: (TAG_ORDER.get(i['tag'], 9), -int(i['date'].replace('-', '')) if i.get('date') else 0))
    return {'items': items, 'movers': ranked[:5], 'mode': 'rules',
            'as_of': datetime.now().strftime('%b %d, %I:%M %p').replace(' 0', ' ')}
