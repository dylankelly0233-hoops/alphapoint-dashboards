"""
nfl_dashboard.py
AlphaPoint Sports — NFL Power & Value Dashboard
Dylan Kelly

One HTML dashboard (opens automatically) with three tabs:
  1. Power Ratings  — our own NFL model (nfl_model.py), 0 = average NFL team
  2. Value Metrics  — W − xW screener from nfl_value_metrics.py
  3. Week Schedule  — this week's games, projected line (with home field),
                      BUY / SELL tags from the value metrics

Rating math
  Since 2026-11-24 (Dylan: launch with only data we may republish) the rating is our own model, nfl_model.py:
  points vs an average team on a neutral field, so a rating gap = projected neutral-site margin, plus the
  calibrated home edge. It replaced the nfelo + Sagarin blend (nfelo: all rights reserved; Sagarin: terms
  unverified). Backtest, 549 games 2024-26: nfelo 9.68 average miss, this model 9.87, the close 9.54.
  The old fetchers (fetch_nfelo, fetch_sagarin, build_power_ratings) are kept but no longer called.

Data
  nflverse     schedules, spreads, play-by-play, injury reports (free, CC BY 4.0)
"""

import html
import os
import re
from datetime import datetime

import numpy as np
import pandas as pd
import requests

import dashboard_theme as theme
import finals
from game_pages import ROUNDS
import extras as ex
import valuation as val
import futures as fut
import totals as tot
import totals_card as tcard
import nfl_totals
import ra_summary
import systems as sy
import gap_research as gr
import nfl_model as nflm
import nfl_playoffs
import nfl_model_fetch as nmf
import featured as fx
import matchups as mu
import weather as wx
import injury_wire as wire
import markets as mk
import odds_api as oa
import nfl_value_metrics as vm

# ==========================================
# 1. CONFIGURATION
# ==========================================
SEASON          = vm.SEASON
WEEK            = None          # None = next week with games still to play; set an int to override
CACHE_HOURS     = 6
HTML_OUTPUT     = 'nfl_dashboard.html'         # full page, opened locally
SHARE_OUTPUT    = 'nfl_dashboard_share.html'   # same page as a fragment, for publishing as a shared link

NFELO_URL       = 'https://www.nfeloapp.com/nfl-power-ratings/'
SAGARIN_URL     = 'http://sagarin.com/sports/nflsend.htm'
NFELO_CACHE     = f'nfl_nfelo_{SEASON}.html'
SAGARIN_CACHE   = f'nfl_sagarin_{SEASON}.html'
META_CACHE      = 'nfl_team_meta.csv'         # ESPN logo paths and team colors (nflverse team table)

MODEL_LABEL     = 'AlphaPoint model'
SOURCE_WEIGHTS  = {'model': 1.0}               # one source since 2026-11-24 (was nfelo 0.65 / Sagarin 0.35)

# Home-field advantage added to the home team's projected margin (0 at neutral sites).
# NFL home field has fallen from the old 3 points to roughly 1.5–2 since 2020; markets
# and nfelo's own HFA model sit near the middle of that range.
HFA_POINTS      = 1.7
HFA_POINTS, SOURCE_WEIGHTS = ex.calibrated('nfl', HFA_POINTS, SOURCE_WEIGHTS)   # weekly tuning (calibrate.py)
SCALE = 1.0     # the model's ratings are already fit to game margins (the weekly-tuned stretch was for the old blend)

# nfelo abbreviation → nflverse abbreviation (anything not listed is used as-is)
NFELO_ALIASES   = {'LAR': 'LA', 'WSH': 'WAS', 'JAC': 'JAX', 'OAK': 'LV', 'SD': 'LAC', 'STL': 'LA'}
# Sagarin team name → nflverse full name (anything not listed matches as-is)
SAGARIN_ALIASES = {'Washington Redskins': 'Washington Commanders', 'Washington Football Team': 'Washington Commanders'}

DIVISIONS = {
    'AFC East':  ['BUF', 'MIA', 'NE', 'NYJ'],
    'AFC North': ['BAL', 'CIN', 'CLE', 'PIT'],
    'AFC South': ['HOU', 'IND', 'JAX', 'TEN'],
    'AFC West':  ['DEN', 'KC', 'LAC', 'LV'],
    'NFC East':  ['DAL', 'NYG', 'PHI', 'WAS'],
    'NFC North': ['CHI', 'DET', 'GB', 'MIN'],
    'NFC South': ['ATL', 'CAR', 'NO', 'TB'],
    'NFC West':  ['ARI', 'LA', 'SEA', 'SF'],
}
TEAM_DIVISION = {t: d for d, teams in DIVISIONS.items() for t in teams}

# Teaser tags, from Dylan's NFL teaser study (2-team, 6-point teasers priced at −110). Underdogs of
# +1.5 to +3 teased through 3 and 7 won ~77% of legs out of sample (2015–25) when the game total was
# 46 or lower or it was a division game; +1.5 / +2.5 dogs with a total of 46 or lower were the strongest
# (~78.5%, only ~10–18 legs a year). Favorites, recent form (EPA) and rest/timing filters didn't help.
TEASER_DOG_RANGE = (1.5, 3.0)
TEASER_MAX_LINES = (1.5, 2.5)
TEASER_TOTAL_MAX = 46
TEASER_POINTS    = 6

# Matchup categories and style dimensions (matchups.py), from nfl_value_metrics.load_unit_stats().
MU_CATS = [
    mu.Cat('run', 'Run game', 'off_run', 'def_run', 'run game', 'run defense', note='How well running plays work'),
    mu.Cat('pass', 'Passing', 'off_pass', 'def_pass', 'passing game', 'pass defense', note='How well passing plays work'),
    mu.Cat('protect', 'Protecting the quarterback', 'off_sack', 'def_sack', 'pass protection', 'pass rush', higher_is_better=False, note='Avoiding sacks, or getting them'),
    mu.Cat('explosive', 'Big plays', 'off_expl', 'def_expl', 'big-play offense', 'big-play defense', note='How often long gains happen'),
]
MU_STYLES = [
    mu.Style('run_rate', 'run_rate', 'run-heavy offenses', 'pass-heavy offenses', 'off'),
    mu.Style('run_def', 'def_run', 'top-third run defenses', 'bottom-third run defenses', 'def', higher_is_more=False),
    mu.Style('pass_def', 'def_pass', 'top-third pass defenses', 'bottom-third pass defenses', 'def', higher_is_more=False),
    mu.Style('pass_rush', 'def_sack', 'top-third pass rushes', 'bottom-third pass rushes', 'def'),
]


# ==========================================
# 2. RATINGS SOURCES
# ==========================================
def _cell_text(s):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', s)).split())


