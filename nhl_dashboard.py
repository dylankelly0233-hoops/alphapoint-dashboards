"""
nhl_dashboard.py
AlphaPoint Sports — NHL Power & Value Dashboard
Dylan Kelly

  1. Power Ratings  — Sagarin + our expected-goals model, in goals per game vs. an average team
  2. Game of the Day
  3. Value Metrics  — standings points vs. what expected goals and goal differential support;
                      one-goal and OT/SO records; every goalie's goals saved above expected
  4. Games          — our win probability and fair moneyline (probable starting goalies included), the
                      market moneyline (no-vig) and total, the edge in win-probability points, and how
                      much the line moves if a team's backup goalie starts
  5. Markets        — sportsbook vs. Kalshi win probability
  6. Injury Wire    — ESPN injury reports filtered by ice time, curated daily

Rating math (all in goals; see nhl_model.py)
  Sagarin   overall rating, http://sagarin.com/sports/nhlsend.htm
  xG model  score-and-venue-adjusted expected-goal differential per game (MoneyPuck), regressed early
            in the season, scaled to actual scoring, plus the team's usual goaltending (goals saved
            above expected per game).
  Each source is centered on the league average and rescaled to a common SD, then blended. A game's home
  margin = rating gap + HFA_GOALS + (starting goalie − the team's usual goaltending) for each side.
"""

import os
import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import cbb_ratings as cbr
import dashboard_theme as theme
import extras as ex
import valuation as val
import totals as tt
import featured as fx
import gap_research as gr
import injury_wire as wire
import markets as mk
import market_rating as mr
import pro_feeds as pf
import nhl_model as m
import nhl_value_metrics as vm

# ==========================================
# 1. CONFIGURATION
# ==========================================
SEASON          = m.SEASON
HTML_OUTPUT     = 'nhl_dashboard.html'
SHARE_OUTPUT    = 'nhl_dashboard_share.html'
SAGARIN_URL     = 'http://sagarin.com/sports/nhlsend.htm'
SAGARIN_CACHE   = f'nhl_sagarin_{SEASON}.html'

HFA_GOALS       = 0.28     # home ice: an average home team wins about 54.5% (overtime included)
SOURCE_WEIGHTS  = {'Sagarin': 1.0, 'xG model': 1.0}
HFA_GOALS, SOURCE_WEIGHTS = ex.calibrated('nhl', HFA_GOALS, SOURCE_WEIGHTS)   # weekly tuning (calibrate.py)
SCALE = ex.calibrated_value('nhl', 'scale', 1.0)      # weekly-tuned rating stretch
m.TIE_BOOST = ex.calibrated_value('nhl', 'tie_boost', m.TIE_BOOST)   # weekly-tuned overtime adjustment
CONF_SCALE      = 0.1      # confidence thresholds: sources within 0.2 goals = High, 0.4+ apart = Low
NEWS_PCT        = 6.0      # a moneyline move of 6+ win-probability points usually means news (often the goalie)
GOALIE_AWAY_DAYS = 21      # a goalie who hasn't played in this long is left out of the Goalies row
GAME_DAYS       = 3
LOOKAHEAD_DAYS  = 8

DIVISIONS = {
    'Atlantic': ['BOS', 'BUF', 'DET', 'FLA', 'MTL', 'OTT', 'TB', 'TOR'],
    'Metropolitan': ['CAR', 'CBJ', 'NJ', 'NYI', 'NYR', 'PHI', 'PIT', 'WSH'],
    'Central': ['CHI', 'COL', 'DAL', 'MIN', 'NSH', 'STL', 'UTAH', 'WPG'],
    'Pacific': ['ANA', 'CGY', 'EDM', 'LA', 'SJ', 'SEA', 'VAN', 'VGK'],
}
CONFERENCE  = {d: ('East' if d in ('Atlantic', 'Metropolitan') else 'West') for d in DIVISIONS}
TEAM_GROUP  = {t: f'{CONFERENCE[d]} {d}' for d, ts in DIVISIONS.items() for t in ts}
DIVISION_OF = {t: d for d, ts in DIVISIONS.items() for t in ts}
KALSHI_ALIASES = {'New York I': 'NYI', 'New York R': 'NYR', 'Los Angeles': 'LA', 'St. Louis': 'STL',
                  'Tampa Bay': 'TB', 'San Jose': 'SJ', 'New Jersey': 'NJ', 'Utah': 'UTAH', 'Vegas': 'VGK'}


# ==========================================
# 2. RATINGS
# ==========================================
def fetch_sagarin(by_name):
    """Sagarin NHL rating → ({abbr: rating}, unmatched names)."""
    text = re.sub(r'<[^>]+>', '', cbr._page(SAGARIN_URL, SAGARIN_CACHE))
    out, unmatched = {}, []
    for line in text.splitlines():
        mm = re.match(r'^\s*\d+\s+([A-Za-z .]+?)\s+=\s+(-?[\d.]+)\s+\d+\s+\d+', line)
        if not mm:
            continue
        abbr = by_name.get(mm.group(1).strip())
        if abbr and abbr not in out:
            out[abbr] = float(mm.group(2))
        elif not abbr:
            unmatched.append(mm.group(1).strip())
    return out, unmatched


