"""
cbb_dashboard.py
AlphaPoint Sports — CBB Power & Value Dashboard (Power 4 + Big East)
Dylan Kelly

Same design as the football dashboards:
  1. Power Ratings  — composite of TeamRankings + our model (+ Torvik preseason early), 0 = average D1 team
  2. Value Metrics  — wins over expectation from cbb_value_metrics.py
  3. Games          — the next three game days with a P4 / Big East team: projected line
                      (with home court), market spread, edge, line movement, trade signals
  4. Markets        — Kalshi win probability and spread liquidity (markets.py)
  5. Injury Wire    — news headlines per P4 / Big East team, curated daily (injury_wire.py)

Rating math (sources fetched by cbb_ratings.py; see load_sources)
  Torvik's preseason file is in points per 100 possessions (AdjOE − AdjDE); × average
  possessions / 100 converts it to points per game. Then, like football:
    1. Center each source on its Division I average → average D1 team = 0
    2. Rescale each source's spread (SD) to the average of the sources
    3. Composite = equal-weight average
  A rating gap = projected margin at a neutral site; HFA_POINTS is added for the home team.

Data
  TeamRankings predictive ratings (once its page switches to this season)
  Torvik       cbb_torvik_{season}.csv, a saved preseason file (Torvik blocks GitHub's servers);
               used only until TeamRankings is current
  Schedule     collegebasketballdata.com (D1), with posted spreads and true openers when available
  Box scores   collegebasketballdata.com via cbb_value_metrics.py
"""

import html
import io
import os
import time
import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests

import cbb_model as cm
import cbb_model_v2 as cm2
import systems as sy
import cbb_players as cp
import cbb_ratings as cbr
import cbb_value_metrics as vm
import crowd
import situational as sit
import valuation as val
import totals as tot
import totals_card as tcard
import dashboard_theme as theme
import finals
import extras as ex
import gap_research as gr
import featured as fx
import injury_wire as wire
import markets as mk
import odds_api as oa
import matchups as mu

# ==========================================
# 1. CONFIGURATION
# ==========================================
SEASON          = vm.SEASON
HTML_OUTPUT     = 'cbb_dashboard.html'
SHARE_OUTPUT    = 'cbb_dashboard_share.html'
CACHE_HOURS     = 6


AVG_POSSESSIONS = 68.0     # D1 average possessions per game; converts Torvik's per-100 margin to points
HFA_POINTS      = 3.0      # home-court advantage for an average team (markets ~3)
GAME_DAYS       = 3        # how many upcoming game days to show
# Our own tempo-aware adjusted-efficiency model (cbb_model.py). With last season's ratings as its starting point
# (cbb_prior_{season}.json) it counts at full weight from opening night (since 2026-11-18); without one, its weight
# ramps up as teams play, full once teams average MODEL_FULL_GAMES D1 games. Torvik preseason fades on that ramp.
MODEL_LABEL     = 'AlphaPoint model'
# Conference strength on our model's part of the blend (conf_strength_test.py, 2026-11-24): our model alone misrated
# whole conferences by up to ~3 points in non-conference games; Haslametrics is left as it is.
CONF_ADJ        = ex.conf_effects('cbb')
CONF_OF         = {}
MODEL_MIN_GAMES = 3       # the model joins the blend once teams average this many D1 games
MODEL_FULL_GAMES = 8
# Restricted sources are off since 2026-11-24 (Dylan: launch with only data we may republish). TeamRankings bars
# copying without written consent and Torvik's terms are unclear; on the 184 graded games where every source logged a
# line, Haslametrics + our model alone missed by 10.55 points per game vs 10.56 for the full blend.
USE_RESTRICTED  = False
# Haslametrics left the blend on 2026-11-29 (Dylan: move on with our own rating; no published terms). It is still
# fetched and logged as 'Haslametrics (shadow)' in projections_cbb.csv so the weekly email compares our model with it.
# It is never blended, shown on a page, or passed to the Research Assistant.
HS_SHADOW_LABEL = 'Haslametrics (shadow)'
HS_SHADOW = {}
# Blend weights (Torvik preseason fades out as our model ramps in; see load_sources)
SOURCE_WEIGHTS  = {'TeamRankings': 1.0, MODEL_LABEL: 1.0, 'Haslametrics': 1.0, 'Torvik preseason': 1.0}
# Sources in points per game; the common scale comes from the full-weight ones among these
POINT_SOURCES   = {'TeamRankings', 'Torvik preseason', MODEL_LABEL, 'Haslametrics'}
HFA_POINTS, SOURCE_WEIGHTS = ex.calibrated('cbb', HFA_POINTS, SOURCE_WEIGHTS)   # weekly tuning (calibrate.py)
SCALE = ex.calibrated_value('cbb', 'scale', 1.0)      # weekly-tuned rating stretch
CROWD_SLOPE = ex.calibrated_value('cbb', 'crowd_slope', crowd.SLOPE['cbb'])   # home edge per doubling of crowd
FALLBACK_SD     = 9.5      # typical D1 SD in points, used if no points-based source loads
RA_TOP          = 100      # Research Assistant also covers games with a top-100 team (our ratings) or national TV
LOOKAHEAD_DAYS  = 21

CONFERENCES     = {'SEC': 'SEC', 'B10': 'Big Ten', 'B12': 'Big 12', 'ACC': 'ACC', 'BE': 'Big East'}

# Kalshi team labels that don't normalize to the CBBD name
KALSHI_CBB_ALIASES = {'Connecticut': 'UConn', 'Miami (FL)': 'Miami', 'Mississippi': 'Ole Miss', 'N.C. State': 'NC State',
                      'North Carolina St.': 'NC State', "St. John's (NY)": "St. John's", 'Southern California': 'USC'}

# Source name → CBBD name (anything not listed matches after normalizing)
TORVIK_ALIASES = {
    'Miami FL': 'Miami', 'Connecticut': 'UConn', 'N.C. State': 'NC State', 'Mississippi': 'Ole Miss',
    'McNeese St.': 'McNeese', 'Illinois Chicago': 'UIC', 'Penn': 'Pennsylvania', 'Seattle': 'Seattle U',
    'St. Thomas': 'St. Thomas-Minnesota', 'FIU': 'Florida International', 'San Jose St.': 'San José State',
    'Sam Houston St.': 'Sam Houston', 'Cal Baptist': 'California Baptist', 'Queens': 'Queens University',
    'American': 'American University', 'Cal St. Fullerton': 'Cal State Fullerton',
    'Texas A&M Corpus Chris': 'Texas A&M-Corpus Christi', 'Cal St. Northridge': 'Cal State Northridge',
    'LIU': 'Long Island University', 'IU Indy': 'IU Indianapolis', 'Southeastern Louisiana': 'SE Louisiana',
    'Appalachian St.': 'App State', 'Nicholls St.': 'Nicholls', 'Nebraska Omaha': 'Omaha', 'Albany': 'UAlbany',
    'Grambling St.': 'Grambling', 'UMKC': 'Kansas City', 'Cal St. Bakersfield': 'Cal State Bakersfield',
    'Louisiana Monroe': 'UL Monroe', 'Tennessee Martin': 'UT Martin', 'Loyola MD': 'Loyola Maryland',
    'USC Upstate': 'South Carolina Upstate',
}


