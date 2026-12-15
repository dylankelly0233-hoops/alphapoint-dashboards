"""
nhl_dashboard.py
AlphaPoint Sports — NHL Power & Value Dashboard
Dylan Kelly

  1. Power Ratings  — market_rating.py: past Pinnacle lines + final scores, in goals per game vs. an average team
  2. Game of the Day
  3. Value Metrics  — standings points vs. what expected goals (5-on-5) and goal differential support;
                      one-goal and OT/SO records; every goalie's goals saved above expected
  4. Games          — our win probability and fair moneyline, Pinnacle's no-vig moneyline, the gap, and our number
                      with each of a team's two usual goalies
Data: The Odds API (schedule, Pinnacle), PuckAPI (scores, expected goals, goalies). No ESPN or MoneyPuck since 2026-12-06,
and no Injury Wire: the Research Assistant's game-day notes fill the card's Injury check row.
"""

import json
import os
import re
import unicodedata
from datetime import datetime

import numpy as np
import pandas as pd

import dashboard_theme as theme
import extras as ex
import featured as fx
import gap_research as gr
import markets as mk
import market_rating as mr
import matchups as mu
import pro_facts
import pro_feeds as pf
import nhl_model as m
import nhl_value_metrics as vm

# ==========================================
# 1. CONFIGURATION
# ==========================================
SEASON          = m.SEASON
HTML_OUTPUT     = 'nhl_dashboard.html'
SHARE_OUTPUT    = 'nhl_dashboard_share.html'
HFA_GOALS       = 0.2      # home ice; replaced by the fitted one (market_rating.py) on every build
SCALE           = 1.0
TOTAL           = 6.2      # goals; turns win probabilities into goal margins and back (market_rating.event_line)
m.TIE_BOOST = ex.calibrated_value('nhl', 'tie_boost', m.TIE_BOOST)   # weekly-tuned overtime adjustment
NEWS_PCT        = 6.0      # a moneyline move of 6+ win-probability points usually means news (often the goalie)
GOALIE_AWAY_DAYS = 21      # a goalie who hasn't played in this long is left out of the Goalies row
GAME_DAYS       = 3

DIVISIONS = {
    'Atlantic': ['BOS', 'BUF', 'DET', 'FLA', 'MTL', 'OTT', 'TB', 'TOR'],
    'Metropolitan': ['CAR', 'CBJ', 'NJ', 'NYI', 'NYR', 'PHI', 'PIT', 'WSH'],
    'Central': ['CHI', 'COL', 'DAL', 'MIN', 'NSH', 'STL', 'UTAH', 'WPG'],
    'Pacific': ['ANA', 'CGY', 'EDM', 'LA', 'SJ', 'SEA', 'VAN', 'VGK'],
}
CONFERENCE  = {d: ('East' if d in ('Atlantic', 'Metropolitan') else 'West') for d in DIVISIONS}
TEAM_GROUP  = {t: f'{CONFERENCE[d]} {d}' for d, ts in DIVISIONS.items() for t in ts}
DIVISION_OF = {t: d for d, ts in DIVISIONS.items() for t in ts}


# ==========================================
# 2. PROJECTIONS
# ==========================================
def project(g, rating, goalies, baseline):
    """
    Our projection for one game: home margin in goals, home win probability, and the win probability with each
    of a team's two usual goalies (swing). Adds keys to g.
    """
    hfa = 0.0 if g['neutral'] else HFA_GOALS
    margin = SCALE * (rating.get(g['home'], np.nan) - rating.get(g['away'], np.nan)) + hfa      # usual goaltending on both sides
    total = TOTAL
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
    prob = lambda x: None if x is None or x != x else m.prob_from_margin(x, total)
    g.update(margin=margin, p=p, swing=swing, mkt_margin=g['market'], p_mkt=prob(g['market']),
             open_margin=g['opened'], p_open=prob(g['opened']))
    return g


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