def xg_ratings(rates, lg, baseline):
    """Our rating: regressed xG differential per game, scaled to actual scoring, plus usual goaltending."""
    if rates.empty:
        return {}
    k = lg['goals'] / lg['xg'] if lg.get('xg') else 1.0
    return {r.abbr: (r.xgf - r.xga) * k + baseline.get(r.abbr, 0.0) for r in rates.itertuples()}


def build_power(tm, sources, weights):
    """Center each source on the league average, rescale to the full-weight sources' average SD, weighted blend."""
    df = tm[['abbr', 'name', 'short', 'espn_id', 'color', 'logo']].copy()
    stats = {s: (np.mean(list(v.values())), np.std(list(v.values()))) for s, v in sources.items() if len(v) >= 28}
    sds = [sd for s, (_, sd) in stats.items() if weights.get(s, 1.0) >= SOURCE_WEIGHTS.get(s, 1.0)] or [sd for _, sd in stats.values()]
    target_sd = np.mean(sds) if sds else 0.5
    for src, (mean, sd) in stats.items():
        df[src] = df['abbr'].map(lambda t: (sources[src][t] - mean) * target_sd / sd if t in sources[src] and sd else np.nan)
    cols = list(stats)
    w = pd.DataFrame({s: df[s].notna() * weights.get(s, 1.0) for s in cols})
    num = sum(df[s].fillna(0) * weights.get(s, 1.0) for s in cols) if cols else 0
    df['composite'] = num / w.sum(axis=1).replace(0, np.nan) if cols else np.nan
    df['rank'] = df['composite'].rank(ascending=False, method='min')
    df['group'] = df['abbr'].map(TEAM_GROUP).fillna('')
    return df, {'target_sd': target_sd, 'stats': stats}


# ==========================================
# 3. UPCOMING GAMES (ESPN)
# ==========================================
def _odds(comp):
    """(home ML, away ML, home ML at open, away ML at open, total) from ESPN's first odds provider."""
    o = (comp.get('odds') or [{}])[0] if comp.get('odds') else {}
    ml = o.get('moneyline') or {}
    side = lambda s, when: ((ml.get(s) or {}).get(when) or {}).get('odds')
    return side('home', 'close'), side('away', 'close'), side('home', 'open'), side('away', 'open'), o.get('overUnder')


def upcoming_games():
    """The next GAME_DAYS dates with games: teams, probable goalies, moneylines and totals."""
    days, today = [], datetime.now().date()
    for i in range(LOOKAHEAD_DAYS):
        day = today + timedelta(days=i)
        sb = m.espn_get('scoreboard', {'dates': day.strftime('%Y%m%d')})
        games = []
        for ev in sb.get('events') or []:
            if (ev.get('season') or {}).get('type') not in (2, 3):
                continue
            comp = ev['competitions'][0]
            side = {c['homeAway']: c for c in comp['competitors']}
            if 'home' not in side or 'away' not in side:
                continue
            hml, aml, hml0, aml0, total = _odds(comp)
            goalie = {}
            for ha in ('home', 'away'):
                p = next((p for p in side[ha].get('probables') or [] if p.get('name') == 'probableStartingGoalie'), None)
                goalie[ha] = ((p.get('athlete') or {}).get('displayName'), (p.get('status') or {}).get('name', '')) if p else (None, '')
            done = ev['status']['type'].get('completed')
            games.append({
                'game_id': str(ev['id']), 'kick': pd.Timestamp(ev['date']).tz_convert('America/New_York'),
                # the scoreboard can use a newer code than the team list (Utah: UTA vs UTAH); everything is keyed by the list's
                'home': m.TO_ESPN.get(side['home']['team']['abbreviation'], side['home']['team']['abbreviation']),
                'away': m.TO_ESPN.get(side['away']['team']['abbreviation'], side['away']['team']['abbreviation']),
                'neutral': bool(comp.get('neutralSite')),
                'p_mkt': m.no_vig(hml, aml), 'p_open': m.no_vig(hml0, aml0), 'home_ml': hml, 'away_ml': aml,
                'total': float(total) if total else None,
                'home_goalie': goalie['home'], 'away_goalie': goalie['away'],
                'national_tv': any('ESPN' in str(b.get('names')) or 'TNT' in str(b.get('names')) or 'ABC' in str(b.get('names'))
                                   for b in comp.get('broadcasts') or [] if b.get('market') == 'national'),
                'score': f"{side['away'].get('score')}-{side['home'].get('score')}" if done else '',
                'state': ev['status']['type'].get('state', ''),
            })
        if games:
            days.append((day, sorted(games, key=lambda g: g['kick'])))
        if len(days) >= GAME_DAYS:
            break
    return days


def project(g, rating, lg, goalies, baseline):
    """
    Our projection for one game: home margin in goals, home win probability, and the win probability with each
    of a team's two usual goalies (swing). Adds keys to g.
    """
    hfa = 0.0 if g['neutral'] else HFA_GOALS
    margin = SCALE * (rating.get(g['home'], np.nan) - rating.get(g['away'], np.nan)) + hfa      # usual goaltending on both sides
    total = float(g['total'] or 2 * lg.get('goals', 3.1))
    p = m.prob_from_margin(margin, total) if margin == margin else np.nan
    swing = {}
    for ha, sign in (('home', 1), ('away', -1)):
        t = goalies[(goalies['abbr'] == g[ha]) & (goalies['starts'] >= m.MIN_GOALIE_GP)]
        if 'rest' in t:
            t = t[~(t['rest'] > GOALIE_AWAY_DAYS)]             # hurt, sent down or traded
        t = t.sort_values('starts', ascending=False).head(2)
        if margin == margin and len(t) == 2:
            probs = [(n, m.prob_from_margin(margin + sign * (v - baseline.get(g[ha], 0.0)), total))
                     for n, v in zip(t['name'], t['value'])]
            swing[ha] = [(n, x if ha == 'home' else 1 - x) for n, x in probs]
    mkt_total = g['total'] or total
    g.update(margin=margin, total_ours=total, p=p, swing=swing,
             mkt_margin=m.margin_from_prob(g['p_mkt'], mkt_total) if g['p_mkt'] else np.nan,
             open_margin=m.margin_from_prob(g['p_open'], mkt_total) if g['p_open'] else np.nan)
    return g