# ==========================================
# 2. NAMES & SOURCES
# ==========================================
def _norm(s):
    s = html.unescape(str(s)).upper().replace('&', ' AND ').replace('É', 'E').replace("'", '')   # Hawai'i → HAWAII
    s = re.sub(r'[.()\-]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'\bST$', 'STATE', s)
    return re.sub(r'^ST ', 'SAINT ', s)


def match_names(names, aliases, canon):
    lookup = {_norm(n): n for n in canon}
    return {n: aliases.get(n) if aliases.get(n) in canon else lookup.get(_norm(n)) for n in names}


def fetch_torvik():
    """Torvik's saved preseason file for this season (committed to the repo)."""
    path = f'cbb_torvik_{SEASON}.csv'
    if not os.path.exists(path):
        print(f'  ! {path} not found')
        return pd.DataFrame()
    df = pd.read_csv(path)
    df['pts'] = (df['adjoe'] - df['adjde']) * AVG_POSSESSIONS / 100
    return df[['team', 'conf', 'record', 'pts']]


# ==========================================
# 3. COMPOSITE POWER RATING
# ==========================================
def load_sources(teams, model=None):
    """
    The rating sources for this build, as {label: {CBBD team: rating}}, unmatched names, and blend weights.
    TeamRankings predictive anchors the blend all season. Our model starts from last season's ratings and
    counts at full weight from day one (without that starting point it joins once teams average MODEL_MIN_GAMES
    and ramps to full weight by MODEL_FULL_GAMES); Torvik's saved preseason ratings are the early second opinion
    and fade out on that games-played ramp (their weight is 1 − the ramp).
    Warren Nolan is no longer used: its early-season Elo lines ran 10–18 points off the market in lopsided games.
    """
    canon = set(teams['team'])
    raw = {}
    tr, tr_current = cbr.fetch_teamrankings(SEASON) if USE_RESTRICTED else ({}, True)
    if tr_current and len(tr) >= 300:
        raw['TeamRankings'] = (tr, cbr.TEAMRANKINGS_ALIASES)
    # Haslametrics is built from this season's games only, so like our model it sits out until teams average
    # MODEL_MIN_GAMES and ramps to full weight by MODEL_FULL_GAMES (its own games-played count)
    hs, hs_games, hs_through = cbr.fetch_haslametrics(SEASON)
    hs_ramp = 0.0
    if len(hs) >= 300:
        hs_avg = float(np.mean(list(hs_games.values())))
        hs_ramp = min(1.0, max(0.0, (hs_avg - MODEL_MIN_GAMES + 1) / (MODEL_FULL_GAMES - MODEL_MIN_GAMES + 1)))
        if hs_ramp > 0:
            mp = match_names(hs, cbr.HASLAMETRICS_ALIASES, canon)
            HS_SHADOW.clear()
            HS_SHADOW.update({mp[n]: r for n, r in hs.items() if mp[n]})
        print(f'  Haslametrics (shadow only): {len(hs)} teams, games through {hs_through}, avg {hs_avg:.1f} games')
    tv = fetch_torvik() if USE_RESTRICTED else pd.DataFrame()   # saved preseason file; Torvik blocks GitHub's servers
    if not tv.empty:
        raw['Torvik preseason'] = (dict(zip(tv['team'], tv['pts'])), TORVIK_ALIASES)
    sources, unmatched = {}, {}
    for label, (ratings, aliases) in raw.items():
        mp = match_names(ratings, aliases, canon)
        unmatched[label] = sorted(n for n, t in mp.items() if not t)
        sources[label] = {mp[n]: r for n, r in ratings.items() if mp[n]}
    weights = {s: SOURCE_WEIGHTS.get(s, 1.0) for s in sources}
    if 'Haslametrics' in weights:
        weights['Haslametrics'] *= hs_ramp
    ramp = 0.0
    if model:
        avg_games = float(np.mean(list(model['n_games'].values())))
        # Sits out until teams average MODEL_MIN_GAMES (after one or two games it's mostly shrinkage), then ramps up
        ramp = min(1.0, max(0.0, (avg_games - MODEL_MIN_GAMES + 1) / (MODEL_FULL_GAMES - MODEL_MIN_GAMES + 1)))
        if (ramp > 0 or model.get('prior')) and len(model['O']) >= 300:
            sources[MODEL_LABEL] = cm.team_ratings(model)
            weights[MODEL_LABEL] = SOURCE_WEIGHTS[MODEL_LABEL] * (1.0 if model.get('prior') else ramp)
        else:
            ramp = 0.0
    if 'Torvik preseason' in weights:
        weights['Torvik preseason'] *= 1 - ramp
        if weights['Torvik preseason'] <= 0:
            del weights['Torvik preseason'], sources['Torvik preseason']
            unmatched.pop('Torvik preseason', None)
    print(f"  Sources: {', '.join(f'{k} ({len(v)}, weight {weights[k]:.2f})' for k, v in sources.items())}"
          + ('' if tr_current else '  [TeamRankings still on last season]'))
    return sources, {k: v for k, v in unmatched.items() if v}, weights


def project_line(home, away, neutral, src_cols, weights, model, scale, hfa=None):
    """
    Projected home margin: the weighted average of each source's own line. Rating sources give
    (home rating − away rating) + home court. Our model projects the game at THIS matchup's tempo
    (cbb_model.project), rescaled onto the blend's common SD like the other sources.
    hfa: this game's home edge (crowd-scaled, see crowd.py); default the flat one.
    """
    hfa = (0.0 if neutral else HFA_POINTS) if hfa is None else hfa
    lines, ws = [], []
    for src, w in weights.items():
        if w <= 0 or src not in src_cols:
            continue
        if src == MODEL_LABEL and model:
            m, _ = cm.project(model, home, away, neutral=True)
            m += CONF_ADJ.get(CONF_OF.get(home), 0.0) - CONF_ADJ.get(CONF_OF.get(away), 0.0)   # conference strength
            factor = scale['target_sd'] / scale['stats'][src][1] if src in scale['stats'] else 1.0
            if m == m:
                lines.append(SCALE * m * factor + hfa)
                ws.append(w)
            continue
        h, a = src_cols[src].get(home), src_cols[src].get(away)
        if h is not None and a is not None and h == h and a == a:
            lines.append(SCALE * (h - a) + hfa)
            ws.append(w)
    return float(np.average(lines, weights=ws)) if lines else np.nan


def build_power(teams, sources, unmatched, weights=None):
    """Center each source on its D1 average, rescale to a common SD, weighted blend (SOURCE_WEIGHTS)."""
    weights = weights or {s: 1.0 for s in sources}
    df = teams[['team', 'espn_id', 'color', 'conference']].copy()
    stats = {s: (np.mean(list(v.values())), np.std(list(v.values()))) for s, v in sources.items() if v}
    # The common scale comes from full-weight points sources only: a source still ramping up (our model early
    # in the season) is heavily shrunk, and averaging its tiny SD in would squeeze every rating and line.
    point_sds = [sd for s, (_, sd) in stats.items() if s in POINT_SOURCES and weights.get(s, 1.0) >= SOURCE_WEIGHTS.get(s, 1.0)]
    point_sds = point_sds or [sd for s, (_, sd) in stats.items() if s in POINT_SOURCES]
    target_sd = np.mean(point_sds) if point_sds else FALLBACK_SD
    for src, (mean, sd) in stats.items():
        df[src] = df['team'].map(lambda t: (sources[src][t] - mean) * target_sd / sd if t in sources[src] else np.nan)
    cols = list(stats)
    if cols:
        w = pd.DataFrame({s: df[s].notna() * weights.get(s, 1.0) for s in cols})
        df['composite'] = sum(df[s].fillna(0) * weights.get(s, 1.0) for s in cols) / w.sum(axis=1).replace(0, np.nan)
    else:
        df['composite'] = np.nan
    df['rank'] = df['composite'].rank(ascending=False, method='min')
    df['conference'] = df['conference'].fillna('')
    df['p4'] = df['conference'].isin(CONFERENCES.values())          # Power 4 + Big East (filter group, news scan)
    return df, {'target_sd': target_sd, 'stats': stats, 'unmatched': unmatched}


# ==========================================
# 4. UPCOMING GAMES (CollegeBasketballData; Dylan, 2026-11-23: off ESPN before the paid tier)
# ==========================================
# Games, posted lines (DraftKings, else Bovada) and broadcasts come from CBBD, which allows commercial use. Game ids
# stay ESPN's (CBBD's sourceId), so every log, note and Best spots record keeps working. Neutral-site games: CBBD and
# ESPN sometimes disagree on which team is "home"; a game already in our log keeps the log's orientation.
NATIONAL_TV = {'ESPN', 'ESPN2', 'ESPNU', 'ABC', 'CBS', 'CBSSN', 'CBS Sports Network', 'FOX', 'FS1', 'FS2', 'NBC', 'USA',
               'USA Network', 'TNT', 'TBS', 'truTV', 'BTN', 'Big Ten Network', 'ACCN', 'ACC Network', 'SECN',
               'SEC Network', 'Peacock', 'NBCSN'}
LINE_BOOKS = ('Draft Kings', 'DraftKings', 'Bovada', 'ESPN Bet')
_SLATE = {}


def _log_sides():
    """{game id: (home, away)} as already logged, to keep a game's orientation stable."""
    try:
        p = pd.read_csv('projections_cbb.csv', dtype={'game_id': str}, usecols=['game_id', 'home', 'away'])
        return {g: (h, a) for g, h, a in zip(p.game_id, p.home, p.away)}
    except (OSError, ValueError):
        return {}


def _flipped(x, ref):
    """True when a spread fits `ref` far better with its sign reversed (teams swapped)."""
    return abs(x - ref) - abs(x + ref) > 6


def _history_last():
    """{game id: last spread we logged (home margin, logged orientation)} from line_history_cbb.csv."""
    try:
        h = pd.read_csv('line_history_cbb.csv', dtype={'game_id': str}).dropna(subset=['market'])
        return h.sort_values('ts').groupby('game_id')['market'].last().astype(float).to_dict()
    except (OSError, ValueError, KeyError):
        return {}


def _pick_book(game_lines, last_logged=None, swap=False):
    """The first LINE_BOOKS line whose favorite agrees with the other books. CBBD sometimes leaves one book's line the
    other way round on neutral-site games (DraftKings near tip on Colorado-Stanford, Maryland-San Diego State and
    Arizona State-South Carolina, Nov 2026, while Bovada was right). When two books disagree, our last logged line
    (a real line doesn't change sides by 7+ points between hourly snapshots) settles it; nothing to settle it: no line."""
    cands = [x for b in LINE_BOOKS for x in game_lines if x.get('provider') == b and x.get('spread') is not None]
    if not cands:
        return None
    sp = [-float(x['spread']) * (-1 if swap else 1) for x in cands]     # home margins, logged orientation
    if not any(_flipped(a, b) for a in sp for b in sp):
        return cands[0]
    for i, c in enumerate(cands):
        others = [v for j, v in enumerate(sp) if j != i]
        ref = float(np.median(others)) if len(others) >= 2 else last_logged
        if ref is not None and ref == ref and not _flipped(sp[i], ref):
            print(f"  ! CBB {c.get('provider')} line kept over a book pointing the other way")
            return c
    return None


def slate(back=6):
    """
    Every D1 game from `back` days ago through LOOKAHEAD_DAYS ahead: dicts with game_id (ESPN id), kick (Eastern),
    start (UTC), home, away, neutral, market (home margin, + = home favored), total, opened (CBBD's opening spread as
    a home margin), tv (national broadcast names), status, score. Fetched once per build.
    """
    if 'games' in _SLATE:
        return _SLATE['games']
    today = datetime.now().date()
    lo, hi = (today - timedelta(days=back)).isoformat(), (today + timedelta(days=LOOKAHEAD_DAYS + 1)).isoformat()
    q = {'season': SEASON, 'startDateRange': lo, 'endDateRange': hi}
    from call_saver import REUSE_MIN
    games = vm.cbbd_get('/games', q, reuse_min=REUSE_MIN) or []
    lines = {x.get('gameId'): x.get('lines') or [] for x in (vm.cbbd_get('/lines', q, reuse_min=REUSE_MIN) or [])}
    media = {x.get('gameId'): x.get('broadcasts') or [] for x in (vm.cbbd_get('/games/media', q, reuse_min=360) or [])}
    # 2026-12-23: the month's calls ran out and the page went out with no games. Fail instead: build_site keeps the last good page.
    if {'/games', '/lines'} & set(vm.REFUSED) or (not games and (today.month in (11, 12, 1, 2, 3))):
        raise RuntimeError('CBBD sent no games or lines (monthly calls used up?): keeping the last good page')
    logged = _log_sides()
    hist_last = _history_last()
    out = []
    for g in games:
        gid = str(g.get('sourceId') or f"cbbd{g.get('id')}")
        home, away = g.get('homeTeam'), g.get('awayTeam')
        num = lambda v: float(v) if v is not None else np.nan
        swap = logged.get(gid) == (away, home)                          # keep the logged orientation
        book = _pick_book(lines.get(g.get('id'), []), hist_last.get(gid), swap)
        market = -num(book.get('spread')) if book else np.nan          # CBBD: home team's spread (- = home favored)
        opened = -num(book.get('spreadOpen')) if book else np.nan
        if market == market and opened == opened and _flipped(opened, market):
            opened = np.nan                                             # opener left the other way round by CBBD
        total = num(book.get('overUnder')) if book else np.nan
        hs, as_ = g.get('homePoints'), g.get('awayPoints')
        if swap:
            home, away, market, opened, hs, as_ = away, home, -market, -opened, as_, hs
        start = pd.Timestamp(g['startDate'])
        start = start.tz_localize('UTC') if start.tzinfo is None else start.tz_convert('UTC')
        tv = ', '.join(dict.fromkeys(b.get('broadcastName') for b in media.get(g.get('id'), [])
                                     if b.get('broadcastName') in NATIONAL_TV))
        final = str(g.get('status', '')).lower() == 'final'
        out.append({'game_id': gid, 'start': start, 'kick': start.tz_convert('America/New_York'),
                    'tbd': bool(g.get('startTimeTbd')), 'home': home, 'away': away,
                    'neutral': bool(g.get('neutralSite')), 'market': market, 'opened': opened, 'total': total,
                    'tv': tv, 'final': final, 'score': f'{as_}-{hs}' if final else '',
                    'ncaa': g.get('tournament') == 'NCAA',                       # NCAA tournament (First Four on)
                    'city': g.get('city'), 'state': g.get('state')})      # venue: schedule facts (travel)
    _SLATE['games'] = out
    finals.save('cbb', [(g['game_id'], g['away'], g['home'], *g['score'].split('-')) for g in out if g['final'] and 'None' not in g['score']])
    return out


WHO_MPG = 20.0      # a regular, as in the Research Assistant's recent lineups


def whos_out(pvals, pg):
    """
    {team: {'date': last game in the box scores, 'rows': [{'name', 'key', 'missed', 'all'}]}}: regulars (20+ minutes a game
    this season) with no minutes in the team's last game, most valuable first. Every D1 team, from stat lines: college
    basketball has no injury list. missed = straight team games; all = absent from every game we hold (about 2 weeks).
    """
    if pg is None or pg.empty or pvals.empty:
        return {}
    x = pg[pg['minutes'] > 0]
    x = x[x.groupby(['game_id', 'team'])['minutes'].transform('sum') >= 180]        # skip half-filled box scores
    x = x.assign(key=x['player'].map(cp._norm))
    regs = pvals[(pvals['mpg'] >= WHO_MPG) & (pvals['games'] > 0)].sort_values('value', ascending=False)
    out, by = {}, {t: r for t, r in regs.groupby('team', sort=False)}
    for t, g in x.groupby('team'):
        games = g.drop_duplicates('game_id').sort_values('date', kind='stable')
        ids = list(games['game_id'])[::-1]
        played = {i: set(k) for i, k in g.groupby('game_id')['key']}
        rows = []
        for r in by[t].itertuples() if t in by else ():
            n = next((i for i, gid in enumerate(ids) if r.key in played[gid]), len(ids))
            if n:
                rows.append({'name': r.name, 'key': r.key, 'missed': n, 'all': n == len(ids)})
        out[t] = {'date': games['date'].iloc[-1], 'rows': rows}
    return out


def whos_out_row(g, who, wire_data):
    """Card front (Dylan, 2026-12-06: every sport's card at the NFL level): players the Injury Wire has news on, then
    regulars who didn't play last game. Points only where the Injury Wire has him out or doubtful (Injury adj.)."""
    lines = []
    for t in (g['away'], g['home']):
        w, bits, seen = who.get(t) or {'rows': [], 'date': ''}, [], set()
        sat = {r['key']: r for r in w['rows']}
        gone = lambda r: ('missed every game in the last 2 weeks' if r['all'] and r['missed'] > 1 else
                          f"{r['missed']} straight games missed" if r['missed'] > 1 else 'missed the last game')
        for it in (wire_data['items'].get(t) or []) if wire_data.get('mode') == 'curated' else []:
            if not it.get('player') or not it.get('status'):
                continue
            key, imp = cp._norm(it['player']), it.get('impact') or {}
            if key in seen:
                continue
            seen.add(key)
            more = [str(it['status']).lower()] + ([gone(sat[key])] if key in sat else [])
            if imp.get('adj'):
                more.append(f"≈{imp['adj']:g} pts")
            bits.append(f"{it['player']} ({', '.join(more)})")
        bits += [f"{r['name']} ({gone(r)}, no news found)" for r in w['rows'] if r['key'] not in seen]
        if bits:
            day = pd.Timestamp(w['date']).strftime(' (through the %b %d game)').replace(' 0', ' ') if w['rows'] else ''
            lines.append(f'<span class="inj"><b>{theme.esc(t)}{day}:</b> {theme.esc(", ".join(bits))}</span>')
    return f'<div class="lmove whorow">{theme.k("Who might be out")}<span class="injlist">{"".join(lines)}</span></div>' if lines else ''


def injury_row(wire_data, g, margin):
    """Game-card line: our projection adjusted for players reported out or doubtful (cbb_players)."""
    ha, hn = cp.team_adjustment(wire_data['items'], g['home'])
    aa, an = cp.team_adjustment(wire_data['items'], g['away'])
    if not (ha or aa) or pd.isna(margin):
        return ''
    who = '; '.join(f"{t} without {', '.join(n)} (≈{a:g} pts)" for t, a, n in ((g['away'], aa, an), (g['home'], ha, hn)) if a)
    adj = margin - ha + aa
    return (f'<div class="lmove">{theme.k("Injury adj.")}{theme.esc(who)} · our line '
            f'{theme.esc(ex.line_text(g["home"], g["away"], margin))} → <b>{theme.esc(ex.line_text(g["home"], g["away"], adj))}</b></div>')


def espn_dates(by_espn, back=6):
    """
    {team: [(Eastern date, UTC date 'YYYY-MM-DD'), ...]} for every D1 game on the slate from `back` days ago through the
    lookahead window, finished or not. Rest days for the tracking leans come from here, not the box scores: box scores
    can lag a day (Murray State at NC State, 2026-11-19, was missing) and are stamped in UTC, so a late game lands
    on the next day (Dylan, 2026-11-20).
    """
    out = {}
    for g in slate(back):
        et, utc = g['kick'].date(), g['start'].strftime('%Y-%m-%d')
        for name in (g['home'], g['away']):
            out.setdefault(name, set()).add((et, utc))
    return {k: sorted(v) for k, v in out.items()}

def _box_missing(box, by_espn):
    """{team: [Eastern dates]} of D1 games ESPN shows as final (yesterday and today) whose box score we don't have."""
    have = set(zip(box['team'], box['date'].astype(str))) if not box.empty else set()
    now = pd.Timestamp.now(tz='UTC')
    out = {}
    for g in slate(3):
        if not g['final'] or g['start'] < now - pd.Timedelta(days=3) or g['start'] + pd.Timedelta(hours=3.5) > now:
            continue
        for t in (g['home'], g['away']):
            if t in by_espn.values() and (t, g['start'].strftime('%Y-%m-%d')) not in have:
                out.setdefault(t, []).append(g['kick'].date())
    return out

def box_complete(box, by_espn):
    """
    Make sure every finished game is in the box scores (Dylan, 2026-11-20). If ESPN shows a final we don't have,
    re-pull the box scores now (at most every 30 minutes). Whatever is still missing after that (the source hasn't
    posted it yet) is returned so the cards can hold stat-based strategies for those teams and say why.
    """
    miss = _box_missing(box, by_espn)
    path = vm._cache('box2')
    if miss and (not os.path.exists(path) or time.time() - os.path.getmtime(path) > 1800):
        print(f'  Box scores missing for {len(miss)} teams that just played; re-pulling...')
        box = vm.fetch_box(force=True)
        miss = _box_missing(box, by_espn)
    if miss:
        print(f'  ! Box scores not posted yet: {", ".join(sorted(miss))}')
    return box, miss


def game_last(info, g):
    """
    Inputs for systems.cbb_track for this game: {team: (Eastern date of its previous game, turnovers forced per
    possession in that game or None)}. The turnover rate is used only when the box score of that same game is in
    (box dates are UTC, matched to ESPN's UTC date); otherwise that lean is skipped rather than using an older game.
    """
    day, out = g['kick'].date(), {}
    for t in (g['home'], g['away']):
        prev = [x for x in (info.get('espn_dates') or {}).get(t, []) if x[0] < day]
        box = (info.get('last') or {}).get(t)
        if prev:
            et, utc = prev[-1]
            tov = box[1] if box and str(box[0]) == utc else None
            out[t] = (et, tov)
        elif box and (day - box[0]).days > LOOKAHEAD_DAYS + 6:      # last game older than ESPN's window: rested
            out[t] = (box[0], None)
    return out


def upcoming_games(by_espn, focus):
    """Games on the next GAME_DAYS dates that include a P4 / Big East team."""
    days, today = [], datetime.now().date()
    espn_of = {t: e for e, t in by_espn.items()}
    for i in range(LOOKAHEAD_DAYS):
        day = today + timedelta(days=i)
        games = []
        for g in slate():
            if g['kick'].date() != day or (g['home'] not in focus and g['away'] not in focus):
                continue
            games.append({'game_id': g['game_id'], 'kick': g['kick'], 'home': g['home'], 'away': g['away'],
                          'home_espn': espn_of.get(g['home']), 'away_espn': espn_of.get(g['away']),
                          'neutral': g['neutral'], 'market': g['market'], 'tv': g['tv'], 'total': g['total'],
                          'opened_cbbd': g['opened'], 'score': g['score'], 'tbd': g.get('tbd', False),
                          'city': g.get('city'), 'state': g.get('state')})
        if games:      # a game with only its date set sits at midnight: list it after the day's timed games
            days.append((day, sorted(games, key=lambda g: g['kick'] + pd.Timedelta(hours=23, minutes=59) if g['tbd']
                                     else g['kick'])))
        if len(days) >= GAME_DAYS:
            break
    return days

# ==========================================
# 5. HTML
# ==========================================
_BADGE = {}


def _logo(team):
    """The team's badge (CBBD colors and abbreviation); None (initials) for teams outside D1."""
    if not _BADGE:
        s = lambda v: v if isinstance(v, str) else ''
        for r in vm.d1_teams().itertuples():
            _BADGE[r.team] = (s(getattr(r, 'abbr', '')), s(r.color), s(getattr(r, 'alt', '')))
    b = _BADGE.get(team)
    return theme.team_badge(f'cbb_{team}', b[0] or team, b[1], b[2]) if b else None


def _line_text(team, pts):
    return 'PICK' if pts < 0.25 else f'{theme.esc(team)} −{theme.spread_num(pts)}'


def _pill(c, games):
    spot, strong = vm.thresholds(games)
    return theme.signal_pill(c, spot, strong)


def _signal(c, games):
    spot, _ = vm.thresholds(games)
    return '' if c is None or c != c else 'BUY' if c < -spot else 'SELL' if c > spot else ''


def _when(g):
    return theme.kick_text(g['kick'], g.get('tbd', False))


def fetch_ap_ranks():
    """{team: AP rank} from the latest AP Top 25 this season (collegebasketballdata.com), cached CACHE_HOURS."""
    path = f'cbb_ap_{SEASON}.csv'
    if not os.path.exists(path) or datetime.now().timestamp() - os.path.getmtime(path) > CACHE_HOURS * 3600:
        rows = [r for r in vm.cbbd_get('/rankings', {'season': SEASON}) if r.get('pollType') == 'AP Top 25']
        if rows:
            latest = max(r['week'] for r in rows)
            pd.DataFrame([{'team': r['team'], 'rank': int(r['ranking'])} for r in rows if r['week'] == latest
                          and r.get('ranking')]).to_csv(path, index=False)
    if not os.path.exists(path):
        return {}
    df = pd.read_csv(path)
    return dict(zip(df['team'], df['rank']))


def build_markets(days, rating, names):
    """Kalshi win probability + spread liquidity per game, plus line history. Returns (rows, unmatched Kalshi names)."""
    lookup = {_norm(n): n for n in names}
    key = lambda label: KALSHI_CBB_ALIASES.get(label) or lookup.get(_norm(label))
    pairs = {frozenset((g['home'], g['away'])) for _, gs in days for g in gs}
    kalshi, unmatched = mk.kalshi_games('KXNCAAMBGAME', key, pairs)
    rows, hist = [], []
    for _, gs in days:
        for g in gs:
            kg = kalshi.get(frozenset((g['home'], g['away'])))
            posted = g['market'] if g['market'] == g['market'] else None      # home margin, positive = home favored
            if g.get('market_src'):
                posted = None            # Pinnacle's line is never logged as a CBBD first-seen / opening line
            spread = None
            if kg and posted is not None and abs(posted) >= 0.5:
                fav, dog = (g['home'], g['away']) if posted > 0 else (g['away'], g['home'])
                spread = mk.kalshi_spread(kg['event'], 'KXNCAAMBSPREAD', key, fav, abs(posted))
                if spread:
                    spread.update(fav=fav, dog=dog)
            k = mk.kalshi_view(kg, g['home'], g['away'])
            ours = g.get('proj', SCALE * (rating.get(g['home'], np.nan) - rating.get(g['away'], np.nan)) + (g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS)))
            rows.append({'game_id': g['game_id'], 'when': _when(g), 'home': g['home'], 'away': g['away'],
                         'ours': ours, 'posted': posted, 'kalshi': k, 'spread': spread})
            if not g['score']:
                hist.append({'game_id': g['game_id'], 'market': posted, 'kalshi': k and k['p_home']})
    firsts = mk.record_history('cbb', hist)
    # the opener is CollegeBasketballData's opening line, the one the strategies were backtested on (Dylan, 2026-11-24:
    # the first line our hourly check saw differed by 1+ point in 28% of games); first-seen only when it has none
    cbbd_open = {str(g['game_id']): g.get('opened_cbbd') for _, gs in days for g in gs}
    for row in rows:
        o = cbbd_open.get(str(row['game_id']))
        row['opened'] = o if o is not None and o == o else firsts.get(str(row['game_id']))
    return rows, sorted(n for n in unmatched if n)