def _starter(g, t, short, goalies):
    """(goalie row, 'Will start' / 'Expected to start' / 'Not announced yet', his role) for the matchup panel; the most-used healthy goalie
    when no one is named. None without a usable row."""
    x = gr.team_note('nhl', g['game_id'], t, short(t))
    row = m.goalie_for(goalies, t, x.get('goalie'))
    if x.get('goalie') and row is None:             # traded this season: his stats may sit under his old team
        hit = goalies[goalies['key'] == m.norm(x['goalie'])].sort_values('gp', ascending=False)
        row = hit.iloc[0] if len(hit) else None
    if x.get('goalie') and row is None:
        return str(x['goalie'])                      # named, but not in our stats: the panel says so, no guess
    say = 'Will start' if x.get('goalie_status') == 'confirmed' else 'Expected to start'
    if row is None:
        own = goalies[(goalies['abbr'] == t) & ~(goalies['rest'] > GOALIE_AWAY_DAYS)].sort_values('starts', ascending=False)
        if own.empty:
            return None
        row, say = own.iloc[0], 'Starter not announced yet'
    if g['score']:
        say = ''
    return row, say, {'starter': 'usual starter', 'shares': 'shares the job', 'backup': 'backup'}.get(gr.goalie_role(t, row['name']), '')


def _goalie_row(g, short):
    """Who is in goal, what he is to the team (gr.goalie_text), and our win probability with each goalie, one line per team."""
    bits = []
    label = {'starter': 'usual starter ', 'backup': 'backup '}
    for ha in ('away', 'home'):
        t, opts = g[ha], g['swing'].get(ha) or []
        say = '' if g['score'] else gr.goalie_text(t, short(t), gr.team_note('nhl', g['game_id'], t, short(t)))
        odds = ', '.join(f'<b>{_pct(p)}</b> with {label.get(gr.goalie_role(t, n), "")}{theme.esc(n)}' for n, p in opts)
        if say or odds:
            bits.append(f'<div><b>{theme.esc(short(t))}:</b> {theme.esc(say)}' + (f' Win chance: {odds}.' if odds else '') + '</div>')
    return f'<div class="lmove">{theme.k("Goalies")}{"".join(bits)}</div>' if bits else ''


GOALIE_TALK = re.compile(r'\b(starter|starting|starts?|in goal|in net|not yet confirmed|confirmed)\b', re.I)
HURT        = re.compile(r'\b(out|injur\w*|day-to-day|questionable|doubtful|returns?|back from)\b', re.I)


def injury_text(x):
    """
    The injuries in a team's researched game-day note: its 'injuries' field, or for notes without one, the sentences of
    'text' that aren't about who starts in goal. '' = the note doesn't cover injuries.
    """
    if x.get('injuries'):
        return str(x['injuries']).strip()
    bits = [b.strip(' .;') for b in re.split(r'(?<=[.;])\s+', str(x.get('text') or ''))]
    bits = [b[0].upper() + b[1:] for b in bits if b and (HURT.search(b) or not GOALIE_TALK.search(b))]
    return '. '.join(bits) + '.' if bits else ''


SKATERS     = []         # pro_feeds.nhl_skaters rows with a worth of EFFECT_MIN or more, set by main()
TEAM_DATES  = {}         # {team: [dates of its finished games]}
EFFECT_MIN  = 1.0        # win-chance points
OLD_ABSENCE = 5          # out this many games or more: the recent lines our rating is built from already count it
BACK        = re.compile(r'\b((is|are) back|returns? (tonight|to the lineup)|(was|were|been) activated)\b', re.I)
MAYBE       = re.compile(r'\b((may|might|could) (return|play|be back)|day-to-day|questionable|doubtful|game-time|uncertain|probable)\b', re.I)
plain       = lambda s: unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode()