def build_markets(days, kalshi_key):
    """Kalshi win probability per game, and line history (home no-vig win probability, in %)."""
    pairs = {frozenset((g['home'], g['away'])) for _, gs in days for g in gs}
    kalshi, unmatched = mk.kalshi_games('KXNHLGAME', kalshi_key, pairs)
    hist = []
    for _, gs in days:
        for g in gs:
            g['kalshi'] = mk.kalshi_view(kalshi.get(frozenset((g['home'], g['away']))), g['home'], g['away'])
            if not g['score'] and g['p_mkt']:
                hist.append({'game_id': g['game_id'], 'market': round(100 * g['p_mkt'], 1),
                             'kalshi': g['kalshi'] and g['kalshi']['p_home']})
    firsts = mk.record_history('nhl', hist)
    for _, gs in days:
        for g in gs:
            if not g['p_open'] and firsts.get(g['game_id']) is not None:      # no opener from ESPN: first seen
                g['p_open'] = float(firsts[g['game_id']]) / 100
    return sorted(n for n in unmatched if n)


def _when(g):
    return g['kick'].strftime('%a %m/%d · ') + g['kick'].strftime('%I:%M %p').lstrip('0') + ' ET'


def team_log(res, abbr, names):
    out = []
    for g in res[(res['home'] == abbr) | (res['away'] == abbr)].sort_values('date').itertuples():
        home = g.home == abbr
        gf, ga = (g.home_goals, g.away_goals) if home else (g.away_goals, g.home_goals)
        opp = g.away if home else g.home
        row = ex.log_row(g.date, names.get(opp, opp) + ('' if g.end == 'REG' else f' ({g.end})'), 'vs' if home else '@',
                         gf, ga, None)
        out.append(row)
    return out


# ==========================================
# 4. HTML
# ==========================================
def _gk_td(v):
    """Goaltending cell (goals saved above expected per game): green when good, red when bad."""
    cls = 'pos' if v > 0.1 else 'neg' if v < -0.1 else ''
    return f'<td class="num {cls}" data-v="{v:.3f}">{v:+.2f}</td>'


def _pct(p):
    return '—' if p is None or p != p else f'{100 * p:.0f}%'


def _side_text(team, p):
    """'EDM 61% (−156)' for the side our number (or the market's) favors."""
    if p is None or p != p:
        return '—'
    return f'{team} {_pct(p)} ({m.fair_odds(p)})'


def _goalie_row(g, short):
    """Win probability with each of the team's goalies: starters are often not known ahead of time, so show both."""
    bits = []
    for ha in ('away', 'home'):
        opts = g['swing'].get(ha) or []
        if opts:
            bits.append(f'{theme.esc(short(g[ha]))} ' + ', '.join(f'<b>{_pct(p)}</b> with {theme.esc(n)}' for n, p in opts))
    return f'<div class="lmove">{theme.k("Goalies")}{" · ".join(bits)}</div>' if bits else ''


def _move_row(g, short):
    if not g['p_open'] or not g['p_mkt']:
        return ''
    d = 100 * (g['p_mkt'] - g['p_open'])
    fav = g['home'] if g['p_mkt'] >= 0.5 else g['away']
    p_fav = g['p_mkt'] if fav == g['home'] else 1 - g['p_mkt']
    p_fav0 = g['p_open'] if fav == g['home'] else 1 - g['p_open']
    if abs(d) < 0.5:
        txt = f'steady at {theme.esc(short(fav))} {_pct(p_fav)}'
    else:
        toward = '' if g['p'] != g['p'] else (' · toward our number' if (g['p'] - g['p_open']) * d > 0 else ' · away from our number')
        txt = f'{theme.esc(short(fav))} {_pct(p_fav0)} → {_pct(p_fav)}{toward}'
    news = (' <span class="newsflag">Big move: often a goalie change or injury news</span>' if abs(d) >= NEWS_PCT else '')
    return f'<div class="lmove">{theme.k("Line")}{txt}{news}</div>'


def _gap(g):
    """Our home win probability minus the market's, in points (NaN when either is missing)."""
    return 100 * (g['p'] - g['p_mkt']) if g['p_mkt'] and g['p'] == g['p'] else np.nan