STATE_CENTER = {      # rough state centers (lat, lon): travel is only a ballpark, to the nearest 50 miles
    'AL': (32.8, -86.8), 'AK': (64.2, -149.5), 'AZ': (34.2, -111.7), 'AR': (34.9, -92.4), 'CA': (37.2, -119.5),
    'CO': (39.0, -105.5), 'CT': (41.6, -72.7), 'DE': (39.0, -75.5), 'DC': (38.9, -77.0), 'FL': (28.6, -82.4),
    'GA': (32.7, -83.4), 'HI': (20.8, -156.3), 'ID': (44.4, -114.6), 'IL': (40.0, -89.2), 'IN': (39.9, -86.3),
    'IA': (42.1, -93.5), 'KS': (38.5, -98.4), 'KY': (37.5, -85.3), 'LA': (31.1, -92.0), 'ME': (45.3, -69.2),
    'MD': (39.0, -76.8), 'MA': (42.3, -71.8), 'MI': (44.3, -85.4), 'MN': (46.3, -94.3), 'MS': (32.7, -89.7),
    'MO': (38.4, -92.5), 'MT': (47.0, -109.6), 'NE': (41.5, -99.8), 'NV': (39.3, -116.6), 'NH': (43.7, -71.6),
    'NJ': (40.1, -74.7), 'NM': (34.4, -106.1), 'NY': (42.9, -75.5), 'NC': (35.6, -79.4), 'ND': (47.5, -100.5),
    'OH': (40.3, -82.8), 'OK': (35.6, -97.5), 'OR': (43.9, -120.6), 'PA': (40.9, -77.8), 'RI': (41.7, -71.5),
    'SC': (33.9, -80.9), 'SD': (44.4, -100.2), 'TN': (35.9, -86.4), 'TX': (31.5, -99.3), 'UT': (39.3, -111.7),
    'VT': (44.0, -72.7), 'VA': (37.5, -78.8), 'WA': (47.4, -120.5), 'WV': (38.6, -80.6), 'WI': (44.6, -89.9),
    'WY': (43.0, -107.5)}