def skater_effects(team, txt):
    """
    [(name, win-chance points, 'new' / 'maybe' / 'unsure' (how long he's been out) / 'back' / 'old', games missed or None)]
    for the notable skaters a team's injury text names. No lookup is spent when the answer is already certain: the note's
    '(since Nov 12)' is 5+ games ago, or he can't have missed 5 all season. Otherwise his game log says when he last played.
    """
    out = []
    for part in re.split(r'(?<=[.;])\s+', plain(txt)):
        for s in SKATERS:
            first, _, last = plain(s['name']).partition(' ')
            hit = re.search(rf"(?:\b([A-Z][A-Za-z'.-]*) )?\b{re.escape(last)}\b(?: \(since ([A-Z][a-z]{{2}})[a-z]* (\d+)\))?", part) if s['abbr'] == team and last else None
            namesakes = [x for x in SKATERS if x['abbr'] == team and plain(x['name']).partition(' ')[2] == last]
            given = hit and hit[1] if hit and hit[1] not in ('Goalie', 'Defenseman', 'Forward', 'Center', 'Winger', 'Captain', 'And') else None
            if not hit or (given and given[0] != first[0]) or (not given and len(namesakes) > 1):
                continue
            dates = TEAM_DATES.get(team) or []
            back, maybe, exact = bool(BACK.search(part)), bool(MAYBE.search(part)), None
            missed = len(dates) - s['gp'] if isinstance(s['asof'], str) else None     # the most it can be; None: not known
            top = missed
            if hit[2]:
                now = pd.Timestamp.now(tz=mr.ET).tz_localize(None)
                day = pd.to_datetime(f'{hit[2]} {hit[3]} {now.year}', format='%b %d %Y', errors='coerce')
                day = day - pd.DateOffset(years=1) if day == day and day > now else day
                missed = sum(d >= str(day.date()) for d in dates) if day == day else missed
            sure = (hit[2] and missed is not None and missed >= OLD_ABSENCE) or (top is not None and top < OLD_ABSENCE)
            if not sure:
                last_on = pf.last_game(s['id'], maybe, fetch=not back)
                if last_on is not None:
                    missed = exact = sum(d > last_on for d in dates)
                elif not hit[2] and not back:
                    missed = None
            old = missed is not None and missed >= OLD_ABSENCE
            kind = ('back' if old else '') if back else 'old' if old else 'maybe' if maybe else 'unsure' if missed is None else 'new'
            if kind:
                out.append((s['name'], s['pct'], kind, exact))
    return sorted(out, key=lambda x: -x[1])


SKATER_FX = {}


def _effect_html(team, txt):
    """'Rough effect: −4% (Connor Bedard 2.5%, Patrick Kane 1.5%).' Dylan, 2026-12-06: a mental note, not in our number."""
    fx_ = skater_effects(team, txt)
    SKATER_FX[team] = [list(x) for x in fx_]     # for the private Top Plays news picks (top_plays.py), git-ignored
    try:
        with open('news_cache_nhl_skaters.json', 'w', encoding='utf-8') as f:
            json.dump({'generated': pd.Timestamp.now(tz='UTC').isoformat(), **SKATER_FX}, f,
                      default=lambda o: o.item() if hasattr(o, 'item') else str(o))
    except Exception:                            # never costs the card anything
        pass
    n = lambda v: f'{round(2 * v) / 2:g}%'
    by = lambda k: [f'{a} {n(v)}' for a, v, kind, _ in fx_ if kind == k]
    bits = []
    if by('new'):
        bits.append(f"<b>−{n(sum(round(2 * v) / 2 for _, v, k, _m in fx_ if k == 'new'))}</b> out ({theme.esc(', '.join(by('new')))})")
    if by('maybe'):
        bits.append(f"if out: {theme.esc(', '.join('−'.join(x.rsplit(' ', 1)).replace('−', ' −') for x in by('maybe')))}")
    if by('unsure'):
        bits.append(f"{theme.esc(', '.join(by('unsure')))}, only if newly out")
    if by('back'):
        bits.append(f"<b>+{n(sum(round(2 * v) / 2 for _, v, k, _m in fx_ if k == 'back'))}</b> back ({theme.esc(', '.join(by('back')))})")
    old = [f"{a} (out {miss or f'{OLD_ABSENCE}+'} games)" for a, _, k, miss in fx_ if k == 'old']
    if old:
        bits.append(f"likely already in the line: {theme.esc(', '.join(old))}")
    named = any(s['abbr'] == team and plain(s['name']).partition(' ')[2] in plain(txt) for s in SKATERS)    # e.g. which Hughes?
    if not bits and SKATERS and HURT.search(txt) and not named and not re.match(r'no(ne)?\b', txt, re.I):
        bits = ['likely under 1%']
    return f'<span class="hint" style="display:block">Rough effect on win chance: {"; ".join(bits)}</span>' if bits else ''