def generate_html(power, metrics, days, info):
    _c = lambda v: v if isinstance(v, str) else ''
    _alt = dict(zip(power['abbr'], power['alt'])) if 'alt' in power else {}
    _col = dict(zip(power['abbr'], power['color']))
    logo = lambda t: theme.team_badge(f'nhl_{t}', t, _c(_col.get(t)), _c(_alt.get(t))) if t in _col else None
    short_map = dict(zip(power['abbr'], power['short']))
    short = lambda t: short_map.get(t, t)
    full = dict(zip(power['abbr'], power['name']))
    color = {r.abbr: ('#' + r.color) if isinstance(r.color, str) and r.color else '' for r in power.itertuples()}
    sd = float(power['composite'].std())
    comp = dict(zip(metrics['Team'], metrics['Composite'])) if not metrics.empty else {}
    gp = dict(zip(metrics['Team'], metrics['G'])) if not metrics.empty else {}
    record = info['records']
    group_opts = [('East', 'East'), ('West', 'West')] + [(f'{CONFERENCE[d]} {d}', d) for d in DIVISIONS]
    pill = lambda t: theme.signal_pill(comp.get(t), *vm.thresholds(gp.get(t, 0)))
    signal = lambda t: ('' if comp.get(t) is None else 'BUY' if comp[t] < -vm.thresholds(gp.get(t, 0))[0]
                        else 'SELL' if comp[t] > vm.thresholds(gp.get(t, 0))[0] else '')
    G2 = '{:+.2f}'

    # --- Power tab ---
    ranked = power.sort_values('composite', ascending=False, na_position='last')
    rows = ''
    for i, r in enumerate(ranked.itertuples(), 1):
        c = comp.get(r.abbr)
        rows += (f'<tr data-group="{theme.esc(r.group)}"><td class="rank">{i}</td>'
                 f'<td class="l">{theme.team_cell(r.name, logo(r.abbr), DIVISION_OF.get(r.abbr, ""), r.abbr)}</td>'
                 f'<td class="muted">{record.get(r.abbr, "0-0-0")}</td>'
                 f'<td data-v="{r.composite}">{theme.rating_chip(r.composite, sd, G2)}</td>'
                 f'{_gk_td(info["baseline"].get(r.abbr, 0.0))}'
                 f'<td data-v="{"" if c is None else c}">{pill(r.abbr)}</td></tr>')
    top5 = [(short(r.abbr), logo(r.abbr), theme.rating_chip(r.composite, sd, G2), DIVISION_OF.get(r.abbr, ''))
            for r in ranked.head(5).itertuples()]

    def flagged(sign):
        if metrics.empty:
            return []
        hits = [r for r in metrics.itertuples() if sign * r.Composite > vm.thresholds(r.G)[0]]
        hits.sort(key=lambda r: sign * -r.Composite)
        return [(short(r.Team), logo(r.Team), pill(r.Team), f'{r.W}-{r.L}-{r.OTL} · {r.Composite:+.1f} pts') for r in hits[:5]]
    hist = info['history']
    moved, base = ex.movers(hist, power['abbr'])
    movers_html = ex.movers_card(moved, base, lambda t: (short(t), logo(t), DIVISION_OF.get(t, '')), ex.tracking_since(hist))
    s = info['scale']
    stats_txt = '; '.join(f'{n} mean {mn:.2f}, SD {d:.2f}' for n, (mn, d) in s['stats'].items())
    unmatched = ', '.join(info['unmatched']) or 'none'
    power_html = (
        ex.freshness_bar(info['freshness'])
        + f'<div class="grid3">{theme.summary_card("Top 5 power ratings", top5)}{movers_html}'
        f'{theme.summary_card("Buy candidates", flagged(-1), "Record · points under what their play supports.")}'
        f'{theme.summary_card("Sell candidates", flagged(1), "Record · points over what their play supports.")}</div>'
        f'<div class="sechead"><h2>Power ratings</h2>'
        f'{theme.filter_bar("power-div", "power-table", "Conference", group_opts, "Click a column to sort")}</div>'
        + theme.table('power-table', [('#', ''), ('Team', 'l'), ('Record', ''), ('Rating', ''), ('Goaltending', 'opt'),
                                      ('Trade Signal', '')], rows)
        + theme.method_note(
            mr.METHOD + f'<b>Rating</b> is goals per game better (+) or worse (−) than an average NHL team; the gap between two '
            f'teams plus {HFA_GOALS:g} goals of home ice is the projected margin. <b>Goaltending</b> is the team\'s usual '
            f'goalies\' goals saved above expected per game (shrunk heavily: goalie numbers are noisy). Records are W-L-OTL.'))

    # --- Value tab ---
    if metrics.empty:
        value_html = '<p class="hint">Value metrics appear once teams have played a few games.</p>'
    else:
        rows = ''
        for r in metrics.sort_values('Composite').itertuples():
            one, ot = f'{r.One_W}-{r.One_L}', f'{r.OT_W}-{r.OT_L}'
            rows += (f'<tr data-group="{theme.esc(TEAM_GROUP.get(r.Team, ""))}">'
                     f'<td class="l">{theme.team_cell(full.get(r.Team, r.Team), logo(r.Team), DIVISION_OF.get(r.Team, ""), r.Team)}</td>'
                     f'<td class="muted">{r.G}</td><td>{r.W}-{r.L}-{r.OTL}</td><td>{r.Pts}</td>'
                     f'{theme.num_td(r.xG_Pts, "{:.1f}", "muted")}{theme.diff_td(r.xG_Diff, 1.0)}'
                     f'{theme.num_td(r.GD_Pts, "{:.1f}", "muted")}{theme.diff_td(r.GD_Diff, 1.0)}'
                     f'<td class="num" data-v="{r.GD}">{r.GD:+d}</td>{theme.num_td(r.xGD, "{:+.1f}", "num muted")}'
                     f'<td data-v="{r.One_W - r.One_L}">{one}</td><td data-v="{r.OT_W - r.OT_L}">{ot}</td>'
                     f'{theme.diff_td(r.Composite, 1.0)}<td>{pill(r.Team)}</td></tr>')
        g_rows = ''
        for r in info['goalies'].sort_values('value', ascending=False).itertuples():
            if r.starts < 1:
                continue
            g_rows += (f'<tr data-group="{theme.esc(TEAM_GROUP.get(r.abbr, ""))}"><td class="l">{theme.esc(r.name)}</td>'
                       f'<td class="l">{theme.team_cell(short(r.abbr), logo(r.abbr), "", r.abbr)}</td>'
                       f'<td class="muted">{r.starts}</td>{_gk_td(r.value)}</tr>')
        value_html = (
            f'<div class="sechead"><h2>Points over expectation</h2>'
            f'{theme.filter_bar("value-div", "value-table", "Conference", group_opts, "Negative = unlucky (buy side)")}</div>'
            + theme.table('value-table', [('Team', 'l'), ('G', 'opt'), ('W-L-OTL', ''), ('Pts', 'opt'), ('xG Pts', 'opt'),
                                          ('Pts − xG Pts', ''), ('Goal Pts', 'opt'), ('Pts − Goal Pts', 'opt'), ('GD', 'opt'),
                                          ('xGD', 'opt'), ('1-goal', 'opt'), ('OT/SO', 'opt'), ('Composite', ''),
                                          ('Trade Signal', '')], rows)
            + theme.method_note(
                f'All in standings points. <b>xG Pts</b>: the points a team\'s expected-goal differential supports '
                f'(about {vm.PTS_PER_GOAL:g} points per goal of differential). <b>Goal Pts</b>: the same from actual goal '
                f'differential, so running ahead of it means close-game, overtime and shootout luck. '
                f'Expected goals are at 5-on-5 only, so a great or poor power play can look like luck here. '
                f'<b>1-goal</b> is regulation one-goal games; <b>OT/SO</b> overtime and shootout games: both close to coin '
                f'flips. Composite = average of the two points gaps. One caution: a great goalie also shows up as "luck" '
                f'against expected goals, so check the goalie table below before calling a team lucky. BUY/SELL '
                f'thresholds grow with games played (at least {vm.SPOT_MIN:g} / {vm.STRONG_MIN:g} points, or '
                f'{vm.SPOT_RATE:.0%} / {vm.STRONG_RATE:.0%} of games).')
            + f'<div class="sechead"><h2>Goalies</h2><span class="hint">Goals saved above expected per game, shrunk toward '
              f'last season (half weight) or average</span></div>'
            + theme.table('goalie-table', [('Goalie', 'l'), ('Team', 'l'), ('Starts', ''), ('GSAx / game', '')], g_rows))

    # --- Games tab ---
    sections, spots, features, plog, texts = '', [], [], [], {}
    by_src = power.set_index('abbr')[list(s['stats'])].to_dict('index')
    sigs = {t: (signal(t), comp.get(t)) for t in comp}
    for day, games in days:
        cards = ''
        for g in games:
            pre = ex.pregame_line('nhl', g['game_id'], g['home'], g['away']) if g['score'] else None
            if pre is not None:     # finished game: our line as logged before the puck drop, not rebuilt from post-game ratings
                g['margin'], g['p'] = pre, m.prob_from_margin(pre, g['total_ours'])
            p = g['p']
            proj = _side_text(short(g['home']) if p >= 0.5 else short(g['away']), p if p >= 0.5 else 1 - p) if p == p else '—'
            pm = g['p_mkt']
            mkt = (_side_text(short(g['home']) if pm >= 0.5 else short(g['away']), pm if pm >= 0.5 else 1 - pm)
                   if pm else 'Not posted yet' if not g['score'] else '—')     # same wording as NFL / CFB / CBB
            hfa_g = 0.0 if g['neutral'] else HFA_GOALS
            why = ex.why_row([('Ratings', g['margin'] - hfa_g), ('Home ice', hfa_g)], g['margin'], np.nan, g['home'], g['away'],
                             short, unit=' goals', digits=2)
            line_html, goalie_html = _move_row(g, short), _goalie_row(g, short)
            # Pop-up card (same as NFL / CFB / CBB): Research Assistant, line and goalies first, the rest under Full details
            move = (gr.card_row('nhl', g['game_id'], g['margin'], g['mkt_margin'], g['home'], g['away'],
                                short(g['home']), short(g['away']), bool(g['score']))
                    + line_html + goalie_html + why
                    + (ex.injury_card_row(info.get('inj_cards'), g['away'], g['home'], short, sport='nhl') if not g['score'] else ''))
            blurb = gr.blurb('nhl', g['game_id'], g['margin'], g['mkt_margin'], bool(g['score']))
            texts[g['game_id']] = (proj, mkt)
            side = lambda t: {'name': full.get(t, t), 'logo': logo(t), 'rating': info['rating'].get(t, np.nan), 'sd': sd,
                              'key': t, 'signal': pill(t), 'color': color.get(t, ''), 'fmt': G2}
            card = theme.game_card(g['kick'].strftime('%I:%M %p').lstrip('0') + ' ET', 'Neutral site' if g['neutral'] else '',
                                   side(g['away']), side(g['home']), proj, mkt, g['score'], mr.gap_html('nhl', _gap(g)), move=move, edge_label='Gap',
                                   gid=g['game_id'], popup=True, blurb=blurb, facts=line_html + goalie_html)
            cards += card
            reasons = info['featured'].get(g['game_id'])
            if reasons:
                d = {'game_id': g['game_id'], 'away': short(g['away']), 'home': short(g['home']), 'when': _when(g),
                     'reasons': reasons, 'value_unit': 'points',
                     'preview_html': mr.preview('nhl', short(g['away']), short(g['home']), proj, mkt, _gap(g), [
                         'Check before the game: the starting goalies and the morning injury news.']),
                     'signals': {short(t): sigs[t] for t in (g['away'], g['home']) if t in sigs},
                     'injuries': {short(t): fx.injuries(info['wire'], t) for t in (g['away'], g['home'])}}
                features.append(fx.card(d, card, '', fx.notes(d)))
            if not g['score'] and g['state'] == 'pre':
                news = bool(g['p_open'] and g['p_mkt'] and abs(100 * (g['p_mkt'] - g['p_open'])) >= NEWS_PCT)
                src_lines = {sname: round(h - a_ + hfa_g, 3)
                             for sname, h in by_src.get(g['home'], {}).items()
                             for a_ in [by_src.get(g['away'], {}).get(sname)] if a_ == a_ and a_ is not None and h == h}
                ml = info['mkt_line'](g['home'], g['away'], g['neutral'])
                if ml is not None:
                    src_lines[mr.LABEL] = ml           # logged, never blended
                plog.append({'game_id': g['game_id'], 'kickoff': g['kick'], 'home': g['home'], 'away': g['away'],
                             'neutral': g['neutral'], 'ours': g['margin'], 'market': g['mkt_margin'],
                             'opened': g['open_margin'],
                             'confidence': ex.confidence_level(by_src.get(g['home'], {}), by_src.get(g['away'], {}), hfa_g,
                                                               scale=CONF_SCALE),
                             'flags': ['news'] if news else [], 'sources': src_lines, 'hfa': hfa_g,
                             'context': {'scale': SCALE, 'gap_verdict': gr.verdict('nhl', g['game_id']),
                                         'signals': {t: signal(t) for t in (g['away'], g['home']) if signal(t)},
                                         'total': round(g['total_ours'], 2), 'mkt_total': g['total'],
                                         'probs': [round(p, 4), round(1 - p, 4)],
                                         'mkt_probs': [round(g['p_mkt'], 4), round(1 - g['p_mkt'], 4)] if g['p_mkt'] else None}})
        sections += (f'<div class="sechead"><h2>{day.strftime("%A, %b %d").replace(" 0", " ")}</h2>'
                     f'<span class="hint">{len(games)} game{"" if len(games) == 1 else "s"} · win probabilities include '
                     f'{HFA_GOALS:g} goals of home ice</span></div><div class="games">{cards}</div>')
    ex.write_spots('nhl', [])          # market-based line: no priced edges, nothing for Best spots
    ex.log_projections('nhl', plog)
    now = pd.Timestamp.now(tz='America/New_York')
    gr.write_candidates('nhl', [{'gid': str(p['game_id']), 'kick': p['kickoff'], 'home': p['home'], 'away': p['away'],
                                 'home_name': short(p['home']), 'away_name': short(p['away']),
                                 'ours': p['ours'], 'market': p['market'], 'opened': p.get('opened'),
                                 'sources': {k: v for k, v in (p.get('sources') or {}).items() if '(shadow)' not in k},
                                 'ours_text': texts.get(p['game_id'], ('', ''))[0], 'market_text': texts.get(p['game_id'], ('', ''))[1]}
                                for p in plog if pd.Timestamp(p['kickoff']) > now])   # Research Assistant (refresh_gap_research.md)
    featured_html = fx.tab(''.join(features), ('Game of the Day', 'The best matchup on the board by our power ratings'),
                           'No games left to play in the next two days.', gaps=True)
    games_html = (
        (sections or '<p class="hint">No NHL games in the next week.</p>')
        + theme.method_note(
            mr.METHOD + f'Our number is shown as the favorite\'s chance to win (overtime and shootouts included) and its fair '
            f'moneyline. <b>Market</b> is the sportsbook moneyline with the bookmaker\'s margin removed. Gaps of '
            f'{mr.GAP_STRONG["nhl"]:g}% or more are highlighted. <b>Goalies</b> shows our number with each of a team\'s two '
            f'most-used goalies, because starters are often not known until game day. A goalie who has not played in '
            f'{GOALIE_AWAY_DAYS} days is left out. A market move of {NEWS_PCT:g}% or more is flagged: it usually means a '
            f'goalie change or injury news.'))

    # --- Markets tab ---
    mrows = ''
    for _, gs in days:
        for g in gs:
            k = g.get('kalshi')
            if g['score'] or not (k or g['p_mkt']):
                continue
            chg = (f'{100 * k["chg24"]:+.0f}' if k and k.get('chg24') is not None else '—')
            vol = f'${k["volume"]:,.0f}' if k else '—'
            mrows += (f'<tr><td class="l">{theme.esc(_when(g))}</td>'
                      f'<td class="l">{theme.esc(short(g["away"]))} @ {theme.esc(short(g["home"]))}'
                      f'<span class="mwhen">{theme.esc(_when(g))}</span></td>'
                      f'<td>{_pct(g["p"])}</td><td>{_pct(g["p_mkt"])}</td><td>{_pct(k["p_home"]) if k else "—"}</td>'
                      f'<td class="muted">{chg}</td><td class="muted">{vol}</td></tr>')
    markets_html = (
        '<div class="sechead"><h2>Markets</h2><span class="hint">Home team win probability: ours, the sportsbook '
        '(no-vig) and Kalshi</span></div>'
        + (theme.table('mk-table', [('When', 'l opt'), ('Game', 'l'), ('Ours', ''), ('Sportsbook', ''), ('Kalshi', ''),
                                    ('Kalshi 24h (pts)', 'opt'), ('Kalshi volume', 'opt')], mrows) if mrows
           else '<p class="hint">No priced games yet.</p>')
        + theme.method_note('All columns are the <b>home</b> team\'s chance to win, overtime included. Kalshi is the middle '
                            'of the best bid and ask in its game-winner market; the 24h column is how far it has moved since '
                            'yesterday, in points.'))

    # --- Injury Wire tab ---
    wire_games = [{'away': g['away'], 'home': g['home'], 'when': _when(g)} for _, gs in days for g in gs]
    injury_html = theme.injury_tab(
        wire_games, info['wire'], lambda t: (full.get(t, t), logo(t)),
        f'Source: ESPN injury reports. Who matters is judged by ice time this season: {wire.NHL_KEY_TOI:g}+ minutes a '
        f'night is a key skater; a goalie with 40%+ of his team\'s starts is key. ')

    # --- Team pages ---
    trend = ex.series(hist)
    vrow = {r.Team: r for r in metrics.itertuples()} if not metrics.empty else {}
    teams = {}
    for i, r in enumerate(ranked.itertuples(), 1):
        v = vrow.get(r.abbr)
        mets = ([('Pts − xG Pts', v.xG_Diff), ('Pts − Goal Pts', v.GD_Diff), ('Composite', v.Composite)]
                if v else [])
        teams[r.abbr] = ex.team_entry(r.name, TEAM_GROUP.get(r.abbr, ''), logo(r.abbr), r.composite, sd, i,
                                      record.get(r.abbr, '0-0-0'), pill(r.abbr), mets, trend.get(r.abbr),
                                      team_log(info['results'], r.abbr, short_map))

    page = theme.render_page(
        title='AlphaPoint NHL Dashboard', league='NHL', headline='NHL Power & Value',
        meta_items=[('Season', f'{SEASON - 1}-{str(SEASON)[2:]}'), ('Updated', datetime.now().strftime('%b %d, %I:%M %p'))],
        tabs=[('power', 'Power Ratings', power_html), ('featured', 'Game of the Day', featured_html),
              ('value', 'Value Metrics', value_html), ('games', 'Games', games_html),
              ('injuries', 'Injury Wire', injury_html)],
        footer='AlphaPoint Sports · Data: The Odds API, PuckAPI, ESPN · '
               'Not financial or gambling advice',
        extra=ex.team_modal(teams))
    theme.write_outputs(page, HTML_OUTPUT, SHARE_OUTPUT, 'NHL_NO_BROWSER')