def _miles(st_a, st_b):
    """Rough distance between two states' centers; None when either is unknown or they are the same state."""
    a, b = STATE_CENTER.get(st_a), STATE_CENTER.get(st_b)
    if not a or not b or st_a == st_b:
        return None
    import math
    p1, p2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    d = math.acos(min(1.0, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl))) * 3959
    return int(round(d / 50.0) * 50)


def schedule_facts(g, box):
    """
    Card row of plain schedule facts for an upcoming game (Dylan, 2026-12-03): days since each team's last game, where
    that game was and roughly how far that is (CBBD venue state, so only a ballpark), and a tag when it is the team's
    3rd game in 5 days. Facts only: nothing here is in the model, Best spots or any edge.
    """
    if g['score'] or box is None or box.empty or 'date' not in box:
        return ''
    day = pd.Timestamp(g['kick'].date())
    here = g.get('state')
    seen = {}
    for x in slate():                    # last game's venue, from the slate window (the past week)
        if x['final'] and x['score']:
            seen[(x['home'], x['kick'].date())] = seen[(x['away'], x['kick'].date())] = (x.get('city'), x.get('state'))
    parts = []
    for team in (g['away'], g['home']):
        d = pd.to_datetime(box.loc[box['team'] == team, 'date']).dt.normalize()
        d = d[d < day]
        if d.empty:
            continue
        last = d.max()
        rest = int((day - last).days) - 1
        third = int(((d >= day - pd.Timedelta(days=4))).sum()) >= 2
        gr.CBB_REST.setdefault(str(g.get('game_id') or g.get('gid') or ''), {})[team] = {'rest': rest, 'third_in_5': third}   # Research Assistant
        bit = f'<b>{theme.esc(team)}</b> {rest} rest day{"" if rest == 1 else "s"}'
        loc = seen.get((team, last.date()))
        if loc and loc[0]:
            mi = _miles(loc[1], here)
            bit += (f', last played in {theme.esc(loc[0])}, {theme.esc(loc[1] or "")}'.rstrip(', ')
                    + (f' (about {mi:,} mi away)' if mi else ' (same state)' if loc[1] and loc[1] == here else ''))
        if int(((d >= day - pd.Timedelta(days=4))).sum()) >= 2:
            bit += ' · <span class="gchip">3rd game in 5 days</span>'
        parts.append(bit)
    return f'<div class="lmove">{theme.k("Schedule")}{" · ".join(parts)}</div>' if parts else ''


def team_log(box, spreads, team):
    """A team's completed D1 games in date order, with the closing spread and ATS result."""
    out = []
    for g in box[box['team'] == team].sort_values('date').itertuples():
        home_team, spread = spreads.get(g.game_id, (None, None))       # spread: home perspective, negative = home favored
        line = None if spread is None or spread != spread else (spread if home_team == team else -spread)
        where = 'vs' if g.home == 1 else '@' if g.home == -1 else 'n'
        out.append(ex.log_row(g.date, g.opponent, where, g.pts, g.opp_pts, line))
    return out