def _injury_row(g, short):
    """
    Card front (Dylan, 2026-12-06: every sport's card at the NFL level). We have no licensed NHL injury feed, so this is
    the Research Assistant's game-day check, with its time (sources are on its Team news). No row until one of the teams has been checked.
    """
    if g['score']:
        return ''
    lines, known, stamps = '', 0, []
    for t in (g['away'], g['home']):
        x = gr._tonight('nhl', g['game_id'], t, short(t))
        txt = injury_text(x)
        known += bool(txt)
        if txt:
            stamps.append(str((gr.notes('nhl')['teams'].get(t) or gr.notes('nhl')['teams'].get(short(t)) or {}).get('checked') or ''))
        lines += f'<span class="inj"><b>{theme.esc(short(t))}:</b> {theme.esc(txt or "not checked yet")}{_effect_html(t, txt)}</span>'
    if not known:
        return ''
    when = min([s for s in stamps if s], default='')           # the older of the two checks
    return (f'<div class="lmove injrow">{theme.k("Injury check")}<span class="injlist">{lines}</span>'
            + (f'<span class="hint injasof">Checked {theme.esc(gr.when_text(when))}</span>' if when else '') + '</div>')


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
    pill = lambda t: theme.signal_pill(comp.get(t), *vm.thresholds(gp.get(t, 0)), unit='points')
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
    power_html = (
        ex.freshness_bar(info['freshness'])
        + f'<div class="grid3">{theme.summary_card("Top 5 power ratings", top5)}{movers_html}'
        f'{theme.summary_card("Unluckiest teams", flagged(-1), "Record · points under what their play supports.")}'
        f'{theme.summary_card("Luckiest teams", flagged(1), "Record · points over what their play supports.")}</div>'
        f'<div class="sechead"><h2>Power ratings</h2>'
        f'{theme.filter_bar("power-div", "power-table", "Conference", group_opts, "Click a column to sort")}</div>'
        + theme.table('power-table', [('#', ''), ('Team', 'l'), ('Record', ''), ('Rating', ''), ('Goaltending', 'opt'),
                                      ('Luck', '')], rows)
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
            f'{theme.filter_bar("value-div", "value-table", "Conference", group_opts, "Negative = unlucky")}</div>'
            + theme.table('value-table', [('Team', 'l'), ('G', 'opt'), ('W-L-OTL', ''), ('Pts', 'opt'), ('xG Pts', 'opt'),
                                          ('Pts − xG Pts', ''), ('Goal Pts', 'opt'), ('Pts − Goal Pts', 'opt'), ('GD', 'opt'),
                                          ('xGD', 'opt'), ('1-goal', 'opt'), ('OT/SO', 'opt'), ('Composite', ''),
                                          ('Luck', '')], rows)
            + theme.method_note(
                f'All in standings points. <b>xG Pts</b>: the points a team\'s expected-goal differential supports '
                f'(about {vm.PTS_PER_GOAL:g} points per goal of differential). <b>Goal Pts</b>: the same from actual goal '
                f'differential, so running ahead of it means close-game, overtime and shootout luck. '
                f'Expected goals are at 5-on-5 only, so a great or poor power play can look like luck here. '
                f'<b>1-goal</b> is regulation one-goal games; <b>OT/SO</b> overtime and shootout games: both close to coin '
                f'flips. Composite = average of the two points gaps. One caution: a great goalie also shows up as "luck" '
                f'against expected goals, so check the goalie table below before calling a team lucky. Unlucky / Lucky '
                f'thresholds grow with games played (at least {vm.SPOT_MIN:g} / {vm.STRONG_MIN:g} points, or '
                f'{vm.SPOT_RATE:.0%} / {vm.STRONG_RATE:.0%} of games).')
            + f'<div class="sechead"><h2>Goalies</h2><span class="hint">Goals saved above expected per game, shrunk toward '
              f'last season (half weight) or average</span></div>'
            + theme.table('goalie-table', [('Goalie', 'l'), ('Team', 'l'), ('Starts', ''), ('GSAx / game', '')], g_rows))

    # --- Games tab ---
    sections, spots, features, plog, texts, panels, home_feat = '', [], [], [], {}, {}, []
    mprof = info['mu_prof']
    sigs = {t: (signal(t), comp.get(t)) for t in comp}
    for day, games in days:
        cards = ''
        for g in games:
            pre = ex.pregame_line('nhl', g['game_id'], g['home'], g['away']) if g['score'] else None
            if pre is not None:     # finished game: our line as logged before the puck drop, not rebuilt from post-game ratings
                g['margin'], g['p'] = pre, m.prob_from_margin(pre, TOTAL)
            p = g['p']
            proj = _side_text(short(g['home']) if p >= 0.5 else short(g['away']), p if p >= 0.5 else 1 - p) if p == p else '—'
            pm = g['p_mkt']
            mkt = (_side_text(short(g['home']) if pm >= 0.5 else short(g['away']), pm if pm >= 0.5 else 1 - pm)
                   + (f" ({g['market_book']})" if g.get('market_book') else '') if pm else mr.no_line(g) if not g['score'] else '—')
            hfa_g = 0.0 if g['neutral'] else HFA_GOALS
            why = ex.why_row([('Ratings', g['margin'] - hfa_g), ('Home ice', hfa_g)], g['margin'], np.nan, g['home'], g['away'],
                             short, unit=' goals', digits=2)
            line_html, goalie_html, inj_html = _move_row(g, short), _goalie_row(g, short), _injury_row(g, short)
            has_mu, mu_html = g['home'] in mprof and g['away'] in mprof, ''
            if has_mu:
                mu_html = mu.card_row(g['game_id'], mu.headline(mprof, mu.HOCKEY_CATS, g['away'], g['home'], short))
                hk = mu.hockey_extra(g['away'], g['home'], short, info['mu_units'], info['goalies'], {t: _starter(g, t, short, info['goalies']) for t in (g['away'], g['home'])})
                panels[g['game_id']] = mu.panel(g['away'], g['home'], short, mprof, mu.HOCKEY_CATS, [], {}, _when(g), hockey=hk)
            # Pop-up card (same as NFL / CFB / CBB): Research Assistant, line and goalies first, the rest under Full details
            move = (gr.card_row('nhl', g['game_id'], g['margin'], g['mkt_margin'], g['home'], g['away'],
                                short(g['home']), short(g['away']), bool(g['score']), probs=(p, pm), kick=g['kick'])
                    + inj_html + line_html + goalie_html + mu_html + why)
            blurb = gr.blurb('nhl', g['game_id'], g['margin'], g['mkt_margin'], bool(g['score']), names=short_map, kick=g['kick'],
                             teams=tuple((t, short_map.get(t, t)) for t in (g['away'], g['home'])))
            texts[g['game_id']] = (proj, mkt)
            side = lambda t: {'name': full.get(t, t), 'short': short(t), 'logo': logo(t), 'rating': info['rating'].get(t, np.nan), 'sd': sd,
                              'key': t, 'signal': pill(t), 'color': color.get(t, ''), 'fmt': G2}
            card = theme.game_card(mr.when(g), 'Neutral site' if g['neutral'] else '',
                                   side(g['away']), side(g['home']), proj, mkt, g['score'], mr.gap_html('nhl', _gap(g)), move=move, edge_label='Gap',
                                   gid=g['game_id'], popup=True, blurb=blurb, facts=inj_html + line_html + goalie_html,
                                   nums=(100 * p, 100 * pm) if p == p and pm else None)
            cards += card
            reasons = info['featured'].get(g['game_id'])
            if reasons:
                d = {'sport': 'nhl', 'kick': g['kick'], 'plural': True, 'game_id': g['game_id'], 'away': short(g['away']), 'home': short(g['home']), 'when': _when(g),
                     'reasons': reasons, 'value_unit': 'points',
                     'preview_html': mr.preview('nhl', short(g['away']), short(g['home']), proj, mkt, _gap(g), [
                         'Check before the game: the starting goalies and the morning injury news.']),
                     'signals': {short(t): sigs[t] for t in (g['away'], g['home']) if t in sigs}}
                grid = mu.panel(g['away'], g['home'], short, mprof, mu.HOCKEY_CATS, [], {}, head=False, hockey=hk) if has_mu else ''
                features.append(fx.card(d, card, grid, fx.notes(d)))
                home_feat.append({'gid': g['game_id'], 'kick': g['kick'], 'away': short(g['away']), 'home': short(g['home']), 'away_key': g['away'],
                                  'home_key': g['home'], 'ours': proj, 'market': mkt, 'market_num': g['mkt_margin']})
            if not g['started']:
                news = bool(g['p_open'] and g['p_mkt'] and abs(100 * (g['p_mkt'] - g['p_open'])) >= NEWS_PCT)
                plog.append({'game_id': g['game_id'], 'kickoff': g['kick'], 'home': g['home'], 'away': g['away'],
                             'neutral': g['neutral'], 'ours': g['margin'], 'market': g['mkt_margin'],
                             'opened': g['open_margin'],
                             'confidence': None,
                             'flags': ['news'] if news else [], 'sources': {}, 'hfa': hfa_g,
                             'context': {'scale': SCALE, 'gap_verdict': gr.verdict('nhl', g['game_id']),
                                         'signals': {t: signal(t) for t in (g['away'], g['home']) if signal(t)},
                                         'probs': [round(p, 4), round(1 - p, 4)],
                                         'mkt_probs': [round(g['p_mkt'], 4), round(1 - g['p_mkt'], 4)] if g['p_mkt'] else None}})
        sections += (f'<div class="sechead"><h2>{day.strftime("%A, %b %d").replace(" 0", " ")}</h2>'
                     f'<span class="hint">{len(games)} game{"" if len(games) == 1 else "s"} · win probabilities include '
                     f'{HFA_GOALS:g} goals of home ice</span></div><div class="games">{cards}</div>')
    ex.write_home_featured('nhl', home_feat)
    ex.write_spots('nhl', [])          # market-based line: no priced edges, nothing for Best spots
    ex.log_projections('nhl', plog)
    now = pd.Timestamp.now(tz='America/New_York')
    gr.write_candidates('nhl', [{'gid': str(p['game_id']), 'kick': p['kickoff'], 'home': p['home'], 'away': p['away'],
                                 'home_name': short(p['home']), 'away_name': short(p['away']),
                                 'ours': p['ours'], 'market': p['market'], 'opened': p.get('opened'),
                                 'sources': {},
                                 'ours_text': texts.get(p['game_id'], ('', ''))[0], 'market_text': texts.get(p['game_id'], ('', ''))[1]}
                                for p in plog if pd.Timestamp(p['kickoff']) > now], wire={})   # Research Assistant (refresh_gap_research.md)
    featured_html = fx.tab(''.join(features), ('Game of the Day', 'The best matchup on the board by our power ratings'),
                           'No games left to play in the next two days.', gaps=True)
    games_html = (
        (sections or '<p class="hint">No NHL games in the next week.</p>')
        + theme.method_note(
            mr.METHOD + f'Our number is shown as the favorite\'s chance to win (overtime and shootouts included) and its fair '
            f'moneyline. <b>Market</b> is Pinnacle\'s moneyline with the bookmaker\'s margin removed. Gaps of '
            f'{mr.GAP_STRONG["nhl"]:g}% or more are highlighted. <b>Goalies</b> shows our number with each of a team\'s two '
            f'most-used goalies, because starters are often not known until game day. A goalie who has not played in '
            f'{GOALIE_AWAY_DAYS} days is left out. A market move of {NEWS_PCT:g}% or more is flagged: it usually means a '
            f'goalie change or injury news. <b>Injury check</b> is our Research Assistant\'s game-day look at the injury news: '
            f'we have no live NHL injury feed, so check again close to the game. Its win-chance effects are rough estimates from scoring and ice time, and are not in '
            f'our number. <b>Matchup</b> compares each team\'s '
            f'chances, goals and goaltending with the team it faces.'))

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
              ('value', 'Value Metrics', value_html), ('games', 'Games', games_html)],
        footer='AlphaPoint Sports · Data: The Odds API, PuckAPI · '
               'Not financial or gambling advice',
        extra=ex.team_modal(teams) + mu.templates(panels))
    theme.write_outputs(page, HTML_OUTPUT, SHARE_OUTPUT, 'NHL_NO_BROWSER')