# ==========================================
# 5. MAIN
# ==========================================
def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print('\n' + '█' * 80)
    print(f'  ALPHAPOINT SPORTS — NHL DASHBOARD  |  {SEASON - 1}-{str(SEASON)[2:]}')
    print('█' * 80)

    print('\n[1/4] Teams, results & MoneyPuck...')
    tm = m.teams()
    if tm.empty:
        print('  ! No team list from ESPN.')
        return
    res = m.results()
    mp_teams = m.moneypuck('teams')
    rates, lg = m.team_rates(mp_teams)
    goalies = m.goalie_values(m.moneypuck('goalies'), m.moneypuck('goalies', m.MP_SEASON - 1))
    baseline = m.team_goalie_baseline(goalies)
    print(f'  {len(res)} finished games | MoneyPuck: {len(rates)} teams, {len(goalies)} goalies')

    print('[2/4] Power ratings (Sagarin + expected-goals model)...')
    by_name = dict(zip(tm['name'], tm['abbr']))
    sag, sag_un = fetch_sagarin(by_name)
    xg = xg_ratings(rates, lg, baseline)
    sources = {'Sagarin': sag, 'xG model': xg}
    weights = dict(SOURCE_WEIGHTS)
    print(f'  Sagarin {len(sag)} | xG model {len(xg)}' + (f' | ! Sagarin unmatched: {", ".join(sag_un)}' if sag_un else ''))
    power, scale = build_power(tm, sources, weights)
    rating = dict(zip(power['abbr'], power['composite']))

    print('[3/4] Value metrics...')
    feed_res, feed_teams, feed_goalies = pf.nhl_scores(), pf.nhl_teams(), pf.nhl_goalies()      # PuckAPI free plan
    print(f'  PuckAPI: {0 if feed_res is None else len(feed_res)} games '
          f'({0 if feed_res is None else int((feed_res["end"] != "REG").sum())} past regulation), '
          f'{0 if feed_teams is None else len(feed_teams)} teams, {0 if feed_goalies is None else len(feed_goalies)} goalies')
    if feed_res is not None and len(feed_res) >= len(res) - 20:
        res = feed_res
    goalies_mp = goalies
    if feed_teams is not None and feed_goalies is not None:
        goalies, baseline = feed_goalies, m.team_goalie_baseline(feed_goalies)
    else:
        print('  ! PuckAPI stats unavailable: value metrics and goalies use MoneyPuck')
    metrics = vm.compute_metrics(res, rates if feed_teams is None else feed_teams)
    print(f'  {len(metrics)} teams.')

    print('[4/4] Games, goalies, markets, Injury Wire & dashboard...')
    days = upcoming_games()
    mkt_line = mr.build('nhl', [g['kick'] for _, gs in days for g in gs])
    global HFA_GOALS, SCALE
    if len(mkt_line.rating) >= 32:          # the card line (Dylan, 2026-12-06); Sagarin and the xG model are only logged
        power['composite'] = power['abbr'].map(mkt_line.rating)
        power['rank'] = power['composite'].rank(ascending=False, method='min')
        power = power.sort_values('composite', ascending=False).reset_index(drop=True)
        rating = dict(zip(power['abbr'], power['composite']))
        HFA_GOALS, SCALE = round(mkt_line.hfa, 2), 1.0
    else:
        print('  ! Market rating unavailable: cards use the old blend')
    for _, gs in days:
        for g in gs:
            project(g, rating, lg, goalies, baseline)
    print(f'  {sum(len(g) for _, g in days)} games over {len(days)} days; {sum(len(g["swing"]) for _, gs in days for g in gs)} teams with two goalies to compare')
    by_location = dict(zip(tm['location'], tm['abbr']))
    kalshi_key = lambda label: KALSHI_ALIASES.get(label) or by_location.get(label)
    unmatched_k = build_markets(days, kalshi_key)
    print(f"  Kalshi prices for {sum(1 for _, gs in days for g in gs if g.get('kalshi'))} games."
          + (f' ! unmatched: {", ".join(unmatched_k)}' if unmatched_k else ''))

    sk = m.moneypuck('skaters')
    toi = {(r.abbr, wire._norm(r.name)): r.icetime / 60 / max(r.games_played, 1) for r in sk.itertuples()} if not sk.empty else {}
    team_starts = goalies_mp.groupby('abbr')['starts'].sum().to_dict()
    starts = {(r.abbr, wire._norm(r.name)): r.starts / max(team_starts.get(r.abbr, 1), 1) for r in goalies_mp.itertuples()}
    day_key = int(datetime.now().strftime('%Y%m%d'))
    gp = {(r.abbr, wire._norm(r.name)): int(r.games_played) for r in sk.itertuples()} if not sk.empty else {}
    gp.update({(r.abbr, wire._norm(r.name)): int(r.starts) for r in goalies_mp.itertuples()})
    team_gp = {r.abbr: int(r.gp) for r in rates.itertuples()} if not rates.empty else {}
    cands = wire.nhl_candidates(day_key, [(g['away'], g['home']) for _, gs in days for g in gs],
                                dict(zip(tm['abbr'], tm['name'])), toi, starts, gp, team_gp)
    wire.write_candidates('nhl', cands)
    wire_data = wire.load_wire('nhl', day_key, cands)
    print(f"  Injury Wire: {sum(len(v) for v in wire_data['items'].values())} items ({wire_data['mode']}).")

    hist = ex.snapshot_ratings('nhl', rating)
    ex.snapshot_sources('nhl', power, 'abbr', list(scale['stats']))
    featured = {}
    for day, gs in days:          # Game of the Day: the best matchup still to play; a national-TV game breaks ties
        live = [g for g in gs if not g['score'] and g['home'] in rating and g['away'] in rating]
        if not live:
            continue
        score = lambda g: rating[g['home']] + rating[g['away']] - 0.5 * abs(g['margin']) + (0.05 if g['national_tv'] else 0)
        best = max(live, key=score)
        rk = dict(zip(power['abbr'], power['rank']))
        featured[best['game_id']] = [f'Game of the Day · {day.strftime("%a %b %d").replace(" 0", " ")}',
                                     f'#{int(rk[best["away"]])} vs #{int(rk[best["home"]])} in our power ratings']
        if len(featured) == 2:
            break
    freshness = [('Expected goals', ex.fetched('nhl_feed_teams.csv')[0], os.path.exists('nhl_feed_teams.csv')),
                 ('Results', ex.fetched('nhl_feed_scores.csv')[0], os.path.exists('nhl_feed_scores.csv')), ('Lines', 'ESPN, live each refresh', True),
                 ex.wire_freshness(wire_data)]
    try:
        rr = res.dropna(subset=['home_goals', 'away_goals'])
        total_fn = tt.projector('nhl', pd.DataFrame({'date': rr['date'], 'home': rr['home'], 'away': rr['away'],
                                                     'hp': rr['home_goals'], 'ap': rr['away_goals'], 'neutral': False}))
    except Exception as e:
        print(f'  ! totals model failed: {e}')
        total_fn = None
    generate_html(power, metrics, days, {'total_fn': total_fn, 'mkt_line': mkt_line,
        'scale': scale, 'unmatched': sag_un, 'history': hist, 'freshness': freshness, 'wire': wire_data,
        'inj_cards': {t: d.get('card', []) for t, d in cands.get('teams', {}).items()},
        'records': m.records(res), 'results': res, 'rating': rating, 'rank': dict(zip(power['abbr'], power['rank'])),
        'baseline': baseline, 'goalies': goalies, 'featured': featured})


if __name__ == '__main__':
    main()