def generate_html(power, metrics, days, info):
    sd = float(power['composite'].std())
    focus = power                                          # every D1 team (Dylan, 2026-11-17)
    p4set = set(power.loc[power['p4'], 'team'])
    grp = lambda t, c: f'{"P4" if t in p4set else "MM"} {c or "Independent"}'
    group_of = {t: grp(t, c) for t, c in zip(power['team'], power['conference'])}
    meta = {r.team: (r.espn_id, ('#' + r.color) if isinstance(r.color, str) and r.color and r.color.lower() not in ('ffffff', 'fff') else '')
            for r in power.itertuples()}
    rating = dict(zip(power['team'], power['composite']))
    comp = dict(zip(metrics['Team'], metrics['Composite'])) if not metrics.empty else {}
    games_played = dict(zip(metrics['Team'], metrics['G'])) if not metrics.empty else {}
    record = {r.Team: f'{r.W}-{r.L}' for r in metrics.itertuples()} if not metrics.empty else {}
    tiers = sorted({(grp(t, c).split(' ', 1)[0], c or 'Independent') for t, c in zip(power['team'], power['conference'])},
                   key=lambda x: (x[0] != 'P4', x[1]))
    conf_opts = [('P4', 'Power 4 + Big East'), ('MM', 'All other conferences')] + [(f'{t} {c}', c) for t, c in tiers]
    logo = _logo
    mild = 0.5

    # --- Power tab ---
    ranked = focus.sort_values('composite', ascending=False, na_position='last')
    rows = ''
    for i, r in enumerate(ranked.itertuples(), 1):
        c = comp.get(r.team)
        rows += (f'<tr data-group="{theme.esc(group_of.get(r.team, ""))}"><td class="rank">{i}</td>'
                 f'<td class="l">{theme.team_cell(r.team, logo(r.team), r.conference, r.team)}</td>'
                 f'<td class="muted">{record.get(r.team, "0-0")}</td>'
                 f'<td data-v="{r.composite}">{theme.rating_chip(r.composite, sd)}</td>'
                 f'<td class="muted" data-v="{r.rank}">{"" if pd.isna(r.rank) else int(r.rank)}</td>'
                 f'<td data-v="{"" if c is None else c}">{_pill(c, games_played.get(r.team, 0))}</td></tr>')
    top5 = [(r.team, logo(r.team), theme.rating_chip(r.composite, sd), r.conference) for r in ranked.head(5).itertuples()]
    fv = metrics[metrics['Team'].isin(set(focus['team']))] if not metrics.empty else metrics
    def flagged(sign):
        if fv.empty:
            return []
        hits = [r for r in fv.itertuples() if sign * r.Composite > vm.thresholds(r.G)[0]]
        hits.sort(key=lambda r: sign * -r.Composite)
        return [(r.Team, logo(r.Team), _pill(r.Composite, r.G), f'{r.W}-{r.L} · {r.Composite:+.2f}') for r in hits[:5]]
    early = 'Value metrics begin once teams have played 4 D1 games.' if fv.empty else ''
    s = info['scale']
    stats_txt = '; '.join(f'{n} D1 mean {m:.2f}, SD {d:.2f}' for n, (m, d) in s['stats'].items())
    unmatched = '; '.join(f'{k}: {", ".join(v)}' for k, v in s['unmatched'].items()) or 'none'
    blend = ' + '.join(s['stats']) or 'none'
    wts = s.get('weights', {})
    blend_w = ' + '.join(f'{k} ({wts.get(k, 1.0):.0%})' for k in s['stats']) or 'none'
    hist = info['history']
    conf_of = dict(zip(focus['team'], focus['conference']))
    moved, base = ex.movers(hist, focus['team'])
    movers_html = ex.movers_card(moved, base, lambda t: (t, logo(t), conf_of.get(t, '')), ex.tracking_since(hist))
    power_html = (
        ex.freshness_bar(info['freshness'])
        + f'<div class="grid3">{theme.summary_card("Top 5 power ratings", top5)}{movers_html}'
        f'{theme.summary_card("Unluckiest teams", flagged(-1), early or "Record · wins under expectation (W − xW).")}'
        f'{theme.summary_card("Luckiest teams", flagged(1), early or "Record · wins over expectation (W − xW).")}</div>'
        f'<div class="sechead"><h2>Power ratings</h2>'
        f'{theme.filter_bar("power-conf", "power-table", "Conference", conf_opts, "Click a column to sort")}</div>'
        + theme.table('power-table', [('#', ''), ('Team', 'l'), ('Record', ''), ('Rating', ''), ('D1 Rk', 'opt'),
                                      ('Luck', '')], rows)
        + theme.method_note(
            f'<b>Rating</b> is points above or below an average Division I team (0.0); the gap between two teams is the '
            f'projected margin at a neutral site. It is AlphaPoint\'s own model of each team\'s offense, defense and pace, '
            f'built from every Division I box score and adjusted for opponent. Each team starts from last season, adjusted '
            f'for who left and who transferred in. In a test on the 2025-26 season our lines came within about half a point '
            f'of the closing line\'s accuracy (average miss 11.8 vs 11.4 points). '
            f'<b>Biggest movers</b> compares today\'s rating with the one saved about a week earlier. Click any team for '
            f'its page.'))

    # --- Value tab ---
    if fv.empty:
        value_html = ('<div class="sechead"><h2>Wins over expectation</h2></div>'
                      f'<div class="card summary"><p class="empty">The {SEASON - 1}-{str(SEASON)[2:]} season hasn\'t produced enough '
                      f'games yet. Value metrics appear once teams have played {vm.MIN_GAMES} Division I games, usually by '
                      'mid-November.</p></div>')
    else:
        rows = ''
        for r in fv.sort_values('Composite').itertuples():
            conf_name = power.loc[power['team'] == r.Team, 'conference'].iloc[0]
            close = f'{r.Close_W}-{r.Close_L}'
            close_cls = 'num pos' if r.Close_L - r.Close_W >= 3 else 'num neg' if r.Close_W - r.Close_L >= 3 else 'num'
            rows += (f'<tr data-group="{theme.esc(group_of.get(r.Team, ""))}">'
                     f'<td class="l">{theme.team_cell(r.Team, logo(r.Team), conf_name, r.Team)}</td>'
                     f'<td class="muted">{r.G}</td><td>{r.W}-{r.L}</td>'
                     f'{theme.num_td(r.Pyth_xW, "{:.1f}", "muted")}{theme.diff_td(r.Pyth_Diff, mild)}'
                     f'{theme.num_td(r.Shoot_xW, "{:.1f}", "muted")}{theme.diff_td(r.Shoot_Diff, mild)}'
                     f'{theme.num_td(r.Veg_xW, "{:.1f}", "muted")}{theme.diff_td(r.Veg_Diff, mild)}'
                     f'<td class="{close_cls}" data-v="{r.Close_W - r.Close_L}">{close}</td>'
                     f'{theme.num_td(r.Opp3P_Luck, "{:+.1f}", "num muted")}'
                     f'{theme.diff_td(r.Composite, mild)}<td>{_pill(r.Composite, r.G)}</td></tr>')
        value_html = (
            f'<div class="sechead"><h2>Wins over expectation</h2>'
            f'{theme.filter_bar("value-conf", "value-table", "Conference", conf_opts, "Negative = unlucky")}</div>'
            + theme.table('value-table', [('Team', 'l'), ('G', 'opt'), ('W-L', ''), ('Margin xW', 'opt'), ('Margin W−xW', ''),
                                          ('Shooting xW', 'opt'), ('Shooting W−xW', 'opt'), ('Vegas xW', 'opt'), ('Vegas W−xW', 'opt'),
                                          ('Close W-L', 'opt'), ('Opp 3P% vs avg', 'opt'), ('Composite', ''), ('Luck', '')], rows)
            + theme.method_note(
                f'D1-vs-D1 games only. <b>Margin</b>: Pythagorean expected wins from points scored and allowed (exponent '
                f'{vm.PYTHAG_EXP:g}); winning more than the margin supports usually means close-game luck. <b>Shooting</b>: each '
                f'game replayed with expected 3-point and free-throw shooting (opponent 3P% set to the D1 average, since '
                f'defenses barely control it; own 3P% and FT% set to the team\'s season rates). <b>Vegas</b>: wins vs. what the '
                f'spreads implied. <b>Close W-L</b>: games decided by {vm.CLOSE_MARGIN} or fewer points or in overtime. '
                f'<b>Opp 3P% vs avg</b>: how far opponents\' 3-point shooting has run above (+) or below (−) the D1 average. '
                f'Composite = average of Margin, Shooting and Vegas. Unlucky / Lucky thresholds grow with games played '
                f'(at least {vm.SPOT_MIN:g} / {vm.STRONG_MIN:g} wins, or {vm.SPOT_RATE:.0%} / {vm.STRONG_RATE:.0%} of games).'))

    # --- Games tab ---
    sections, spots, panels, features, plog = '', [], {}, [], []
    focus_set = set(focus['team'])
    all_src = power.set_index('team')[list(s['stats'])].to_dict('index')     # each source's rescaled rating (logged)
    # Confidence only counts sources with real weight: one still ramping in (a few games of data) is noisy
    trusted = [c for c in s['stats'] if s.get('weights', {}).get(c, 1.0) >= 0.25 * SOURCE_WEIGHTS.get(c, 1.0)]
    by_src = {t: {c: v[c] for c in trusted} for t, v in all_src.items()}
    # Research Assistant coverage (Dylan, 2026-11-22: 'please enhance the coverage'): P4 / Big East games, plus any game
    # with a top-RA_TOP team in our ratings or on national TV (was P4 / Big East only: often a single flagged game a day)
    top_ra = set(sorted(rating, key=lambda t: -rating[t] if rating[t] == rating[t] else 0)[:RA_TOP])
    fx.college_game_of_the_day(days, info['featured'], rating, p4set)
    ra_scope = set()
    # Dylan, 2026-12-14: 20+ point games are skipped all season EXCEPT the NCAA tournament, where every game is
    # researched (and gets the Power 4 'must have notes' treatment in gap_todo.power_missed)
    ncaa_ids = set()
    for day, games in days:
        cards = ''
        for g in games:
            if {g['home'], g['away']} & (p4set | top_ra) or g.get('tv') or g.get('ncaa'):
                ra_scope.add(g['game_id'])
            if g.get('ncaa'):
                ncaa_ids.add(g['game_id'])
            h_r, a_r = rating.get(g['home'], np.nan), rating.get(g['away'], np.nan)
            margin = g.get('proj', SCALE * (h_r - a_r) + (g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS)))   # blended per-source line
            pre = ex.pregame_line('cbb', g['game_id'], g['home'], g['away']) if g['score'] else None
            if pre is not None:     # finished game: our line as logged before tip-off, not one rebuilt from post-game ratings
                margin = pre
            pm = theme.round_half(margin)
            proj = '—' if pd.isna(pm) else _line_text(g['home'] if pm >= 0 else g['away'], abs(pm))
            mkt = (('Not posted yet' if not g.get('score') else '—') if pd.isna(g['market'])   # same wording as NFL / CFB
                   else _line_text(g['home'] if g['market'] >= 0 else g['away'], abs(g['market'])))
            if g.get('market_src') and not pd.isna(g['market']):
                mkt += f' ({g["market_src"]})'          # CBBD has no line for this game: Pinnacle's, labeled
            mk_t = np.nan if g.get('market_src') else g['market']        # tested strategies / Best spots / priced value: CBBD lines only
            side = lambda t, rt, eid: {'name': t, 'logo': logo(t), 'rating': rt, 'sd': sd,
                                       'key': t if t in focus_set else None,
                                       'signal': _pill(comp.get(t), games_played.get(t, 0)),
                                       'color': meta.get(t, (None, ''))[1]}
            when = 'Time TBD' if g.get('tbd') else g['kick'].strftime('%I:%M %p').lstrip('0') + ' ET'
            # Pop-up card (Dylan, 2026-11-30, same as NFL): Full details = Research Assistant, sharp market, line, the rest
            line_html = ex.line_move(info['opened'].get(g['game_id']), g['market'], pm, g['home'], g['away'], 'Opened')
            big = ex.lopsided(g['market'], margin)
            move = ex.rating_confidence(by_src.get(g['home'], {}), by_src.get(g['away'], {}),
                                        g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS), big)
            move += injury_row(info['wire'], g, margin)
            v2 = cm2.line(info.get('v2'), g['home'], g['away'], g['neutral'])
            held = {t: d for t, d in (info.get('box_missing') or {}).items() if t in (g['home'], g['away'])}
            if held:      # a team's latest game isn't in the stats yet: hold every stat-based strategy for this game
                sysl = []
            else:
                sysl = sy.cbb(cm2.season_day(g['kick'].date(), SEASON), v2, info['opened'].get(g['game_id']), mk_t,
                              g['home'], g['away'], bool(g['score']))
                sysl += sy.cbb_3p(info.get('p3') or {}, mk_t, g['home'], g['away'], bool(g['score']))
                sysl += sy.cbb_track(game_last(info, g), g['kick'].date(), mk_t, g['home'], g['away'], bool(g['score']))
            t_ours = info['total_fn'](g['home'], g['away'], g['neutral']) if info.get('total_fn') else np.nan
            if not g['score']:
                tcard.remember('cbb', g['game_id'], info.get('total_fn'), g['home'], g['away'], g['home'], g['away'], g['neutral'],
                               g.get('total'), ex.first_total('cbb', g['game_id'], g.get('total')), info.get('pace'))
            nh = None if g['score'] else gr.lean_hold('cbb', g['game_id'], g['home'], g['away'], g['home'], g['away'], {})
            # the Best spots entry first, so the card's Strategies row can carry its Fair Line Value line too
            sp = ex.spot('CBB', 'cbb.html#games', g['kick'], g['away'], g['home'], margin, mk_t, [],
                         [(t, _signal(comp.get(t), games_played.get(t, 0))) for t in (g['away'], g['home'])],
                         info['opened'].get(g['game_id']), big, tbd=bool(g.get('tbd')), key='cbb', total=(t_ours, g.get('total')),
                         gid=g['game_id'], ctx={'p4': g['home'] in p4set or g['away'] in p4set}, systems=sysl,
                         feat={'key': 'cbb', 'home_key': g['home'], 'away_key': g['away'], 'held': bool(held),
                               'p4': g['home'] in p4set or g['away'] in p4set,
                               'marquee': next(iter(info['featured'].get(g['game_id']) or []), None),
                               'tv': g.get('tv') or None}, hold=nh)
            if held:
                move += sy.hold_row({t: [x.strftime('%b %d').replace(' 0', ' ') for x in d] for t, d in held.items()},
                                    theme.esc, theme.k)
            else:
                move += sy.tag_html(sysl, theme.esc, sy.flv_items('cbb', (sp or {}).get('priced'), (sp or {}).get('flags')),
                                    k=theme.k, ctx={
                    'opened': info['opened'].get(g['game_id']), 'market': g['market'],
                    'open_total': ex.first_total('cbb', g['game_id'], g.get('total')), 'total': g.get('total')}, hold=nh)
            pr = '' if big or g['score'] else val.card_row('cbb', margin, mk_t, g['home'], g['away'], info['val_live'])
            pr += '' if g['score'] else tot.card_row('cbb', t_ours, g.get('total', np.nan))
            hfa_all = g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS)
            move += ex.why_row([('Ratings', margin - hfa_all), ('Home court', 0.0 if g['neutral'] else HFA_POINTS),
                                ('Crowd', (g.get('crowd') or {}).get('adj'))] + list(g.get('spot_parts') or []),
                               margin, g['market'], g['home'], g['away'], lead=pr,
                               note='' if g['score'] else ex.LOPSIDED_NOTE if big else ex.NO_EDGE)
            sched_html = schedule_facts(g, info['results'][0])      # first: it also hands rest days to the Research Assistant
            ra_html = odds_html = blurb = ''
            if not big or g.get('ncaa'):
                ra_html = gr.card_row('cbb', g['game_id'], margin, g['market'], g['home'], g['away'], g['home'], g['away'],
                                      bool(g['score']), sharp=(info.get('sharp') or {}).get(frozenset((g['home'], g['away']))),
                                      wire_items=info['wire'].get('items'), opened=info['opened'].get(g['game_id']))
                blurb = gr.blurb('cbb', g['game_id'], margin, g['market'], bool(g['score']), kick=g['kick'],
                                 teams=((g['away'], g['away']), (g['home'], g['home'])) if g['game_id'] in ra_scope else (),
                                 power=bool({g['home'], g['away']} & p4set) or bool(g.get('ncaa')))
            if not blurb and not g['score'] and not g.get('tbd') and g['kick'] > pd.Timestamp.now(tz='America/New_York'):
                blurb = '<div class="gwhen">The Research Assistant looked at the total for this game.</div>' if ra_html else gr.no_notes('We skip games where one team is favored by 20 or more points.' if big and not g.get('ncaa') else
                                    'We cover power-conference teams, our top 100 teams and national TV games.'
                                    if g['game_id'] not in ra_scope else '')
            if not g['score']:
                move += ex.injury_card_row(info['wire'].get('items') if info['wire'].get('mode') == 'curated' else {},
                                           g['away'], g['home'], sport='cbb')
                odds_html = oa.sharp_row((info.get('sharp') or {}).get(frozenset((g['home'], g['away']))),
                                         str, info.get('odds_fetched'), theme.k, theme.esc)
            move = ra_html + odds_html + line_html + tcard.details('cbb', g['game_id']) + move
            move += sched_html
            facts = ('' if g['score'] else whos_out_row(g, info['who'], info['wire'])) + line_html + odds_html + sched_html
            mprof = info['mu_prof']
            if g['home'] in mprof and g['away'] in mprof:
                move += mu.card_row(g['game_id'], mu.headline(mprof, mu.BASKETBALL_CATS, g['away'], g['home'], str))
                panels[g['game_id']] = mu.panel(
                    g['away'], g['home'], str, mprof, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES, info['mu_games'], _when(g),
                    ex.line_text(g['home'], g['away'], pm) if not pd.isna(pm) else '',
                    mu.pace_line(info['mu_units'], g['away'], g['home'], str))
            venue = 'Neutral site' if g['neutral'] else ' · '.join(
                x for x in (crowd.describe(g.get('crowd'), HFA_POINTS), sit.describe(g.get('spot_parts') or [])) if x)
            card = theme.game_card(when, venue,
                                   side(g['away'], a_r, g['away_espn']), side(g['home'], h_r, g['home_espn']),
                                   proj, mkt, g['score'], theme.edge_text(pm, g['market'], g['home'], g['away']),
                                   move=move, gid=g['game_id'], popup=True, blurb=blurb, facts=facts, total=tcard.front('cbb', g['game_id']),
                                   group=f'{group_of.get(g["home"], "MM Non-D1")}|{group_of.get(g["away"], "MM Non-D1")}')
            cards += card
            reasons = info['featured'].get(g['game_id'])
            if reasons:
                has_mu = g['home'] in mprof and g['away'] in mprof
                head = mu.headline(mprof, mu.BASKETBALL_CATS, g['away'], g['home'], str) if has_mu else None
                d = {'sport': 'cbb', 'kick': g['kick'], 'game_id': g['game_id'], 'away': g['away'], 'home': g['home'], 'neutral': g['neutral'],
                     'reasons': reasons, 'away_rank': info['ranks'].get(g['away']), 'home_rank': info['ranks'].get(g['home']),
                     'when': _when(g), 'ours': margin, 'market': g['market'], 'opened': info['opened'].get(g['game_id']),
                     'confidence': ex.confidence_level(by_src.get(g['home'], {}), by_src.get(g['away'], {}),
                                                       g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS), big),
                     'lopsided': big, 'mismatch': head[0] if head else None,
                     'signals': {t: (_signal(comp.get(t), games_played.get(t, 0)), comp[t]) for t in (g['away'], g['home'])
                                 if comp.get(t) is not None},
                     'injuries': {t: fx.injuries(info['wire'], t) for t in (g['away'], g['home'])},
                     'hold': nh, 'proven_sides': sy.proven_sides('cbb', sp), 'partly': gr.partly('cbb', g['game_id'])}
                grid = (mu.panel(g['away'], g['home'], str, mprof, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES,
                                 info['mu_games'], extra=mu.pace_line(info['mu_units'], g['away'], g['home'], str),
                                 head=False) if has_mu else '')
                features.append(fx.card(d, card, grid, fx.notes(d)))
            hfa_g = g.get('hfa', 0.0 if g['neutral'] else HFA_POINTS)
            plog.append({'game_id': g['game_id'], 'kickoff': g['kick'], 'home': g['home'], 'away': g['away'],
                         'neutral': g['neutral'], 'ours': margin, 'market': g['market'],
                         'opened': info['opened'].get(g['game_id']),
                         'confidence': ex.confidence_level(by_src.get(g['home'], {}), by_src.get(g['away'], {}), hfa_g, big),
                         'flags': (['news'] if ex.news_move(info['opened'].get(g['game_id']), g['market']) else [])
                                  + (['lopsided'] if big else []) + (['pinnacle_market'] if g.get('market_src') else []),
                         'sources': {**ex.source_lines(all_src.get(g['home'], {}), all_src.get(g['away'], {}), hfa_g),
                                     **({cm2.SHADOW_LABEL: v2} if v2 is not None else {}),   # logged, never blended
                                     **({HS_SHADOW_LABEL: round(HS_SHADOW[g['home']] - HS_SHADOW[g['away']] + hfa_g, 2)}
                                        if g['home'] in HS_SHADOW and g['away'] in HS_SHADOW else {})},
                         'hfa': hfa_g - g.get('spots', 0.0),      # logged home edge = base + crowd (calibrate.py); spots below
                         'context': {'scale': SCALE, 'crowd': g.get('crowd'), 'gap_verdict': gr.verdict('cbb', g['game_id']),
                                     'track': [[x['key'], x['side']] for x in sysl if x.get('tracking')] or None,
                                     'total': [None if t_ours != t_ours else round(t_ours, 1),
                                               None if g.get('total') != g.get('total') else g.get('total')], 'spots': g.get('spot_parts') or None, 'signals': {t: s for t in (g['away'], g['home'])
                                                 if (s := _signal(comp.get(t), games_played.get(t, 0)))},
                                     'mu_side': mu.headline_side(mprof, mu.BASKETBALL_CATS, g['away'], g['home'])
                                     if g['home'] in mprof and g['away'] in mprof else None}})
            spots.append(sp)
        sections += (f'<div class="sechead"><h2>{day.strftime("%A, %b %d").replace(" 0", " ")}</h2>'
                     f'<span class="hint">{len(games)} game{"" if len(games) == 1 else "s"}</span></div>'
                     f'<div class="games">{cards}</div>')
    ex.write_spots('cbb', spots)
    ex.log_projections('cbb', plog)
    now = pd.Timestamp.now(tz='America/New_York')
    gr.CBB_RECENT = gr.cbb_recent(sorted({t for p in plog if pd.Timestamp(p['kickoff']) > now and p['game_id'] in ra_scope
                                          for t in (p['home'], p['away'])}), info['wire'].get('items'))
    gr.write_candidates('cbb', [{'gid': str(p['game_id']), 'kick': p['kickoff'], 'home': p['home'], 'away': p['away'],
                                 'home_name': p['home'], 'away_name': p['away'], 'ours': p['ours'], 'market': p['market'],
                                 'opened': p.get('opened'), 'power': bool({p['home'], p['away']} & p4set) or p['game_id'] in ncaa_ids,
                                 'sources': {k: v for k, v in (p.get('sources') or {}).items() if '(shadow)' not in k}}
                                for p in plog if pd.Timestamp(p['kickoff']) > now
                                and ('lopsided' not in p['flags'] or p['game_id'] in ncaa_ids)
                                and p['game_id'] in ra_scope],   # Research Assistant coverage: see ra_scope above
                      wire=info['wire'].get('items'), sharp=info.get('sharp'))          # with player values attached (injuries in points)
    featured_html = fx.tab(''.join(features), ('Featured games', 'Top 25 clashes, upset watch and the Game of the Day, next three game days'),
                           'No ranked-vs-ranked or upset-watch games in the next three game days.')
    games_html = (
        theme.filter_bar('games-conf', 'cbb-games', 'Conference', conf_opts, 'Either team in it', default='P4')
        + '<div id="cbb-games">' + (sections or '<p class="hint">No Division I games in the next three weeks.</p>') + '</div>'
        + theme.method_note(
            f'The next {GAME_DAYS} game days, every Division I game (filter by conference above). <b>Projected</b> is the composite rating gap '
            f'plus the home team\'s home-court advantage, rounded to a half point. Home court is worth {HFA_POINTS:g} points '
            f'with a typical crowd for these games and grows with the crowd the home team usually draws, shown at the top of '
            f'each card. Neutral sites get none. Senior night, a visitor on a long road trip and a big climb in altitude add a '
            f'little to the home side. <b>Market</b> '
            f'is the posted sportsbook spread (via collegebasketballdata.com) when one exists. <b>Gap</b> is how far our line is from the market, shown as the '
            f'side our number favors; gaps of {theme.EDGE_STRONG:g}+ points are highlighted. {theme.EDGE_NOTE} Opponents outside Division I have no rating. '
            f'<b>Line</b> shows the opening spread and where it is now, and whether the market has moved '
            f'toward our number or away from it.'))

    # --- Markets tab (games with a Kalshi market) ---
    market_rows = [r for r in info['market_rows'] if r['kalshi']]
    for row in market_rows:
        row['home_logo'], row['away_logo'] = logo(row['home']), logo(row['away'])
    markets_html = (mk.markets_tab(market_rows, 'Upcoming') if market_rows else
                    '<div class="sechead"><h2>Markets</h2></div><p class="hint">Kalshi hasn\'t listed these games yet. '
                    'Its college basketball markets usually open a day or two before tip-off.</p>')

    # --- Injury Wire tab ---
    wire_games = [{'away': g['away'], 'home': g['home'], 'when': _when(g)} for _, gs in days for g in gs
                  if g['home'] in p4set or g['away'] in p4set]       # news is scanned for Power 4 + Big East games
    injury_html = theme.injury_tab(
        wire_games, info['wire'], lambda t: (t, logo(t)),
        'College basketball has no official injury reports, so items come from recent news coverage of each Power 4 '
        'and Big East team, plus every team they play in the next two days. Where a report names a player, we show an '
        'estimate of what he is worth to his team per game (from his production this season and last), and game cards '
        'show our line adjusted for players reported out or doubtful.')

    # --- Team pages ---
    trend = ex.series(hist)
    vrow = {r.Team: r for r in metrics.itertuples()} if not metrics.empty else {}
    teams = {}
    for i, r in enumerate(ranked.itertuples(), 1):
        v = vrow.get(r.team)
        mets = [('Margin', v.Pyth_Diff), ('Shooting', v.Shoot_Diff), ('Vegas', v.Veg_Diff), ('Composite', v.Composite)] if v else []
        teams[r.team] = ex.team_entry(r.team, r.conference, logo(r.team), r.composite, sd, r.rank,
                                      record.get(r.team, '0-0'), _pill(comp.get(r.team), games_played.get(r.team, 0)),
                                      mets, trend.get(r.team), team_log(*info['results'], r.team))

    page = theme.render_page(
        title='AlphaPoint CBB Dashboard', league='CBB', headline='CBB Power & Value',
        meta_items=[('Season', f'{SEASON - 1}-{str(SEASON)[2:]}'), ('Updated', datetime.now().strftime('%b %d, %I:%M %p'))],
        tabs=[('power', 'Power Ratings', power_html), ('featured', 'Featured', featured_html), ('value', 'Value Metrics', value_html),
              ('games', 'Games', games_html),
              ('injuries', 'Injury Wire', injury_html)],
        footer='AlphaPoint Sports · Data: collegebasketballdata.com, '
               'Not financial or gambling advice',
        extra=ex.team_modal(teams) + mu.templates(panels))
    theme.write_outputs(page, HTML_OUTPUT, SHARE_OUTPUT, 'CBB_NO_BROWSER')