def fetch_nfelo():
    """
    nfelo power ratings table. Returns DataFrame: abbr, nfelo (Elo), value (points vs avg).
    """
    if vm.cache_stale(NFELO_CACHE, CACHE_HOURS):
        try:
            r = requests.get(NFELO_URL, timeout=30)
            r.raise_for_status()
            with open(NFELO_CACHE, 'w', encoding='utf-8') as f:
                f.write(r.text)
        except Exception as e:
            print(f'  ! nfelo fetch failed: {e}')
            if not os.path.exists(NFELO_CACHE):
                return pd.DataFrame()
            print('    Using last cached copy.')

    with open(NFELO_CACHE, encoding='utf-8') as f:
        page = f.read()

    rows = []
    for tab in re.findall(r'<table.*?</table>', page, re.S):
        for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', tab, re.S):
            cells = [_cell_text(c) for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', tr, re.S)]
            if len(cells) < 5 or not cells[0].isdigit():
                continue
            # Team cell looks like "Bills BUF 5-1"
            m = re.search(r'\b([A-Z]{2,3})\s+\d+-\d+(?:-\d+)?$', cells[1])
            if not m:
                continue
            try:
                rows.append({'abbr': NFELO_ALIASES.get(m.group(1), m.group(1)),
                             'nfelo': float(cells[2]), 'value': float(cells[4].replace('+', ''))})
            except ValueError:
                continue
        if len(rows) >= 32:
            break
    return pd.DataFrame(rows).drop_duplicates('abbr')


def fetch_sagarin():
    """
    Sagarin NFL ratings (the overall rating, first number after "=").
    Returns (DataFrame name/abbr/rating, as_of). Page cached CACHE_HOURS in SAGARIN_CACHE.
    """
    if vm.cache_stale(SAGARIN_CACHE, CACHE_HOURS):
        try:
            r = requests.get(SAGARIN_URL, timeout=30)
            r.raise_for_status()
            with open(SAGARIN_CACHE, 'w', encoding='utf-8') as f:
                f.write(r.text)
        except Exception as e:
            print(f'  ! Sagarin fetch failed: {e}')
            if not os.path.exists(SAGARIN_CACHE):
                return pd.DataFrame(), None
            print('    Using last cached copy.')

    with open(SAGARIN_CACHE, encoding='utf-8', errors='ignore') as f:
        text = html.unescape(re.sub(r'<[^>]+>', '', f.read()))
    m = re.search(r'ratings through games of (.+)', text)
    as_of = m.group(1).strip() if m else None

    by_name = {name.upper(): abbr for abbr, name in vm.NFL_TEAMS.items()}
    rows, seen = [], set()
    for line in text.splitlines():
        m = re.match(r'^\s*\d+\s+([A-Za-z0-9 .]+?)\s+=\s+(-?[\d.]+)\s+\d+\s+\d+', line)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        name = SAGARIN_ALIASES.get(m.group(1), m.group(1))
        rows.append({'name': m.group(1), 'abbr': by_name.get(name.upper()), 'rating': float(m.group(2))})
    return pd.DataFrame(rows), as_of


# ==========================================
# 3. COMPOSITE POWER RATING
# ==========================================
def build_own_ratings(ratings):
    """Our model's ratings (points vs an average team, neutral field) as the power table. One row per team."""
    df = pd.DataFrame({'abbr': list(vm.NFL_TEAMS)})
    df['model'] = df['abbr'].map(ratings)
    df['composite'] = df['model']
    df['rank'] = df['composite'].rank(ascending=False, method='min')
    df['team'] = df['abbr'].map(vm.full_name)
    df['division'] = df['abbr'].map(TEAM_DIVISION).fillna('')
    v = df['model'].dropna()
    return df, {'target_sd': float(v.std()) if len(v) else 1.0, 'stats': {}, 'unmatched': {}}


def build_power_ratings(nfelo, sagarin):     # the old nfelo + Sagarin blend, unused since 2026-11-24
    """Center both sources on the league average, match their SDs, blend. One row per team."""
    df = pd.DataFrame({'abbr': list(vm.NFL_TEAMS)})
    sources, unmatched = {}, {}

    if not nfelo.empty:
        unmatched['nfelo'] = sorted(set(nfelo['abbr']) - set(vm.NFL_TEAMS))
        sources['nfelo'] = dict(zip(nfelo['abbr'], nfelo['value']))
    if not sagarin.empty:
        unmatched['Sagarin'] = sorted(sagarin.loc[sagarin['abbr'].isna(), 'name'])
        ok = sagarin[sagarin['abbr'].notna()]
        sources['sagarin'] = dict(zip(ok['abbr'], ok['rating']))

    sources = {s: {t: v for t, v in vals.items() if t in vm.NFL_TEAMS} for s, vals in sources.items()}
    stats = {s: (np.mean(list(v.values())), np.std(list(v.values()))) for s, v in sources.items() if v}
    target_sd = np.mean([sd for _, sd in stats.values()]) if stats else 1.0

    for src in SOURCE_WEIGHTS:
        if src in stats:
            mean, sd = stats[src]
            df[src] = df['abbr'].map(lambda t: (sources[src][t] - mean) * target_sd / sd
                                     if t in sources[src] else np.nan)
        else:
            df[src] = np.nan

    w = pd.DataFrame({s: df[s].notna() * wt for s, wt in SOURCE_WEIGHTS.items()})
    num = sum(df[s].fillna(0) * wt for s, wt in SOURCE_WEIGHTS.items())
    df['composite'] = num / w.sum(axis=1).replace(0, np.nan)
    df['rank'] = df['composite'].rank(ascending=False, method='min')
    df['team'] = df['abbr'].map(vm.full_name)
    df['division'] = df['abbr'].map(TEAM_DIVISION).fillna('')

    scale_info = {'target_sd': target_sd, 'stats': stats,
                  'unmatched': {k: v for k, v in unmatched.items() if v}}
    return df, scale_info


# ==========================================
# 4. VALUE METRICS (reuses nfl_value_metrics.py)
# ==========================================
def run_value_metrics():
    sched = vm.load_schedules()
    if sched.empty:
        return pd.DataFrame()
    stats = vm.load_and_aggregate_pbp()
    master = vm.build_master(sched, stats)
    metrics, _ = vm.compute_metrics(master)
    return metrics


def value_signal(c):
    """(label, css class) from the composite W − xW."""
    if c is None or pd.isna(c):
        return '', ''
    if c < -vm.STRONG_DIFF:     return '▲▲ BUY', 'buy strong'
    if c < -vm.SPOTLIGHT_DIFF:  return '▲ BUY', 'buy'
    if c > vm.STRONG_DIFF:      return '▼▼ SELL', 'sell strong'
    if c > vm.SPOTLIGHT_DIFF:   return '▼ SELL', 'sell'
    return '', ''


# ==========================================
# 5. WEEK SCHEDULE
# ==========================================
def current_week(full):
    """First week with a game on or after today (so Tuesday flips to the new week)."""
    today = datetime.now().strftime('%Y-%m-%d')
    upcoming = full[full['gameday'].astype(str) >= today]
    if not upcoming.empty:
        return int(upcoming['week'].min())
    return int(full['week'].max())


def week_name(wk):
    """'Week 18', or the round's name in the playoffs."""
    return ROUNDS.get(int(wk), f'Week {int(wk)}')


# Rest (nfl_rest_test.py, 2026-11-24: passed its pre-set walk-forward rule): +REST_PTS per day the home team has
# rested more than the away team (capped at +-7 days; a bye is about +7). Our model ignored rest; the market doesn't.
REST_PTS = 0.168


def _rest(g):
    h, a = getattr(g, 'home_rest', np.nan), getattr(g, 'away_rest', np.nan)
    return 0.0 if pd.isna(h) or pd.isna(a) else REST_PTS * float(np.clip(h - a, -7, 7))


def qb_row(qb, away, home):
    """Game-card line: who starts at QB for each team and, for a backup, our proposed adjustment (not in our line since
    Dylan, 2026-11-30; the Research Assistant's numbers count it like any other absence)."""
    parts = []
    for t in (away, home):
        q = qb.get(t) or {}
        name, team = q.get('name'), vm.full_name(t).split()[-1]      # nickname, as on the cards
        adj = f"a change like this is worth about {abs(q.get('points', -2.5)):g} points, and our line " + (
            'already reflects part of it' if q.get('why') != 'wire' and (q.get('starts') or 0) >= 2 else 'does not include it')
        if q.get('wire') == 'new_starter':
            txt = (f"{team}: a new starter this week ({name or 'the previous starter'} started last "
                   f"game{'; ' + adj if q.get('backup') else ''})")
        elif not name:
            txt = f'{team}: starter not known yet'
        else:
            txt = f'{team}: {name}'
        if q.get('wire') == 'new_starter':
            pass
        elif q.get('backup'):
            reg = q.get('regular')
            n = q.get('streak') or 1           # not 'backup': the notes call a settled fill-in the starter (Dylan's card, 2026-12-06)
            txt += (f" ({'started last game' if n == 1 else f'{n} straight starts'}"
                    + (f'; {reg} started more of the last 8 games' if reg and reg != name else '') + f'; {adj})')
        elif q.get('wire') == 'uncertain':
            txt += ' (not certain to start)'
        elif q.get('wire') == 'returning':
            txt += ' (the regular starter is coming back)'
        parts.append(theme.esc(txt))
    return f'<div class="lmove qbrow">{theme.k("QB")}{" · ".join(parts)}</div>'


def build_schedule(full, week, power, metrics):
    done = full[full['result'].notna()]
    finals.save('nfl', zip(done['game_id'], done['away_team'], done['home_team'], done['away_score'], done['home_score']))
    games = full[full['week'] == week].copy()
    rating = dict(zip(power['abbr'], power['composite']))
    comp = dict(zip(metrics['Abbr'], metrics['Composite'])) if not metrics.empty else {}

    rows = []
    for g in games.itertuples():
        h_r, a_r = rating.get(g.home_team, np.nan), rating.get(g.away_team, np.nan)
        kick = None
        if isinstance(g.gameday, str) and isinstance(g.gametime, str):
            kick = datetime.strptime(f'{g.gameday} {g.gametime}', '%Y-%m-%d %H:%M')  # nflverse times are ET
        done = pd.notna(g.result)
        rows.append({
            'game_id': g.game_id, 'kick': kick, 'home': g.home_team, 'away': g.away_team,
            'neutral': bool(getattr(g, 'neutral', 0)),
            'home_rating': h_r, 'away_rating': a_r,
            'margin': SCALE * (h_r - a_r) + (0.0 if getattr(g, 'neutral', 0) else HFA_POINTS) + _rest(g),   # incl. HFA, rest
            'rest': _rest(g),
            'market': g.spread_line,                                       # positive = home favored
            'total': getattr(g, 'total_line', np.nan), 'div': getattr(g, 'div_game', 0) == 1,
            'hr': getattr(g, 'home_rest', np.nan), 'ar': getattr(g, 'away_rest', np.nan),
            'home_value': comp.get(g.home_team), 'away_value': comp.get(g.away_team),
            'score': f'{int(g.away_score)}-{int(g.home_score)}' if done else '',
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values('kick', na_position='last').reset_index(drop=True)
    return df


# ==========================================
# 6. HTML
# ==========================================
def fetch_team_meta():
    """abbr → (ESPN logo path, primary color) from nflverse's team table."""
    df = pd.read_csv(META_CACHE) if not vm.cache_stale(META_CACHE, 24 * 7) else None
    if df is None or 'team_color2' not in df:
        try:
            df = pd.read_csv('https://github.com/nflverse/nflverse-data/releases/download/teams/teams_colors_logos.csv'
                             )[['team_abbr', 'team_color', 'team_color2', 'team_logo_espn']]
            df.to_csv(META_CACHE, index=False)
        except Exception as e:
            print(f'  ! Team logos/colors unavailable: {e}')
            return {}
    meta = {}
    for r in df.itertuples():
        if r.team_abbr in vm.NFL_TEAMS:
            path = re.sub(r'^https?://a\.espncdn\.com', '', str(r.team_logo_espn))
            meta[r.team_abbr] = (path, r.team_color if isinstance(r.team_color, str) else '',
                                 r.team_color2 if isinstance(r.team_color2, str) else '')
    return meta


def _logo(abbr, meta):
    m = meta.get(abbr)
    return theme.team_badge(f'nfl_{abbr}', abbr, m[1], m[2]) if m else None


def _line_text(team_fav, pts):
    return 'PICK' if pts < 0.25 else f'{theme.esc(team_fav)} −{theme.spread_num(pts)}'


def teaser_tag(r):
    """(tag html, (label, team it favors)) when this game's underdog fits the teaser rules, else ('', '')."""
    if r.score or pd.isna(r.market):
        return '', ''
    pts = abs(r.market)
    if not TEASER_DOG_RANGE[0] <= pts <= TEASER_DOG_RANGE[1]:
        return '', ''
    dog = vm.full_name(r.away if r.market > 0 else r.home).split()[-1]
    low = not pd.isna(r.total) and r.total <= TEASER_TOTAL_MAX
    label = f'{dog} +{theme.spread_num(pts)} → +{theme.spread_num(pts + TEASER_POINTS)}'
    if pts in TEASER_MAX_LINES and low:
        return (ex.tag(f'Teaser ★ {label}', 'teaser max',
                       f'Max-edge teaser leg: +1.5 / +2.5 underdog, total {r.total:g} (≤{TEASER_TOTAL_MAX}). '
                       f'~78.5% of legs won out of sample; full sample is lower. Needs −110 pricing.'), (f'Teaser ★ {label}', dog))
    if low or r.div:
        why = f'total {r.total:g}' if low else 'division game'
        return (ex.tag(f'Teaser {label}', 'teaser',
                       f'Core teaser leg: underdog +1.5 to +3, {why}. ~77% of legs won out of sample; '
                       f'pair with another qualifying dog, never a favorite. Needs −110 pricing.'), (f'Teaser {label}', dog))
    return '', ''


def team_log(full, abbr):
    """Completed games for one team, oldest first, with the closing spread and ATS result."""
    games = full[full['result'].notna() & ((full['home_team'] == abbr) | (full['away_team'] == abbr))]
    out = []
    for g in games.sort_values('gameday').itertuples():
        home = g.home_team == abbr
        pts, opp_pts = (g.home_score, g.away_score) if home else (g.away_score, g.home_score)
        line = -g.spread_line if home else g.spread_line       # spread_line = home margin the market expected
        where = 'n' if getattr(g, 'neutral', 0) else 'vs' if home else '@'
        out.append(ex.log_row(g.gameday, vm.full_name(g.away_team if home else g.home_team).split()[-1],
                              where, pts, opp_pts, line))
    return out


def generate_html(power, vals, sched, week, info):
    meta = fetch_team_meta()
    top8 = set(power.loc[power['rank'] <= 8, 'abbr'])         # featured games: both teams in our top quarter
    sd = float(power['composite'].std())
    s = info['scale']
    wk_label = week_name(week)
    spot, strong, mild = vm.SPOTLIGHT_DIFF, vm.STRONG_DIFF, vm.MILD_DIFF
    div_opts = [('AFC', 'AFC'), ('NFC', 'NFC')] + [(d, d) for d in DIVISIONS]

    # --- Power tab ---
    ranked = power.sort_values('composite', ascending=False, na_position='last')
    rows = ''
    for i, r in enumerate(ranked.itertuples(), 1):
        rows += (f'<tr data-group="{theme.esc(r.division)}"><td class="rank">{i}</td>'
                 f'<td class="l">{theme.team_cell(r.team, _logo(r.abbr, meta), r.division, r.abbr)}</td>'
                 f'<td class="muted">{r.record}</td>'
                 f'<td data-v="{r.composite}">{theme.rating_chip(r.composite, sd)}</td>'
                 f'<td data-v="{"" if pd.isna(r.value) else r.value}">{theme.signal_pill(r.value, spot, strong)}</td></tr>')

    nick = lambda full: full.split()[-1]   # summary cards use nicknames ("Bills") so they fit
    top5 = [(nick(r.team), _logo(r.abbr, meta), theme.rating_chip(r.composite, sd), r.division)
            for r in ranked.head(5).itertuples()]
    flagged = vals.dropna(subset=['Composite']) if not vals.empty else vals
    def flag_items(sub):
        return [(nick(r.Team), _logo(r.Abbr, meta), theme.signal_pill(r.Composite, spot, strong),
                 f'{r.record} · {r.Composite:+.2f}') for r in sub.head(5).itertuples()]
    buys = flag_items(flagged[flagged['Composite'] < -spot].sort_values('Composite')) if not flagged.empty else []
    sells = flag_items(flagged[flagged['Composite'] > spot].sort_values('Composite', ascending=False)) if not flagged.empty else []

    hist = info['history']
    moved, base = ex.movers(hist, power['abbr'])
    movers_html = ex.movers_card(moved, base, lambda ab: (nick(vm.full_name(ab)), _logo(ab, meta), TEAM_DIVISION.get(ab, '')),
                                 ex.tracking_since(hist))

    stats_txt = '; '.join(f'{n} mean {m:.2f}, SD {d:.2f}' for n, (m, d) in s['stats'].items())
    unmatched = '; '.join(f'{k}: {", ".join(v)}' for k, v in s['unmatched'].items()) or 'none'
    power_html = (
        ex.freshness_bar(info['freshness'])
        + f'<div class="grid3">{theme.summary_card("Top 5 power ratings", top5)}{movers_html}'
        f'{theme.summary_card("Unluckiest teams", buys, "Record · wins under expectation (W − xW).")}'
        f'{theme.summary_card("Luckiest teams", sells, "Record · wins over expectation (W − xW).")}</div>'
        f'<div class="sechead"><h2>Power ratings</h2>'
        f'{theme.filter_bar("power-div", "power-table", "Division", div_opts, "Click a column to sort")}</div>'
        + theme.table('power-table', [('#', ''), ('Team', 'l'), ('Record', ''), ('Rating', ''),
                                      ('Luck', '')], rows)
        + theme.method_note(
            f'<b>Rating</b> is points above or below an average NFL team (0.0); the gap between two teams is the projected '
            f'margin at a neutral site, before home field. It is AlphaPoint\'s own model, built from this season\'s '
            f'play-by-play and results (nflverse): opponent-adjusted team stats weighted toward recent games, starting from '
            f'last season and fading that start out. A backup quarterback is not in the rating: the cards show our proposed '
            f'adjustment for him separately. '
            f'<b>Biggest movers</b> compares today\'s '
            f'rating with the one saved about a week earlier. Click any team for its page.'))

    # --- Value tab ---
    rows = ''
    if not vals.empty:
        for r in vals.sort_values('Composite', na_position='last').itertuples():
            to = r.TO_Margin
            to_cls = 'num pos' if to <= -5 else 'num neg' if to >= 5 else 'num'   # big +margin = lucky = sell side
            rows += (f'<tr data-group="{theme.esc(r.division)}">'
                     f'<td class="l">{theme.team_cell(r.Team, _logo(r.Abbr, meta), r.division, r.Abbr)}</td>'
                     f'<td class="muted">{r.G}</td><td>{theme.esc(r.record)}</td>'
                     f'{theme.num_td(r.EPA_xW, "{:.1f}", "muted")}{theme.diff_td(r.EPA_Diff, mild)}'
                     f'{theme.num_td(r.SR_xW, "{:.1f}", "muted")}{theme.diff_td(r.SR_Diff, mild)}'
                     f'{theme.num_td(r.Veg_xW, "{:.1f}", "muted")}{theme.diff_td(r.Veg_Diff, mild)}'
                     f'{theme.num_td(to, "{:+.0f}", to_cls)}'
                     f'{theme.diff_td(r.Composite, mild)}'
                     f'<td>{theme.signal_pill(r.Composite, spot, strong)}</td></tr>')
    value_html = (
        f'<div class="sechead"><h2>Wins over expectation</h2>'
        f'{theme.filter_bar("value-div", "value-table", "Division", div_opts, "Negative = unlucky")}</div>'
        + theme.table('value-table', [('Team', 'l'), ('G', 'opt'), ('Record', ''), ('EPA xW', 'opt'), ('EPA W−xW', ''),
                                      ('SR xW', 'opt'), ('SR W−xW', 'opt'), ('Vegas xW', 'opt'), ('Vegas W−xW', 'opt'),
                                      ('TO Margin', 'opt'), ('Composite', ''), ('Luck', '')], rows)
        + theme.method_note(
            f'<b>W − xW</b> = actual wins minus expected wins. Expected wins come from each game\'s net EPA per play gap '
            f'and success-rate gap (calibrated win-probability curves with a home-field term, dropped at neutral sites) '
            f'and from the closing spread. Ties count as half a win. <b>TO Margin</b> = takeaways − giveaways; turnovers '
            f'are about half luck, so a large margin is its own regression flag (red = likely to fall back, green = likely '
            f'to improve). It is not part of the composite. <b>Unlucky</b> when the composite is below −{spot:.1f} (solid below '
            f'−{strong:.1f}); <b>Lucky</b> above +{spot:.1f} (solid above +{strong:.1f}).'))

    # --- Games tab: this week and next week, behind a switch ---
    rating = dict(zip(power['abbr'], power['composite']))
    by_src = {r.abbr: {MODEL_LABEL: r.model} for r in power.itertuples()}   # one source: no agreement-based confidence
    log_src = lambda t: by_src.get(t, {})
    sig = lambda v: 'BUY' if v is not None and v == v and v < -spot else 'SELL' if v is not None and v == v and v > spot else ''
    spots, panels, features, plog, gaps = [], {}, [], [], []

    def game_html(r):
        """One game card (and its best-spots entry and matchup panel)."""
        home, away = vm.full_name(r.home), vm.full_name(r.away)
        pm = theme.round_half(r.margin)   # projected home margin, rounded to a half point like a posted spread
        proj = '—' if pd.isna(pm) else _line_text(home if pm >= 0 else away, abs(pm))
        mkt = ('Not posted yet' if not r.score else '—') if pd.isna(r.market) else _line_text(home if r.market >= 0 else away, abs(r.market))
        side = lambda ab, nm, v: {'name': nm, 'logo': _logo(ab, meta), 'rating': rating.get(ab), 'sd': sd, 'key': ab,
                                  'signal': theme.signal_pill(v, spot, strong), 'color': meta.get(ab, ('', ''))[1],
                                  'short': nick(nm)}
        tag_html, tag_label = teaser_tag(r)
        held = {nick(vm.full_name(t)): d for t, d in (info.get('held') or {}).items() if t in (r.home, r.away)} if not r.score else {}
        if held:                                     # a team's latest game isn't in the play-by-play yet: no strategies
            tag_label = ''
        sysl = [] if held else sy.nfl(r, info.get('total_top10'), lambda t: nick(vm.full_name(t)),      # proven betting systems
                      wx=info['weather'].get(str(r.game_id)), roof=wx.NFL_STADIUMS.get(r.home, (0, 0, ''))[2])
        sysl += [] if held else sy.nfl_track(info.get('sr') or {}, r.market, r.home, r.away, bool(r.score), lambda t: nick(vm.full_name(t)),
                             postseason=str(getattr(r, 'game_type', 'REG')) not in ('REG', 'nan'))   # tracking only
        extra = []
        if tag_label:
            star = '★' in tag_label[0]
            extra.append({'action': 'Tease', 'what': tag_label[0].replace('Teaser ', '').replace('★ ', ''),
                          'name': sy.NAMES['teaser'] + (' ★' if star else ''), 'bench': 'teaser',
                          'why': ('+1.5 / +2.5 underdog with a low total' if star else
                                  f'underdog +1.5 to +3, {"total " + format(r.total, "g") if not pd.isna(r.total) and r.total <= TEASER_TOTAL_MAX else "division game"}')
                                 + ' · two-team teaser at −110 or better', 'tracking': False,
                          'title': 'Six-point two-team teaser leg; about 77% of legs won out of sample. Needs −110 pricing.'})
        t_ours = info['total_fn'](r.home, r.away, r.neutral) if info.get('total_fn') else np.nan
        t_open = ex.first_total('nfl', r.game_id, r.total)
        if not held:                                 # tracking only (2026-12-21): both measured from the opener
            sysl += sy.nfl_double(info.get('sr') or {}, r.margin, info['opened'].get(str(r.game_id)), r.market, r.home, r.away, bool(r.score),
                                  lambda t: nick(vm.full_name(t)), postseason=str(getattr(r, 'game_type', 'REG')) not in ('REG', 'nan'))
            sysl += sy.nfl_total_gap(t_ours, t_open, r.total, bool(r.score))
        if not r.score:
            qbs = info.get('qb') or {}
            tcard.remember('nfl', r.game_id, info.get('total_fn'), r.home, r.away, nick(home), nick(away), r.neutral, r.total,
                           ex.first_total('nfl', r.game_id, r.total), info.get('pace'), info['weather'].get(str(r.game_id)),
                           None if r.neutral or r.home not in wx.NFL_STADIUMS else wx.NFL_STADIUMS[r.home][2],
                           [nick(vm.full_name(t)) for t in (r.away, r.home) if (qbs.get(t) or {}).get('backup') and not ra_summary.settled(qbs[t])])
        # news hold (QB change / news explains the gap): strategies greyed, no lean, off Best spots
        nh = None if r.score else gr.lean_hold('nfl', r.game_id, r.home, r.away, nick(vm.full_name(r.home)),
                                               nick(vm.full_name(r.away)), (info['wire'] or {}).get('items'))
        # the Best spots entry first, so the card's Strategies row can carry its Fair Line Value line too
        sp = ex.spot('NFL', 'nfl.html#sched', r.kick, nick(away), nick(home), r.margin, r.market,
                             [tag_label] if tag_label else [],
                             [(nick(away), sig(r.away_value)), (nick(home), sig(r.home_value))],
                             info['opened'].get(str(r.game_id)), key='nfl', total=(t_ours, r.total), gid=r.game_id,
                             systems=sysl,
                             feat={'key': 'nfl', 'home_key': r.home, 'away_key': r.away, 'held': bool(held),
                                   'marquee': ('Top-8 matchup' if r.home in top8 and r.away in top8 else None),
                                   'tv': fx.nfl_slot(r.kick, r.neutral)}, hold=nh)
        if not held:
            extra += sy.flv_items('nfl', (sp or {}).get('priced'), (sp or {}).get('flags'))
        tag_html = ''
        # Pop-up card (Dylan, 2026-11-30): Full details in this order: Research Assistant, QB and what would move the
        # line, sharp market and line, then the rest. The card front shows the blurb plus QB (backup), line and Pinnacle.
        line_html = ex.line_move(info['opened'].get(str(r.game_id)), r.market, pm, nick(home), nick(away), 'First seen')
        strat_html = sy.hold_row(held, theme.esc, theme.k) if held else sy.tag_html(sysl, theme.esc, extra, k=theme.k, ctx={
            'opened': info['opened'].get(str(r.game_id)), 'market': r.market,
            'open_total': ex.first_total('nfl', r.game_id, r.total), 'total': r.total}, hold=nh)
        conf_html = ex.rating_confidence(by_src.get(r.home, {}), by_src.get(r.away, {}), 0.0 if r.neutral else HFA_POINTS)
        qb_html = wx_html = inj_html = odds_html = ''
        if not r.score:
            qb_html = qb_row(info.get('qb') or {}, r.away, r.home)
        if not r.score and not r.neutral and r.home in wx.NFL_STADIUMS:
            wx_html = wx.weather_row(info['weather'].get(str(r.game_id)), wx.NFL_STADIUMS[r.home][2])
        if not r.score:
            inj_html = ex.injury_card_row(info.get('inj_cards'), r.away, r.home, lambda t: nick(vm.full_name(t)), sport='nfl')
            if oa.SHOW_BEST:
                odds_html = oa.card_row(info['odds'].get(frozenset((r.home, r.away))), r.home, r.away,
                                        lambda t: nick(vm.full_name(t)), info.get('odds_fetched'), theme.k, theme.esc)
            else:
                odds_html = oa.sharp_row(info['sharp'].get(frozenset((r.home, r.away))),
                                         lambda t: nick(vm.full_name(t)), info.get('odds_fetched'), theme.k, theme.esc)
        pr = '' if r.score else val.card_row('nfl', r.margin, r.market, r.home, r.away, info['val_live'], lambda t: nick(vm.full_name(t)))
        pr += '' if r.score else tot.card_row('nfl', t_ours, r.total)
        rest = getattr(r, 'rest', 0.0) or 0.0
        why_html = ex.why_row([('Ratings', r.margin - (0.0 if r.neutral else HFA_POINTS) - rest), ('Home field', 0.0 if r.neutral else HFA_POINTS)]
                              + ([('Rest', rest)] if abs(rest) >= 0.05 else []),
                              r.margin, r.market, r.home, r.away, lambda t: nick(vm.full_name(t)), lead=pr,
                              note='' if r.score else ex.NO_EDGE)
        ra_html = gr.card_row('nfl', r.game_id, r.margin, r.market, r.home, r.away, nick(home), nick(away), bool(r.score),
                              sharp=info['sharp'].get(frozenset((r.home, r.away))), opened=info['opened'].get(str(r.game_id)))
        mu_html = ''
        prof = info['mu_prof']
        if r.home in prof and r.away in prof:
            short = lambda ab: nick(vm.full_name(ab))
            mu_html = mu.card_row(r.game_id, mu.headline(prof, MU_CATS, r.away, r.home, short))
        move = ra_html + qb_html + odds_html + line_html + tcard.details('nfl', r.game_id) + strat_html + conf_html + wx_html + inj_html + why_html + mu_html
        facts = (qb_html if 'a change like this' in qb_html or 'a new starter' in qb_html else '') + line_html + odds_html
        blurb = gr.blurb('nfl', r.game_id, r.margin, r.market, bool(r.score), kick=r.kick, teams=((r.away, away), (r.home, home)))
        if r.home in prof and r.away in prof:
            panels[r.game_id] = mu.panel(r.away, r.home, short, prof, MU_CATS, MU_STYLES, info['mu_games'],
                                         theme.kick_text(r.kick), ex.line_text(nick(home), nick(away), pm) if not pd.isna(pm) else '')
        hfa_g = 0.0 if r.neutral else HFA_POINTS
        plog.append({'game_id': r.game_id, 'kickoff': r.kick, 'home': r.home, 'away': r.away, 'neutral': r.neutral,
                     'ours': r.margin, 'market': r.market, 'opened': info['opened'].get(str(r.game_id)),
                     'confidence': ex.confidence_level(by_src.get(r.home, {}), by_src.get(r.away, {}), hfa_g),
                     'flags': ['news'] if ex.news_move(info['opened'].get(str(r.game_id)), r.market) else [],
                     'sources': ex.source_lines(log_src(r.home), log_src(r.away), hfa_g), 'hfa': hfa_g,
                     'context': {'scale': SCALE, 'total': [None if t_ours != t_ours else round(t_ours, 1),
                                                           None if pd.isna(r.total) else r.total],
                                 'signals': {t: s for t, s in ((r.away, sig(r.away_value)), (r.home, sig(r.home_value))) if s},
                                 'tags': [[tag_label[0], r.away if tag_label[1] == nick(away) else r.home]] if tag_label else [],
                                 'mu_side': mu.headline_side(prof, MU_CATS, r.away, r.home) if r.home in prof and r.away in prof else None,
                                 'gap_verdict': gr.verdict('nfl', r.game_id),
                                 'track': [[x['key'], x['side']] for x in sysl if x.get('tracking') and x['kind'] == 'spread'] or None,
                                 'track_total': [[x['key'], x['side'], t_open] for x in sysl if x.get('tracking') and x['key'] == 'nfl_total_gap'] or None}})
        if not r.score:
            gaps.append({'gid': str(r.game_id), 'kick': r.kick, 'home': r.home, 'away': r.away, 'home_name': home,
                         'away_name': away, 'ours': r.margin, 'market': r.market, 'opened': info['opened'].get(str(r.game_id)),
                         'sources': plog[-1]['sources'], 'weather': info['weather'].get(str(r.game_id)),
                         'qb': {t: (info.get('qb') or {}).get(t) for t in (r.home, r.away)}})
        spots.append(sp)
        card = theme.game_card(theme.kick_text(r.kick), 'Neutral site' if r.neutral else '',
                               side(r.away, away, r.away_value), side(r.home, home, r.home_value),
                               proj, mkt, r.score,
                               theme.edge_text(pm, r.market, nick(home), nick(away)),   # spread_line is already the home margin
                               tag_html, move, gid=r.game_id, popup=True, blurb=blurb, facts=facts, total=tcard.front('nfl', r.game_id))
        reasons = info['featured'].get(r.game_id)
        if reasons:
            hfa = 0.0 if r.neutral else HFA_POINTS
            nm = lambda ab: nick(vm.full_name(ab))
            has_mu = r.home in prof and r.away in prof
            head = mu.headline(prof, MU_CATS, r.away, r.home, nm) if has_mu else None
            d = {'sport': 'nfl', 'kick': r.kick, 'game_id': r.game_id, 'away': nick(away), 'home': nick(home), 'neutral': r.neutral, 'reasons': reasons,
                 'plural': True,
                 'when': theme.kick_text(r.kick), 'lead': f'{away} at {home} gets the {reasons[0].split(" · ")[0]} spotlight.',
                 'ours': r.margin, 'market': r.market, 'opened': info['opened'].get(str(r.game_id)),
                 'confidence': ex.confidence_level(by_src.get(r.home, {}), by_src.get(r.away, {}), hfa),
                 'mismatch': head[0] if head else None,
                 'signals': {nick(vm.full_name(t)): (sig(v), v) for t, v in ((r.away, r.away_value), (r.home, r.home_value))
                             if v is not None and v == v},
                 'injuries': {nick(vm.full_name(t)): fx.injuries(info['wire'], t) for t in (r.away, r.home)},
                 'hold': nh, 'proven_sides': sy.proven_sides('nfl', sp), 'partly': gr.partly('nfl', r.game_id),
                 'wind': (info['weather'].get(str(r.game_id)) or {}).get('wind'), 'tags': [tag_label[0]] if tag_label else []}
            grid = mu.panel(r.away, r.home, nm, prof, MU_CATS, MU_STYLES, info['mu_games'], head=False) if has_mu else ''
            features.append(fx.card(d, card, grid, fx.notes(d)))
        return card

    panes = []
    for wi, (wk, wsched) in enumerate(info['weeks']):
        # Games still to play first (on a Monday, the Monday night game leads), finished games after
        order = wsched.assign(done=wsched['score'] != '').sort_values(['done', 'kick'], kind='stable') if not wsched.empty else wsched
        if not order.empty:   # started / final games: our line as logged before kickoff, not one rebuilt from post-game ratings
            pre = [ex.pregame_line('nfl', g, h, a) if d else None for g, h, a, d in zip(order['game_id'], order['home'], order['away'], order['done'])]
            order = order.assign(margin=[m if v is None else v for m, v in zip(order['margin'], pre)])
            now = pd.Timestamp.now(tz='America/New_York').tz_localize(None)      # kickoffs are ET without a zone
            seen = [ex.pregame_market('nfl', g, h, a) if k is not None and not pd.isna(k) and k <= now else (np.nan, np.nan)
                    for g, h, a, k in zip(order['game_id'], order['home'], order['away'], order['kick'])]
            order = order.assign(market=[s[0] if pd.isna(m) else m for m, s in zip(order['market'], seen)],
                                 total=[s[1] if pd.isna(t) else t for t, s in zip(order['total'], seen)])
        cards = ''.join(game_html(r) for r in order.itertuples())
        note = ('' if wi == 0 else
                '<p class="hint wknote">Next week: lines are early and ratings will move after this week\'s games. '
                'The Injury Wire covers this week only.</p>')
        panes.append((week_name(wk), 'this week' if wi == 0 else 'next week',
                      note + (f'<div class="games">{cards}</div>' if cards else '<p class="hint">No games found for this week.</p>')))
    ex.write_spots('nfl', spots)
    ex.log_projections('nfl', plog)
    gr.write_candidates('nfl', gaps, sharp=info.get('sharp'))          # Research Assistant: gaps for the daily Claude run (refresh_gap_research.md)
    featured_html = fx.tab(''.join(features), ('Featured games', 'Primetime games this week and next'),
                           'No primetime games left this week or next.')
    sched_html = (
        f'<div class="sechead"><h2>Games</h2><span class="hint">Projected lines include {HFA_POINTS:g} points '
        f'of home field (none at neutral sites)</span></div>'
        + (theme.week_switch('nfl-weeks', panes) if len(panes) > 1 else panes[0][2])
        + theme.method_note(
            f'Every game this week and next (use the switch). <b>Projected</b> is the composite rating gap plus {HFA_POINTS:g} points for the home '
            f'team (no home field at neutral sites such as international games). <b>Market</b> is the posted spread, for '
            f'comparison. <b>Gap</b> is how many points our projected line differs from the market, shown as the side our '
            f'number favors at the market number; gaps of {theme.EDGE_STRONG:g}+ points are highlighted and gaps under '
            f'{theme.EDGE_MIN:g} show as Even. {theme.EDGE_NOTE} Unlucky / Lucky tags come from the value metrics. <b>Line</b> shows the spread when '
            f'we first saw the game and where it is now, and whether the market has moved toward our number (others see '
            f'it too) or away from it. <b>Teaser tags</b> come from our study of 2-team, 6-point NFL teasers: '
            f'underdogs of +1.5 to +3 in games with a total of {TEASER_TOTAL_MAX} or lower or a division matchup won about '
            f'77% of legs out of sample (2015–25), and +1.5 / +2.5 dogs with a low total (★) about 78.5%. Break-even is '
            f'72.4% per leg at −110, so the edge depends on getting −110 (about 73.9% at −120). The full-sample rates are '
            f'lower (EV roughly +6.5% core, +13.7% ★). Tags follow the current line: a +3 that moves to +3.5 drops out.'))

    # --- Injury Wire tab ---
    games = [{'away': r.away, 'home': r.home, 'when': theme.kick_text(r.kick), 'done': r.score != ''} for r in sched.itertuples()]
    injury_html = theme.injury_tab(
        games, info['wire'], lambda ab: (vm.full_name(ab), _logo(ab, meta)),
        "Sources: the NFL's official weekly injury report (from Wednesday's practice report on) and injured reserve "
        'from weekly rosters, via nflverse, plus recent news; starters are identified from nflverse snap counts.')

    # --- Markets tab ---
    for row in info['market_rows']:
        row['home_logo'], row['away_logo'] = _logo(row['home_key'], meta), _logo(row['away_key'], meta)
    markets_html = mk.markets_tab(info['market_rows'], wk_label)

    # --- Team pages ---
    trend = ex.series(hist)
    vrow = {r.Abbr: r for r in vals.itertuples()} if not vals.empty else {}
    teams = {}
    for i, r in enumerate(ranked.itertuples(), 1):
        v = vrow.get(r.abbr)
        mets = [('EPA', v.EPA_Diff), ('Success rate', v.SR_Diff), ('Vegas', v.Veg_Diff), ('Composite', v.Composite)] if v else []
        teams[r.abbr] = ex.team_entry(r.team, r.division, _logo(r.abbr, meta), r.composite, sd, i, r.record,
                                      theme.signal_pill(r.value, spot, strong), mets, trend.get(r.abbr),
                                      team_log(info['full'], r.abbr))

    page = theme.render_page(
        title='AlphaPoint NFL Dashboard', league='NFL', headline='NFL Power & Value',
        meta_items=[('Season', SEASON), ('Week', week), ('Updated', datetime.now().strftime('%b %d, %I:%M %p'))],
        tabs=[('power', 'Power Ratings', power_html), ('featured', 'Featured', featured_html), ('value', 'Value Metrics', value_html),
              ('sched', 'Games', sched_html),
              ('futures', 'Futures', info['futures']), ('injuries', 'Injury Wire', injury_html)],
        footer='AlphaPoint Sports · Data: nflverse · Not financial or gambling advice',
        extra=ex.team_modal(teams) + mu.templates(panels))
    theme.write_outputs(page, HTML_OUTPUT, SHARE_OUTPUT, 'NFL_NO_BROWSER')


# Kalshi labels teams by city; the two shared cities get a letter
KALSHI_NAMES = {full.rsplit(' ', 1)[0]: abbr for abbr, full in vm.NFL_TEAMS.items()
                if full.split()[0] not in ('Los', 'New')} | {
    'Los Angeles C': 'LAC', 'Los Angeles R': 'LA', 'New York G': 'NYG', 'New York J': 'NYJ',
    'New England': 'NE', 'New Orleans': 'NO'}


def build_markets(sched):
    """Kalshi win probability + spread liquidity per game, plus line history. Returns (rows, unmatched Kalshi names)."""
    pairs = {frozenset((r.home, r.away)) for r in sched.itertuples()}
    kalshi, unmatched = mk.kalshi_games('KXNFLGAME', KALSHI_NAMES.get, pairs)
    nick = lambda ab: vm.full_name(ab).split()[-1]
    rows, hist = [], []
    for r in sched.itertuples():
        g = kalshi.get(frozenset((r.home, r.away)))
        posted = r.market if r.market == r.market else None    # home margin, positive = home favored
        spread = None
        if g and posted is not None and abs(posted) >= 0.5:
            fav, dog = (r.home, r.away) if posted > 0 else (r.away, r.home)
            spread = mk.kalshi_spread(g['event'], 'KXNFLSPREAD', KALSHI_NAMES.get, fav, abs(posted))
            if spread:
                spread.update(fav=nick(fav), dog=nick(dog))
        k = mk.kalshi_view(g, r.home, r.away)
        rows.append({'game_id': r.game_id, 'when': theme.kick_text(r.kick), 'home_key': r.home, 'away_key': r.away,
                     'home': nick(r.home), 'away': nick(r.away), 'ours': r.margin, 'posted': posted,
                     'kalshi': k, 'spread': spread})
        if not r.score:
            hist.append({'game_id': r.game_id, 'market': posted, 'kalshi': k and k['p_home']})
    firsts = mk.record_history('nfl', hist, flip_guard=True)
    for row in rows:
        row['opened'] = firsts.get(str(row['game_id']))
    return rows, sorted(n for n in unmatched if n)


# ==========================================
# 7. MAIN
# ==========================================
def main():
    # Keep caches and output next to this script, wherever it's launched from
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    print('\n' + '█' * 80)
    print(f'  BLUECHIP ANALYTICS — NFL DASHBOARD  |  {SEASON}')
    print('█' * 80)

    print('\n[1/4] Power ratings (AlphaPoint model)...')
    full = vm.load_full_schedule()
    week = WEEK or current_week(full)
    # the curated Injury Wire (when it's for this week) says which teams start a backup QB; the model adjusts for it
    pre_wire = wire.load_wire('nfl', week, {})
    power, scale_info = build_own_ratings(nflm.team_ratings(vm.SEASON, pre_wire.get('items')))
    qb_info = nflm.qb_table(vm.SEASON, pre_wire.get('items'))       # who starts at QB and our proposed adjustment (cards)
    gr.NFL_QB = qb_info                                              # injury numbers count it like other absences
    gr.NFL_RECENT = gr.nfl_recent(full, vm.SEASON)                   # who played lately vs who is healthy now (research)
    gr.NFL_REST = {str(g.game_id): {g.home_team: g.home_rest, g.away_team: g.away_rest} for g in full.itertuples()
                   if pd.notna(getattr(g, 'home_rest', np.nan)) and pd.notna(getattr(g, 'away_rest', np.nan))}   # rest days (Research Assistant)
    for src, names in scale_info['unmatched'].items():
        print(f'  ! {src} names not matched: {", ".join(names)}')
    missing = power.loc[power['composite'].isna(), 'abbr'].tolist()
    if missing:
        print(f'  ! No rating for: {", ".join(missing)}')

    print('[2/4] Value metrics...')
    metrics = run_value_metrics()

    print('[3/4] Week schedule...')
    sched = build_schedule(full, week, power, metrics)
    next_sched = build_schedule(full, week + 1, power, metrics) if (full['week'] == week + 1).any() else pd.DataFrame()
    print(f'  Next week (Week {week + 1}): {len(next_sched)} games.')
    print(f'  Week {week}: {len(sched)} games.')

    print('[4/4] Building dashboard...')
    rec = dict(zip(metrics['Abbr'], metrics.apply(vm.record_str, axis=1))) if not metrics.empty else {}
    comp = dict(zip(metrics['Abbr'], metrics['Composite'])) if not metrics.empty else {}
    power['record'] = power['abbr'].map(rec).fillna('')
    power['value'] = power['abbr'].map(comp)

    vals = metrics.copy()
    if not vals.empty:
        vals['division'] = vals['Abbr'].map(TEAM_DIVISION).fillna('')
        vals['record'] = vals.apply(vm.record_str, axis=1)

    print('  Injury Wire...')
    cands = wire.nfl_candidates(SEASON, week, list(zip(sched['away'], sched['home'])), vm.NFL_TEAMS)
    wire.write_candidates('nfl', cands)
    gr._NFL_INJ.clear()      # nfl_recent above read the last build's file: from here on use this one
    wire_data = wire.load_wire('nfl', week, cands)
    print(f"  Injury Wire: {sum(len(v) for v in wire_data['items'].values())} items ({wire_data['mode']}).")

    print('  Markets...')
    market_rows, unmatched = build_markets(sched)
    if unmatched:
        print(f'  ! Kalshi team names not matched: {", ".join(unmatched)}')

    pmeta = fetch_team_meta()
    nfl_playoffs.save(full, power, DIVISIONS, HFA_POINTS, vm.full_name, lambda a: [str(c) for c in pmeta[a][1:3]] if a in pmeta else None)      # nfl-playoffs.html
    hist = ex.snapshot_ratings('nfl', dict(zip(power['abbr'], power['composite'])))
    ex.snapshot_sources('nfl', power, 'abbr', list(SOURCE_WEIGHTS))
    freshness = [('Lines & scores', *ex.fetched(vm.SCHED_CACHE)), ('Play-by-play', *ex.fetched(vm.STATS_CACHE)),
                 ex.wire_freshness(wire_data)]
    both = pd.concat([sched, next_sched], ignore_index=True) if not next_sched.empty else sched
    outdoor = [(str(r.game_id), *wx.NFL_STADIUMS[r.home][:2], r.kick) for r in both.itertuples()
               if not r.score and not r.neutral and wx.NFL_STADIUMS.get(r.home, (0, 0, 'dome'))[2] != 'dome']
    weather = wx.forecasts(outdoor)
    print(f'  Weather: forecasts for {len(weather)} of {len(outdoor)} outdoor games.')
    odds = oa.load('nfl', kicks=[r.kick for r in both.itertuples() if not r.score])     # trial: 3 fetches a day
    full_to_abbr = {full: ab for ab, full in vm.NFL_TEAMS.items()}
    odds_lines = oa.game_lines(odds, full_to_abbr.get) if oa.SHOW_BEST else {}
    sharp = oa.sharp_lines(odds, full_to_abbr.get)
    print(f"  Sharp market (Pinnacle): {len(sharp)} of {len(odds.get('events') or [])} games matched, "
          f"fetched {odds.get('fetched') or 'never'}")
    # Next week's lines are tracked too, so the switch can show movement since we first saw them
    next_opened = mk.record_history('nfl', [{'game_id': r.game_id, 'market': r.market if r.market == r.market else None,
                                             'kalshi': None} for r in next_sched.itertuples()], flip_guard=True) if not next_sched.empty else {}
    units = vm.load_unit_stats()
    done = full[full['result'].notna() & full['spread_line'].notna()]
    cover = {}
    for g in done.itertuples():               # cover margin: result beyond the closing spread (spread_line = home margin)
        cover.setdefault(g.home_team, []).append((g.away_team, g.result - g.spread_line))
        cover.setdefault(g.away_team, []).append((g.home_team, g.spread_line - g.result))
    print('  Futures (season simulations)...')
    try:
        reg = full[full['game_type'] == 'REG'].rename(columns={'home_team': 'home', 'away_team': 'away'})
        groups = {t: (d.split()[0], d) for d, ts in DIVISIONS.items() for t in ts}
        sim = fut.simulate('nfl', list(TEAM_DIVISION), dict(zip(power['abbr'], power['composite'])), SCALE, HFA_POINTS,
                           reg[reg['result'].notna()], reg[reg['result'].isna()].assign(neutral=lambda d: d['neutral'].astype(bool)),
                           groups)
        futures_html = fut.tab_html('nfl', sim, fut.kalshi('nfl'), vm.full_name, rec)
    except Exception as e:
        print(f'  ! futures failed: {e}')
        futures_html = '<p class="hint">Futures are unavailable right now.</p>'
    try:
        fin = full[full['result'].notna()]
        total_fn = tot.projector('nfl', pd.DataFrame({'date': fin['gameday'], 'home': fin['home_team'], 'away': fin['away_team'],
                                                      'hp': fin['home_score'], 'ap': fin['away_score'],
                                                      'neutral': fin['neutral'].astype(bool)}))
        try:                                             # efficiency, pace and a pull toward average (2026-12-21)
            total_fn = nfl_totals.upgrade(total_fn, vm.SEASON)
        except Exception as e:
            print(f'  ! NFL totals: points-only version used ({type(e).__name__}: {e})')
    except Exception as e:
        print(f'  ! totals model failed: {e}')
        total_fn = None
    reg_tot = full.loc[full['game_type'] == 'REG', 'total_line'].dropna()
    info = {'total_top10': float(reg_tot.quantile(0.9)) if len(reg_tot) >= 50 else None,   # tested as the season's top 10%
            'total_fn': total_fn, 'pace': tcard.nfl_pace(vm.SEASON), 'futures': futures_html, 'val_live': val.live_records('nfl'), 'scale': scale_info,
            'wire': wire_data, 'inj_cards': {t: d.get('card', []) for t, d in cands.get('teams', {}).items()}, 'market_rows': market_rows, 'history': hist, 'full': full, 'freshness': freshness,
            'featured': {r.game_id: [s] + ([week_name(wk)] if wk != week else [])
                         for wk, df in ((week, sched), (week + 1, next_sched)) if not df.empty
                         for r in df.itertuples() if not r.score and (s := fx.nfl_slot(r.kick, r.neutral))},
            'weather': weather, 'odds': odds_lines, 'sharp': sharp, 'odds_fetched': odds.get('fetched'), 'weeks': [(week, sched)] + ([(week + 1, next_sched)] if not next_sched.empty else []),
            'opened': {**next_opened, **{str(r['game_id']): r.get('opened') for r in market_rows}},
            'mu_prof': mu.profiles(units, MU_CATS, MU_STYLES) if not units.empty else {}, 'mu_games': cover,
            'sr': nmf.sr_profile(vm.SEASON), 'held': nmf.missing(full, vm.SEASON), 'qb': qb_info}
    generate_html(power, vals, sched, week, info)


if __name__ == '__main__':
    main()