# ==========================================
# 5. MAIN
# ==========================================
def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print('\n' + '█' * 80)
    print(f'  ALPHAPOINT SPORTS — NHL DASHBOARD  |  {SEASON - 1}-{str(SEASON)[2:]}')
    print('█' * 80)

    print('\n[1/2] Scores, expected goals & goalies (PuckAPI), schedule & lines (The Odds API)...')
    tm = mr.teams('nhl')
    res, xg, goalies = pf.nhl_scores(), pf.nhl_teams(), pf.nhl_goalies()
    if res is None or xg is None or goalies is None:
        print('  ! No NHL scores or stats from PuckAPI.')
        return
    baseline = m.team_goalie_baseline(goalies)
    metrics = vm.compute_metrics(res, xg)
    print(f'  {len(res)} games ({int((res["end"] != "REG").sum())} past regulation), {len(xg)} teams, {len(goalies)} goalies; '
          f'value metrics for {len(metrics)} teams')

    print('[2/2] Ratings, games & dashboard...')
    days = mr.slate('nhl', GAME_DAYS, res)
    mkt_line = mr.build('nhl', [g['kick'] for _, gs in days for g in gs])
    if len(mkt_line.rating) < 32:
        print('  ! No NHL ratings yet: not enough past lines.')
        return
    lines_fresh = mr.add_markets('nhl', days)
    global HFA_GOALS
    HFA_GOALS = round(mkt_line.hfa, 2)
    power = tm.assign(composite=tm['abbr'].map(mkt_line.rating), group=tm['abbr'].map(TEAM_GROUP).fillna(''))
    power['rank'] = power['composite'].rank(ascending=False, method='min')
    power = power.sort_values('composite', ascending=False).reset_index(drop=True)
    rating, rk = dict(zip(power['abbr'], power['composite'])), dict(zip(power['abbr'], power['rank']))
    pct = lambda x: None if x != x else round(100 * m.prob_from_margin(x, TOTAL), 1)      # line history is kept in home win %
    firsts = mk.record_history('nhl', [{'game_id': g['game_id'], 'market': pct(g['market']), 'kalshi': None}
                                       for _, gs in days for g in gs if not g['started']])
    for _, gs in days:
        for g in gs:
            f = firsts.get(g['game_id'])
            g['opened'] = np.nan if f is None else float(m.margin_from_prob(float(f) / 100, TOTAL))
            project(g, rating, goalies, baseline)
    sk = pf.nhl_skaters()
    if sk is not None:
        sk['pct'] = [100 * m.prob_from_margin(v, TOTAL) - 50 for v in sk['value']]
        SKATERS[:] = sk[sk['pct'] >= EFFECT_MIN].to_dict('records')
        TEAM_DATES.update({t: sorted(res.loc[(res['home'] == t) | (res['away'] == t), 'date'].astype(str).str[:10]) for t in tm['abbr']})
        print(f'  Skaters: {len(sk)} rated, {len(SKATERS)} worth {EFFECT_MIN:g}% or more, {sum(s["pct"] >= 3 for s in SKATERS)} worth 3%, most {sk["pct"].max():.1f}%')
    units = mu.hockey_units(res, xg)
    print(f'  Matchups: {len(units)} teams, {int(units.isna().any(axis=1).sum())} with a stat missing')
    print(f'  {sum(len(g) for _, g in days)} games over {len(days)} days, {sum(g["market"] == g["market"] for _, gs in days for g in gs)} with a line; '
          f'{sum(len(g["swing"]) for _, gs in days for g in gs)} teams with two goalies to compare')
    json.dump({'sport': 'nhl', 'games': [], 'teams': {}}, open('injury_candidates_nhl.json', 'w'))      # the research run expects the file

    gr.PRO_FACTS['nhl'] = pro_facts.nhl(mkt_line, res, goalies, baseline, dict(zip(tm['abbr'], tm['short'])), pd.Timestamp.now(tz=mr.ET).date())

    featured = {}
    for day, gs in days:          # Game of the Day: the best matchup still to play
        live = [g for g in gs if not g['started'] and g['home'] in rating and g['away'] in rating]
        if not live:
            continue
        best = max(live, key=lambda g: rating[g['home']] + rating[g['away']] - 0.5 * abs(g['margin']))
        featured[best['game_id']] = [f'Game of the Day · {day.strftime("%a %b %d").replace(" 0", " ")}',
                                     f'#{int(rk[best["away"]])} vs #{int(rk[best["home"]])} in our power ratings']
        if len(featured) == 2:
            break
    daily = lambda label, path: (label, ex.fetched(path)[0], True)
    generate_html(power, metrics, days, {
        'history': ex.snapshot_ratings('nhl', rating), 'records': m.records(res), 'results': res, 'rating': rating, 'rank': rk,
        'freshness': [daily('Scores', 'nhl_feed_scores.csv'), daily('Expected goals', 'nhl_feed_teams.csv'), lines_fresh],
        'baseline': baseline, 'goalies': goalies, 'featured': featured,
        'mu_units': units, 'mu_prof': mu.profiles(units, mu.HOCKEY_CATS, []) if len(units) else {}})


if __name__ == '__main__':
    main()