# ==========================================
# 6. MAIN
# ==========================================
def load_sharp(days, teams):
    """Pinnacle (The Odds API) for the upcoming games: (odds file contents, {frozenset(teams): sharp line}, backup lines)."""
    # sharp market (Pinnacle first seen -> now), The Odds API, budget-scheduled (odds_api.py)
    mascots = dict(zip(teams['team'], teams['mascot'].fillna(''))) if 'mascot' in teams else {}
    kicks = [g['kick'] for d in days for g in d[1] if not g['score']] if days and isinstance(days[0], tuple) else []
    odds = oa.load('cbb', kicks=kicks)
    alias = {'Little Rock': ['Arkansas-Little Rock Trojans'], 'Southeast Missouri State': ['SE Missouri St Redhawks'],
             'American University': ['American Eagles'], 'Cal State Bakersfield': ['CSU Bakersfield Roadrunners'],
             'Cal State Fullerton': ['CSU Fullerton Titans'], 'Cal State Northridge': ['CSU Northridge Matadors'],
             'California Baptist': ['Cal Baptist Lancers'], 'Florida International': ["Florida Int'l Golden Panthers"],
             'Purdue Fort Wayne': ['Fort Wayne Mastodons'], 'Grand Canyon': ['Grand Canyon Antelopes'],
             'IU Indianapolis': ['IUPUI Jaguars'], 'Long Island University': ['LIU Sharks'],
             'Long Beach State': ['Long Beach St 49ers'], 'Loyola Maryland': ['Loyola (MD) Greyhounds'],
             'Northern Colorado': ['N Colorado Bears'], 'UT Martin': ['Tenn-Martin Skyhawks'],
             'Grambling': ['Grambling St Tigers'], "Mount St. Mary's": ["Mt. St. Mary's Mountaineers"],
             'Nicholls': ['Nicholls St Colonels'], 'Sam Houston': ['Sam Houston St Bearkats'],
             'Texas A&M-Corpus Christi': ['Texas A&M-CC Islanders'], 'Kansas City': ['UMKC Kangaroos']}   # Odds API names
    cbb_match = oa.name_matcher({t: [t, f'{t} {(mascots or {}).get(t, "")}'.strip()] + alias.get(t, [])
                                 for t in teams['team']}, mascots)
    sharp = oa.sharp_lines(odds, cbb_match)
    oa.report_unmatched(odds, cbb_match, 'CBB')          # '  !' lines reach the digest's Health section
    print(f"  Sharp market (Pinnacle): {len(sharp)} of {len(odds.get('events') or [])} games matched, "
          f"fetched {odds.get('fetched') or 'never'}")
    return odds, sharp, oa.fallback_lines(odds, cbb_match, 'cbb')


def pinnacle_fallback(days, books):
    """
    CBBD has no book line for some upcoming games (small schools, early in the day) while Pinnacle (or DraftKings / FanDuel) does: show theirs
    as the market, labeled on the card (g['market_src']). It is not CBBD's opener (opened stays empty) and the tested
    strategies, Best spots and priced value keep to CBBD lines only. Returns how many games got one.
    """
    n = 0
    for _, gs in days:
        for g in gs:
            if g['score'] or g['market'] == g['market'] and g['market'] is not None:
                continue
            s = (books or {}).get(frozenset((g['home'], g['away'])))
            hp = (s or {}).get('now', (None,))[0]
            if hp is None:
                continue
            g['market'] = -float(hp) if s.get('home') == g['home'] else float(hp)       # home margin, positive = home favored
            g['market_src'], g['opened'] = s['book'], None
            n += 1
    return n


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print('\n' + '█' * 80)
    print(f'  ALPHAPOINT SPORTS — CBB DASHBOARD  |  {SEASON - 1}-{str(SEASON)[2:]}')
    print('█' * 80)

    print('\n[1/4] Teams, box scores & power ratings...')
    teams = vm.d1_teams()
    box = vm.fetch_box()
    box, missing = box_complete(box, {str(e).split('.')[0]: t for t, e in zip(teams['team'], teams['espn_id']) if pd.notna(e)})
    # last season's final ratings: committed cbb_prior_{season}.json, else built once from last season's cached box scores
    prev = f'cbbv_box2_{SEASON - 1}.csv'
    prior = cm.load_prior(SEASON, pd.read_csv(prev) if os.path.exists(prev) else None,
                          set(teams['team']), cbbd_get=vm.cbbd_get)      # adjusted for roster turnover
    model = cm.fit(box, set(teams['team']), prior=prior) if (prior or not box.empty) else None
    model_v2 = cm2.model(box, set(teams['team']), SEASON)      # shadow + Best spots system only, not in the blend
    print(f"  AlphaPoint CBB model v2: {model_v2['teams']} teams, season day {model_v2['day']}." if model_v2
          else f'  ! AlphaPoint CBB model v2: no {cm2.PARAMS.format(season=SEASON)} or no data')
    sources, unmatched, weights = load_sources(teams, model)
    CONF_OF.update(zip(teams['team'], teams['conference']))
    if MODEL_LABEL in sources and CONF_ADJ:     # the model's ratings carry the conference adjustment too
        sources[MODEL_LABEL] = {t: v + CONF_ADJ.get(CONF_OF.get(t), 0.0) for t, v in sources[MODEL_LABEL].items()}
    power, scale = build_power(teams, sources, unmatched, weights)
    scale['weights'] = weights
    for src, names in scale['unmatched'].items():
        print(f'  ! {src} names not matched: {", ".join(names)}')
    print(f"  D1 teams: {len(power)} ({int(power['p4'].sum())} Power 4 + Big East)")

    print('[2/4] Value metrics...')
    metrics = vm.run()
    print(f'  {len(metrics)} teams with {vm.MIN_GAMES}+ D1 games.')

    print('[3/4] Upcoming games (CollegeBasketballData)...')
    by_espn = {str(e).split('.')[0]: t for t, e in zip(teams['team'], teams['espn_id']) if pd.notna(e)}
    days = upcoming_games(by_espn, set(power['team']))
    print(f'  {sum(len(g) for _, g in days)} games over {len(days)} days'
          + (f" ({', '.join(d.strftime('%b %d') for d, _ in days)})" if days else ''))
    src_cols = power.set_index('team')[list(scale['stats'])].to_dict('dict')
    he = crowd.HomeEdge('cbb', CROWD_SLOPE)
    print(f'  Home edge: {HFA_POINTS:g} for a typical crowd (~{he.typical or 0:,.0f}), {he.slope:g} points per doubling; '
          f'{len(he.expected)} home teams with crowds.')
    sit_eng = sit.CbbSpots(sit.cbb_log(), [g for _, gs in days for g in gs])
    for _, gs in days:
        for g in gs:
            g['hfa'], g['crowd'] = he.for_game(g['home'], HFA_POINTS, g['neutral'])
            g['spots'], g['spot_parts'] = sit_eng.for_game(g)          # senior night, visitor's road trip, altitude
            g['hfa'] += g['spots']
            g['proj'] = project_line(g['home'], g['away'], g['neutral'], src_cols, weights, model, scale, g['hfa'])
    n_sp = sum(1 for _, gs in days for g in gs if g['spot_parts'])
    print(f'  Game situations: {n_sp} games with a senior night, road trip or altitude adjustment.')

    print('[4/4] Markets, Injury Wire & dashboard...')
    odds, sharp, books = load_sharp(days, teams)
    n_pin = pinnacle_fallback(days, books)
    if n_pin:
        print(f'  Pinnacle, DraftKings or FanDuel used as the market for {n_pin} games CollegeBasketballData has no line for.')
    rating = dict(zip(power['team'], power['composite']))
    market_rows, unmatched_k = build_markets(days, rating, teams['team'])
    print(f"  Kalshi prices for {sum(1 for r in market_rows if r['kalshi'])} of {len(market_rows)} games.")
    focus_set = set(power.loc[power['p4'], 'team'])        # Power 4 + Big East: the injury news scan stays on these
    unmatched_k = [n for n in unmatched_k if n]
    if unmatched_k:
        print(f'  Kalshi names not matched (mostly small schools): {len(unmatched_k)}')

    day_key = int(datetime.now().strftime('%Y%m%d'))
    mascots = dict(zip(teams['team'], teams['mascot'].fillna(''))) if 'mascot' in teams else {}
    soon = {t for _, gs in days[:2] for g in gs if g['home'] in focus_set or g['away'] in focus_set
            for t in (g['away'], g['home'])}                  # opponents of Power 4 + Big East teams in the next 2 days
    cands = wire.cbb_candidates(day_key, [(g['away'], g['home']) for _, gs in days for g in gs
                                          if g['home'] in focus_set or g['away'] in focus_set], mascots, focus_set | soon)
    try:
        pvals = cp.player_values()
    except Exception as e:
        print(f'  ! player values unavailable: {e}')
        pvals = pd.DataFrame(columns=['team', 'name', 'key', 'value', 'mpg', 'games', 'team_games'])
    wire.hoops_filter(cands, {t: cp.roster(pvals, t, n=15) for t in cands['teams']})   # drop football / women's news
    for team, d in cands['teams'].items():
        d['roster'] = cp.roster(pvals, team)          # names, minutes and value, for the curation step
    wire.write_candidates('cbb', cands)
    wire_data = wire.load_wire('cbb', day_key, cands)
    cp.annotate(wire_data['items'], pvals)
    try:                            # the same player file the Research Assistant keeps: no extra calls
        who = whos_out(pvals, gr._cbb_player_games(vm.SEASON))
    except Exception as e:
        print(f"  ! who's out row unavailable: {type(e).__name__} {e}")
        who = {}
    print(f"  Who's out: {sum(1 for w in who.values() if w['rows'])} of {len(who)} teams had a regular miss their last game.")
    for m in wire_data['movers']:
        cp.annotate({m.get('team'): [m]}, pvals)
    print(f"  Player values: {len(pvals)} players; {sum(1 for its in wire_data['items'].values() for i in its if i.get('impact'))} wire items with an impact estimate.")
    print(f"  Injury Wire: {sum(len(v) for v in wire_data['items'].values())} items ({wire_data['mode']}).")

    hist = ex.snapshot_ratings('cbb', rating)
    ex.snapshot_sources('cbb', power, 'team', list(scale['stats']))
    sp = vm.fetch_spreads()
    spreads = {gid: (h, s) for gid, h, s in zip(sp['game_id'], sp['home_team'], sp['spread'])}
    tr_detail = (ex.fetched(f'cbb_teamrankings_{SEASON}.html') if 'TeamRankings' in sources
                 else ('waiting for this season', True))
    freshness = [('TeamRankings', *tr_detail)] if USE_RESTRICTED else []
    if 'Haslametrics' in sources:
        hw = weights['Haslametrics'] / SOURCE_WEIGHTS.get('Haslametrics', 1.0)
        freshness.append(('Haslametrics', f"weight {hw:.0%}" + (f", full at {MODEL_FULL_GAMES} games" if hw < 1 else ''), True))
    if 'Torvik preseason' in sources:
        freshness.append(('Torvik', f"preseason file, weight {weights['Torvik preseason']:.0%}", True))
    if model:
        games = float(np.mean(list(model['n_games'].values())))
        freshness.append(('AlphaPoint model', f'{games:.1f} games per team, weight {weights.get(MODEL_LABEL, 0):.0%}', True))
    else:
        freshness.append(('AlphaPoint model', 'starts once games are played', True))
    units = mu.basketball_units(box, set(teams['team'])) if not box.empty else pd.DataFrame()
    ranks = fetch_ap_ranks()
    print(f'  AP Top 25: {len(ranks)} teams.')
    print(f'  Matchups: unit stats for {len(units)} teams.')
    freshness += [('Box scores', *ex.fetched(vm._cache('box2'))), ('Lines', 'CollegeBasketballData, live each refresh', True),
                  ex.wire_freshness(wire_data)]

    try:
        hb = box[box['home'] >= 0].sort_values('home', ascending=False).drop_duplicates('game_id')
        total_fn = tot.projector('cbb', pd.DataFrame({'date': hb['date'], 'home': hb['team'], 'away': hb['opponent'],
                                                      'hp': hb['pts'], 'ap': hb['opp_pts'], 'neutral': hb['home'] == 0}))
    except Exception as e:
        print(f'  ! totals model failed: {e}')
        total_fn = None
    generate_html(power, metrics, days, {'sharp': sharp, 'odds_fetched': odds.get('fetched'), 'total_fn': total_fn, 'pace': tcard.cbb_pace(box), 'val_live': val.live_records('cbb'), 'scale': scale, 'history': hist, 'freshness': freshness, 'who': who, 'wire': wire_data,
                                         'market_rows': market_rows, 'results': (box, spreads),
                                         'mu_units': units, 'mu_games': mu.cover_log_box(box, sp), 'ranks': ranks,
                                         'featured': {g['game_id']: fx.college_reasons(g['away'], g['home'], ranks, g['market'])
                                                      for _, gs in days for g in gs if not g['score']},
                                         'mu_prof': mu.profiles(units, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES)
                                         if not units.empty else {},
                                         'opened': {str(r['game_id']): r.get('opened') for r in market_rows},
                                         'v2': model_v2, 'p3': cm2.p3_net(box, set(teams['team'])),
                                         'last': cm2.last_games(box, set(teams['team'])),
                                         'espn_dates': espn_dates(by_espn), 'box_missing': missing})


if __name__ == '__main__':
    main()
