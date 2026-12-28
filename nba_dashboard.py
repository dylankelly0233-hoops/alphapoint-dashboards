"""
nba_dashboard.py
AlphaPoint Sports — NBA Power & Value Dashboard
Dylan Kelly

Same design as the other dashboards:
  1. Power Ratings  — market_rating.py: past Pinnacle lines + final scores, in points vs. an average team
  2. Value Metrics  — wins over expectation from nba_value_metrics.py
  3. Games          — the next three game days: our line (with home court and back-to-backs), Pinnacle's spread, the gap
  4. Futures        — season simulations (futures.py)
  5. Injury Wire    — balldontlie's injury list filtered to players who matter by minutes
Data: The Odds API (Pinnacle) and balldontlie (NBA ALL-STAR plan). No ESPN, Sagarin or TeamRankings since 2026-12-06.
"""

import os
from datetime import datetime

import numpy as np
import pandas as pd

import dashboard_theme as theme
import extras as ex
import gap_research as gr
import featured as fx
import injury_wire as wire
import markets as mk
import market_rating as mr
import nba_props
import nba_shadow
import odds_api as oa
import pro_facts
import pro_feeds as pf
import matchups as mu
import nba_value_metrics as vm
import situational as sit
import systems as sy
import futures as fut

# ==========================================
# 1. CONFIGURATION
# ==========================================
SEASON          = vm.SEASON
HTML_OUTPUT     = 'nba_dashboard.html'
SHARE_OUTPUT    = 'nba_dashboard_share.html'
CACHE_HOURS     = 6

HFA_POINTS      = 2.0      # home-court edge; replaced by the fitted one (market_rating.py) on every build
SCALE           = 1.0
GAME_DAYS       = 3

DIVISIONS = {
    'Atlantic': ['BOS', 'BKN', 'NY', 'PHI', 'TOR'], 'Central': ['CHI', 'CLE', 'DET', 'IND', 'MIL'],
    'Southeast': ['ATL', 'CHA', 'MIA', 'ORL', 'WSH'], 'Northwest': ['DEN', 'MIN', 'OKC', 'POR', 'UTAH'],
    'Pacific': ['GS', 'LAC', 'LAL', 'PHX', 'SAC'], 'Southwest': ['DAL', 'HOU', 'MEM', 'NO', 'SA'],
}
CONFERENCE = {d: ('East' if d in ('Atlantic', 'Central', 'Southeast') else 'West') for d in DIVISIONS}
TEAM_GROUP = {t: f'{CONFERENCE[d]} {d}' for d, ts in DIVISIONS.items() for t in ts}   # filter value ("East" matches all East)
DIVISION_OF = {t: d for d, ts in DIVISIONS.items() for t in ts}                          # label shown under team names


# ==========================================
# 2. LINE HISTORY
# ==========================================
def first_lines(days):
    """Logs today's lines; {game_id: the first line we saw}."""
    return {str(k): v for k, v in mk.record_history('nba', [
        {'game_id': g['game_id'], 'market': None if g['market'] != g['market'] else g['market'], 'kalshi': None}
        for _, gs in days for g in gs if not g['started']]).items()}


def _when(g):
    return g['kick'].strftime('%a %m/%d · ') + g['kick'].strftime('%I:%M %p').lstrip('0') + ' ET'


def team_log(box, spreads, abbr, names):
    """A team's finished games in date order, with the closing spread and ATS result."""
    sp = {str(gid): (h, s) for gid, h, s in zip(spreads['game_id'], spreads['home_team'], spreads['spread'])}
    out = []
    if box.empty:
        return out
    for g in box[box['team'] == abbr].sort_values('date').itertuples():
        home_team, spread = sp.get(str(g.game_id), (None, None))      # home perspective, negative = home favored
        line = None if spread is None or spread != spread else (spread if home_team == abbr else -spread)
        where = 'vs' if g.home == 1 else '@' if g.home == -1 else 'n'
        out.append(ex.log_row(g.date, names.get(g.opponent, g.opponent), where, g.pts, g.opp_pts, line))
    return out


# ==========================================
# 4. HTML
# ==========================================
def _line_text(team, pts):
    return 'PICK' if pts < 0.25 else f'{theme.esc(team)} −{theme.spread_num(pts)}'


def _pill(c, games):
    spot, strong = vm.thresholds(games)
    return theme.signal_pill(c, spot, strong)


def _signal(c, games):
    spot, _ = vm.thresholds(games)
    return '' if c is None or c != c else 'BUY' if c < -spot else 'SELL' if c > spot else ''


def _feed_time():
    """When the injury list was last read (the cards used to show an old curated file's time)."""
    try:
        return datetime.fromtimestamp(os.path.getmtime('news_cache_nba_injuries.json')).astimezone().isoformat()
    except OSError:
        return None


def whos_out_row(away, home, short):
    """Card front (Dylan, 2026-12-06: every sport's card at the NFL level): who is out or questionable on each team."""
    lines = []
    for t in (away, home):
        bits = []
        for r in pro_facts.WHO.get(t) or []:
            n = r['missed']
            how = ('not played this season' if r['never'] else f"{n} straight game{'' if n == 1 else 's'} missed" if n else 'played last game')
            pts = f", ≈{r['pts']:g} pts{'' if any(x in r['status'] for x in pro_facts.GONE) else ' if he sits'}" if r['pts'] else ''
            bits.append(f"{r['player']} ({r['status']}, {how}{pts})")
        if bits:
            lines.append(f'<span class="inj"><b>{theme.esc(short.get(t, t))}:</b> {theme.esc(", ".join(bits))}</span>')
    if not lines:
        return ''
    when = _feed_time()
    return (f'<div class="lmove injrow">{theme.k("Who\'s out")}<span class="injlist">{"".join(lines)}</span>'
            + (f'<span class="hint injasof">Injury list read {theme.esc(gr.when_text(when))}</span>' if when else '') + '</div>')


def generate_html(power, metrics, days, info):
    top8 = set(power.loc[power['rank'] <= 8, 'abbr'])         # featured games: both teams in our top quarter
    _c = lambda v: v if isinstance(v, str) else ''
    _alt = dict(zip(power['abbr'], power['alt'])) if 'alt' in power else {}
    _col = dict(zip(power['abbr'], power['color']))
    logo = lambda t: theme.team_badge(f'nba_{t}', t, _c(_col.get(t)), _c(_alt.get(t))) if t in _col else None
    short = dict(zip(power['abbr'], power['short']))
    full = dict(zip(power['abbr'], power['name']))
    color = {r.abbr: ('#' + r.color) if isinstance(r.color, str) and r.color else '' for r in power.itertuples()}
    sd = float(power['composite'].std())
    rating = dict(zip(power['abbr'], power['composite']))
    comp = dict(zip(metrics['Team'], metrics['Composite'])) if not metrics.empty else {}
    gp = dict(zip(metrics['Team'], metrics['G'])) if not metrics.empty else {}
    record = info['records']
    group_opts = [('East', 'East'), ('West', 'West')] + [(f'{CONFERENCE[d]} {d}', d) for d in DIVISIONS]
    mild = 0.5

    # --- Power tab ---
    ranked = power.sort_values('composite', ascending=False, na_position='last')
    rows = ''
    for i, r in enumerate(ranked.itertuples(), 1):
        c = comp.get(r.abbr)
        rows += (f'<tr data-group="{theme.esc(r.group)}"><td class="rank">{i}</td>'
                 f'<td class="l">{theme.team_cell(r.name, logo(r.abbr), DIVISION_OF.get(r.abbr, ''), r.abbr)}</td>'
                 f'<td class="muted">{record.get(r.abbr, "0-0")}</td>'
                 f'<td data-v="{r.composite}">{theme.rating_chip(r.composite, sd)}</td>'
                 f'<td data-v="{"" if c is None else c}">{_pill(c, gp.get(r.abbr, 0))}</td></tr>')
    top5 = [(r.short, logo(r.abbr), theme.rating_chip(r.composite, sd), DIVISION_OF.get(r.abbr, '')) for r in ranked.head(5).itertuples()]

    def flagged(sign):
        if metrics.empty:
            return []
        hits = [r for r in metrics.itertuples() if sign * r.Composite > vm.thresholds(r.G)[0]]
        hits.sort(key=lambda r: sign * -r.Composite)
        return [(short.get(r.Team, r.Team), logo(r.Team), _pill(r.Composite, r.G), f'{r.W}-{r.L} · {r.Composite:+.2f}')
                for r in hits[:5]]
    early = f'Value metrics begin once teams have played {vm.MIN_GAMES} games.' if metrics.empty else ''
    hist = info['history']
    moved, base = ex.movers(hist, power['abbr'])
    movers_html = ex.movers_card(moved, base, lambda t: (short.get(t, t), logo(t), DIVISION_OF.get(t, '')),
                                 ex.tracking_since(hist))
    power_html = (
        ex.freshness_bar(info['freshness'])
        + f'<div class="grid3">{theme.summary_card("Top 5 power ratings", top5)}{movers_html}'
        f'{theme.summary_card("Unluckiest teams", flagged(-1), early or "Record · wins under expectation (W − xW).")}'
        f'{theme.summary_card("Luckiest teams", flagged(1), early or "Record · wins over expectation (W − xW).")}</div>'
        f'<div class="sechead"><h2>Power ratings</h2>'
        f'{theme.filter_bar("power-div", "power-table", "Conference", group_opts, "Click a column to sort")}</div>'
        + theme.table('power-table', [('#', ''), ('Team', 'l'), ('Record', ''), ('Rating', ''), ('Luck', '')], rows)
        + theme.method_note(
            mr.METHOD + f'<b>Rating</b> is points above or below an average NBA team (0.0); the gap between two teams is the '
            f'projected margin on a neutral court. <b>Biggest movers</b> compares today\'s rating with the one saved about a '
            f'week earlier. Click any team for its page.'))

    # --- Value tab ---
    if metrics.empty:
        value_html = ('<div class="sechead"><h2>Wins over expectation</h2></div>'
                      f'<div class="card summary"><p class="empty">Value metrics appear once teams have played '
                      f'{vm.MIN_GAMES} games.</p></div>')
    else:
        rows = ''
        for r in metrics.sort_values('Composite').itertuples():
            close = f'{r.Close_W}-{r.Close_L}'
            close_cls = 'num pos' if r.Close_L - r.Close_W >= 3 else 'num neg' if r.Close_W - r.Close_L >= 3 else 'num'
            rows += (f'<tr data-group="{theme.esc(TEAM_GROUP.get(r.Team, ""))}">'
                     f'<td class="l">{theme.team_cell(full.get(r.Team, r.Team), logo(r.Team), DIVISION_OF.get(r.Team, ""), r.Team)}</td>'
                     f'<td class="muted">{r.G}</td><td>{r.W}-{r.L}</td>'
                     f'{theme.num_td(r.Pyth_xW, "{:.1f}", "muted")}{theme.diff_td(r.Pyth_Diff, mild)}'
                     f'{theme.num_td(r.Shoot_xW, "{:.1f}", "muted")}{theme.diff_td(r.Shoot_Diff, mild)}'
                     f'{theme.num_td(r.Veg_xW, "{:.1f}", "muted")}{theme.diff_td(r.Veg_Diff, mild)}'
                     f'<td class="{close_cls}" data-v="{r.Close_W - r.Close_L}">{close}</td>'
                     f'{theme.num_td(r.Opp3P_Luck, "{:+.1f}", "num muted")}'
                     f'{theme.diff_td(r.Composite, mild)}<td>{_pill(r.Composite, r.G)}</td></tr>')
        value_html = (
            f'<div class="sechead"><h2>Wins over expectation</h2>'
            f'{theme.filter_bar("value-div", "value-table", "Conference", group_opts, "Negative = unlucky")}</div>'
            + theme.table('value-table', [('Team', 'l'), ('G', 'opt'), ('W-L', ''), ('Margin xW', 'opt'), ('Margin W−xW', ''),
                                          ('Shooting xW', 'opt'), ('Shooting W−xW', 'opt'), ('Vegas xW', 'opt'), ('Vegas W−xW', 'opt'),
                                          ('Close W-L', 'opt'), ('Opp 3P% vs avg', 'opt'), ('Composite', ''), ('Luck', '')], rows)
            + theme.method_note(
                f'<b>Margin</b>: Pythagorean expected wins from points scored and allowed (exponent {vm.PYTHAG_EXP:g}); '
                f'winning more than the margin supports usually means close-game luck. <b>Shooting</b>: each game replayed '
                f'with expected 3-point and free-throw shooting (opponent 3P% set to the league average, since defenses barely '
                f'control it; own 3P% and FT% set to the team\'s season rates). <b>Vegas</b>: wins vs. what the closing spreads '
                f'implied, over the games we have lines for. <b>Close W-L</b>: games decided by {vm.CLOSE_MARGIN} or fewer points or in overtime. <b>Opp 3P% vs '
                f'avg</b>: how far opponents\' 3-point shooting has run above (+) or below (−) the league average. Composite = '
                f'average of Margin, Shooting and Vegas. Unlucky / Lucky thresholds grow with games played (at least '
                f'{vm.SPOT_MIN:g} / {vm.STRONG_MIN:g} wins, or {vm.SPOT_RATE:.0%} / {vm.STRONG_RATE:.0%} of games).'))

    # --- Games tab ---
    sections, spots, panels, features, plog, home_feat = '', [], {}, [], [], []
    for day, games in days:
        cards = ''
        for g in games:
            h_r, a_r = rating.get(g['home'], np.nan), rating.get(g['away'], np.nan)
            margin = SCALE * (h_r - a_r) + (g['hfa'])
            pre = ex.pregame_line('nba', g['game_id'], g['home'], g['away']) if g['score'] else None
            if pre is not None:     # finished game: our line as logged before tip-off, not one rebuilt from post-game ratings
                margin = pre
            pm = theme.round_half(margin)
            proj = '—' if pd.isna(pm) else _line_text(short[g['home']] if pm >= 0 else short[g['away']], abs(pm))
            mkt = ((mr.no_line(g) if not g['score'] else '—') if pd.isna(g['market'])
                   else _line_text(short[g['home']] if g['market'] >= 0 else short[g['away']], abs(g['market']))
                   + (f" ({g['market_book']})" if g.get('market_book') else ''))
            side = lambda t, rt: {'name': full.get(t, t), 'short': short.get(t, ''), 'logo': logo(t), 'rating': rt, 'sd': sd, 'key': t,
                                  'signal': _pill(comp.get(t), gp.get(t, 0)), 'color': color.get(t, '')}
            when = mr.when(g)
            line_html = ex.line_move(info['opened'].get(g['game_id']), g['market'], pm, short[g['home']], short[g['away']],
                                     'First seen').replace('before trusting the edge', 'first')
            who_html = '' if g['score'] else whos_out_row(g['away'], g['home'], short)
            move = who_html
            if not g['score'] and not pro_facts.WHO:          # no lineup facts this build: the plain injury row
                move += ex.injury_card_row(info.get('inj_cards'), g['away'], g['home'], lambda t: short.get(t, t), sport='nba', gen=_feed_time())
            move += ex.why_row([('Ratings', margin - g['hfa']), ('Home court', 0.0 if g['neutral'] else HFA_POINTS)]
                               + [(f'{short.get(t, t)} back-to-back', -p if t == g['home'] else p) for t, p in g['rest_parts']],
                               margin, g['market'], g['home'], g['away'], lambda t: short.get(t, t))
            # Pop-up card (same as NFL / CFB / CBB): Research Assistant and line first, the rest under Full details
            move = (gr.card_row('nba', g['game_id'], margin, g['market'], g['home'], g['away'],
                                short.get(g['home'], g['home']), short.get(g['away'], g['away']), bool(g['score']),
                                sharp=info['sharp'].get(frozenset((g['home'], g['away']))) if g['market'] == g['market'] else None,
                                opened=info['opened'].get(g['game_id']), kick=g['kick'])
                    + line_html + move)
            blurb = gr.blurb('nba', g['game_id'], margin, g['market'], bool(g['score']), names=short, kick=g['kick'],
                             teams=tuple((t, short.get(t, t)) for t in (g['away'], g['home'])))
            tot = info['sharp'].get(frozenset((g['home'], g['away'])), {}).get('now', (None, None))[1] if g['cold'] else None
            coldl = (sy.nba_cold_over(info['cold3'], g['home'], g['away'], bool(g['score']), tot)
                     + sy.nba_cold_season(info['season3'], g['home'], g['away'], bool(g['score']), tot)) if g['cold'] else []
            move += sy.tag_html(coldl, theme.esc, k=theme.k)          # tracking only, not on Best spots
            mprof = info['mu_prof']
            if g['home'] in mprof and g['away'] in mprof:
                nm = lambda t: short.get(t, t)
                move += mu.card_row(g['game_id'], mu.headline(mprof, mu.BASKETBALL_CATS, g['away'], g['home'], nm))
                panels[g['game_id']] = mu.panel(
                    g['away'], g['home'], nm, mprof, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES, info['mu_games'], _when(g),
                    ex.line_text(nm(g['home']), nm(g['away']), pm) if not pd.isna(pm) else '',
                    mu.pace_line(info['mu_units'], g['away'], g['home'], nm))
            venue = ' · '.join(x for x in ('Neutral site' if g['neutral'] else '',
                                           sit.describe_rest(g['rest_parts'], lambda t: short.get(t, t))) if x)
            card = theme.game_card(when, venue, side(g['away'], a_r), side(g['home'], h_r),
                                   proj, mkt, g['score'],
                                   mr.gap_html('nba', pm - g['market']), move=move, edge_label='Gap',
                                   gid=g['game_id'], popup=True, blurb=blurb, facts=who_html + line_html)
            cards += card
            reasons = info['featured'].get(g['game_id'])
            if reasons:
                nm = lambda t: short.get(t, t)
                has_mu = g['home'] in mprof and g['away'] in mprof
                head = mu.headline(mprof, mu.BASKETBALL_CATS, g['away'], g['home'], nm) if has_mu else None
                d = {'sport': 'nba', 'kick': g['kick'], 'game_id': g['game_id'], 'away': nm(g['away']), 'home': nm(g['home']), 'neutral': g['neutral'],
                     'reasons': reasons, 'when': _when(g), 'plural': True,
                     'lead': (f"Our Game of the Day: the {full.get(g['away'])} (#{int(power.set_index('abbr').at[g['away'], 'rank'])} "
                              f"in our power ratings) visit the {full.get(g['home'])} "
                              f"(#{int(power.set_index('abbr').at[g['home'], 'rank'])})."),
                     'ours': margin, 'market': g['market'], 'opened': info['opened'].get(g['game_id']),
                     'mismatch': head[0] if head else None,
                     'signals': {nm(t): (_signal(comp.get(t), gp.get(t, 0)), comp[t]) for t in (g['away'], g['home'])
                                 if comp.get(t) is not None},
                     'injuries': {nm(t): fx.injuries(info['wire'], t) for t in (g['away'], g['home'])},
                     'preview_html': mr.preview('nba', nm(g['away']), nm(g['home']), proj, mkt, pm - g['market'])}
                grid = (mu.panel(g['away'], g['home'], nm, mprof, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES, info['mu_games'],
                                 extra=mu.pace_line(info['mu_units'], g['away'], g['home'], nm), head=False) if has_mu else '')
                features.append(fx.card(d, card, grid, fx.notes(d)))
                home_feat.append({'gid': g['game_id'], 'kick': g['kick'], 'away': nm(g['away']), 'home': nm(g['home']), 'away_key': g['away'],
                                  'home_key': g['home'], 'ours': proj, 'market': mkt, 'market_num': g['market']})
            hfa_g = g['hfa']
            plog.append({'game_id': g['game_id'], 'kickoff': g['kick'], 'home': g['home'], 'away': g['away'],
                         'neutral': g['neutral'], 'ours': margin, 'market': g['market'],
                         'opened': info['opened'].get(g['game_id']),
                         'confidence': None,
                         'flags': ['news'] if ex.news_move(info['opened'].get(g['game_id']), g['market']) else [],
                         'sources': g['shadow'],
                         'hfa': hfa_g - g['rest_adj'],   # logged home edge = home court only (calibrate.py)
                         'context': {'scale': SCALE, 'gap_verdict': gr.verdict('nba', g['game_id']), 'track': [[x['key'], x['side']] for x in coldl] or None, 'total': [None, tot] if tot else None, 'rest': g['rest_parts'] or None, 'inj': g.get('inj_parts') or None, 'signals': {t: s for t in (g['away'], g['home']) if (s := _signal(comp.get(t), gp.get(t, 0)))},
                                     'mu_side': mu.headline_side(mprof, mu.BASKETBALL_CATS, g['away'], g['home'])
                                     if g['home'] in mprof and g['away'] in mprof else None}})
        sections += (f'<div class="sechead"><h2>{day.strftime("%A, %b %d").replace(" 0", " ")}</h2>'
                     f'<span class="hint">{len(games)} game{"" if len(games) == 1 else "s"} · projected lines include '
                     f'{HFA_POINTS:.1f} points of home court</span></div><div class="games">{cards}</div>')
    ex.write_home_featured('nba', home_feat)
    ex.write_spots('nba', [])          # market-based line: no priced edges, nothing for Best spots
    ex.log_projections('nba', plog)
    now = pd.Timestamp.now(tz='America/New_York')
    gr.write_candidates('nba', [{'gid': str(p['game_id']), 'kick': p['kickoff'], 'home': p['home'], 'away': p['away'],
                                 'home_name': short.get(p['home'], p['home']), 'away_name': short.get(p['away'], p['away']),
                                 'ours': p['ours'], 'market': p['market'], 'opened': p.get('opened'),
                                 'sources': {}}
                                for p in plog if pd.Timestamp(p['kickoff']) > now], wire=info['wire']['items'], sharp=info['sharp'])   # Research Assistant (refresh_gap_research.md)
    featured_html = fx.tab(''.join(features), ('Game of the Day', 'The best matchup on the board by our power ratings'),
                           'No games left to play in the next two days.', gaps=True)
    games_html = (
        (sections or '<p class="hint">No NBA games in the next ten days.</p>')
        + theme.method_note(
            mr.METHOD + f'Home court is worth {HFA_POINTS:.1f} points right now, also read from the lines. Gaps of '
            f'{mr.GAP_STRONG["nba"]:g}+ points are highlighted. <b>Line</b> shows the spread when we first saw the game and '
            f'where it is now. <b>Back-to-backs</b>: a team that played the day before '
            f'gets a little taken off, as the closing line does. Injuries are not in our line: they are one of the things a gap can be.'))

    # --- Injury Wire tab ---
    wire_games = [{'away': g['away'], 'home': g['home'], 'when': _when(g)} for _, gs in days for g in gs]
    injury_html = theme.injury_tab(
        wire_games, info['wire'], lambda t: (full.get(t, t), logo(t)),
        f'Source: balldontlie injury list. Who matters is judged by minutes per game this season: {wire.NBA_STAR_MPG}+ '
        f'minutes is a key player, {wire.NBA_ROTATION_MPG}+ a rotation player.')

    # --- Team pages ---
    trend = ex.series(hist)
    vrow = {r.Team: r for r in metrics.itertuples()} if not metrics.empty else {}
    box, spreads = info['results']
    teams = {}
    for i, r in enumerate(ranked.itertuples(), 1):
        v = vrow.get(r.abbr)
        mets = [('Margin', v.Pyth_Diff), ('Shooting', v.Shoot_Diff), ('Vegas', v.Veg_Diff), ('Composite', v.Composite)] if v else []
        teams[r.abbr] = ex.team_entry(r.name, TEAM_GROUP.get(r.abbr, ''), logo(r.abbr), r.composite, sd, i, record.get(r.abbr, '0-0'),
                                      _pill(comp.get(r.abbr), gp.get(r.abbr, 0)), mets, trend.get(r.abbr),
                                      team_log(box, spreads, r.abbr, short))

    page = theme.render_page(
        title='AlphaPoint NBA Dashboard', league='NBA', headline='NBA Power & Value',
        meta_items=[('Season', f'{SEASON - 1}-{str(SEASON)[2:]}'), ('Updated', datetime.now().strftime('%b %d, %I:%M %p'))],
        tabs=[('power', 'Power Ratings', power_html), ('featured', 'Game of the Day', featured_html),
              ('value', 'Value Metrics', value_html), ('games', 'Games', games_html),
              ('futures', 'Futures', info['futures']),
              ('injuries', 'Injury Wire', injury_html)],
        footer='AlphaPoint Sports · Data: The Odds API, balldontlie · Not financial or gambling advice',
        extra=ex.team_modal(teams) + mu.templates(panels))
    theme.write_outputs(page, HTML_OUTPUT, SHARE_OUTPUT, 'NBA_NO_BROWSER')


# ==========================================
# 5. MAIN
# ==========================================
def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print('\n' + '█' * 80)
    print(f'  ALPHAPOINT SPORTS — NBA DASHBOARD  |  {SEASON - 1}-{str(SEASON)[2:]}')
    print('█' * 80)

    print('\n[1/3] Schedule, scores & box scores (balldontlie)...')
    tm = mr.teams('nba')
    done = pf.nba_scores()
    if done is None:
        print('  ! No NBA schedule from balldontlie.')
        return
    players = pf.nba_players(done)
    box = pf.nba_box(done, players)
    print(f'  {len(done)} finished games, {len(box) // 2} with box scores')

    print('[2/3] Lines, ratings & value metrics...')
    days = mr.slate('nba', GAME_DAYS, done)
    cold3, season3, seen = sy.nba_cold3(box, done), sy.nba_season3(box, done), set()
    for _, gs in days:                  # Cold Snap Over and Long Winter Over (tracking): each team's next game only
        for g in sorted(gs, key=lambda g: g['kick']):
            g['cold'] = not seen & {g['home'], g['away']} and bool(
                sy.nba_cold_over(cold3, g['home'], g['away'], bool(g['score'])) or sy.nba_cold_season(season3, g['home'], g['away'], bool(g['score'])))
            if not g['score']:
                seen |= {g['home'], g['away']}
    today = pd.Timestamp.now(tz=mr.ET).date()
    if any(g['cold'] and pd.Timestamp(g['kick']).tz_convert(mr.ET).date() == today for _, gs in days for g in gs):
        oa.ADD_TOTALS.add('nba')        # today's Pinnacle fetches also ask for totals, to grade it
    mkt_line = mr.build('nba', [g['kick'] for _, gs in days for g in gs])
    if len(mkt_line.rating) < 30:
        print('  ! No NBA ratings yet: not enough past lines.')
        return
    lines_fresh = mr.add_markets('nba', days)
    global HFA_POINTS
    HFA_POINTS = round(mkt_line.hfa, 2)
    power = tm.assign(composite=tm['abbr'].map(mkt_line.rating), group=tm['abbr'].map(TEAM_GROUP).fillna(''))
    power['rank'] = power['composite'].rank(ascending=False, method='min')
    power = power.sort_values('composite', ascending=False).reset_index(drop=True)
    rating = dict(zip(power['abbr'], power['composite']))
    past = mkt_line.games
    spreads = pd.DataFrame({'game_id': [pf.game_id(k.tz_convert(mr.ET).strftime('%Y-%m-%d'), a, h) for k, h, a in
                                        zip(pd.to_datetime(past['kick'], utc=True), past['home'], past['away'])],
                            'home_team': past['home'], 'spread': -past['line'].astype(float)})
    metrics = vm.compute_metrics(box, spreads)
    n_b2b = sit.nba_rest(days, done.sort_values('date'))
    for _, gs in days:
        for g in gs:                        # home court + back-to-backs; absences are left for the gap to show
            g['hfa'] = (0.0 if g['neutral'] else HFA_POINTS) + g['rest_adj']
    shadow = nba_shadow.live(past, players, dict(zip(tm['abbr'], tm['name'])))      # logged only, never shown
    for _, gs in days:
        for g in gs:
            v, base = shadow and shadow(g['home'], g['away'], g['neutral']), mkt_line(g['home'], g['away'], g['neutral'])
            g['shadow'] = {} if v is None or base is None else {nba_shadow.LABEL: round(v + g['rest_adj'], 2), mr.LABEL: round(base + g['rest_adj'], 2)}
    nba_props.update(days, players, done, dict(zip(tm['abbr'], tm['name'])))      # private test, logged encrypted, never shown here
    print(f'  {sum(len(g) for _, g in days)} games over {len(days)} days, {sum(g["market"] == g["market"] for _, gs in days for g in gs)} with a line, '
          f'{n_b2b} with a back-to-back; value metrics for {len(metrics)} teams')

    print('[3/3] Injury Wire, futures & dashboard...')
    day_key = int(datetime.now().strftime('%Y%m%d'))
    cands = wire.nba_candidates(day_key, [(g['away'], g['home']) for _, gs in days for g in gs],
                                dict(zip(tm['abbr'], tm['name'])), players)
    wire.write_candidates('nba', cands)
    wire_data = wire.load_wire('nba', day_key, cands)
    print(f"  Injury Wire: {sum(len(v) for v in wire_data['items'].values())} items ({wire_data['mode']}).")
    gr.PRO_FACTS['nba'] = pro_facts.nba(mkt_line, players, done, dict(zip(tm['abbr'], tm['name'])), dict(zip(tm['abbr'], tm['short'])))
    units = mu.basketball_units(box) if not box.empty else pd.DataFrame()
    w = pd.concat([pd.DataFrame({'t': done['home'], 'w': done['result'] > 0}), pd.DataFrame({'t': done['away'], 'w': done['result'] < 0})])
    recs = {t: f'{int(x.sum())}-{int((~x).sum())}' for t, x in w.groupby('t')['w']}
    freshness = [('Scores', *ex.fetched('nbav_feed_games.csv')), lines_fresh, ('Injury Wire', f"auto scan {wire_data['as_of']}", True)]
    try:
        fs = fut.nba_schedule()
        groups = {t: (CONFERENCE[d], d) for d, ts in DIVISIONS.items() for t in ts}
        sim = fut.simulate('nba', list(DIVISION_OF), rating, SCALE, HFA_POINTS, fs[fs['result'].notna()], fs[fs['result'].isna()], groups)
        futures_html = fut.tab_html('nba', sim, fut.kalshi('nba'), dict(zip(power['abbr'], power['name'])).get, recs)
    except Exception as e:
        print(f'  ! futures failed: {e}')
        futures_html = '<p class="hint">Futures are unavailable right now.</p>'
    generate_html(power, metrics, days, {
        'sharp': oa.sharp_lines(oa.load('nba'), lambda n: mr._abbr('nba', n)),
        'futures': futures_html, 'history': ex.snapshot_ratings('nba', rating), 'freshness': freshness, 'wire': wire_data,
        'inj_cards': {t: d.get('card', []) for t, d in cands.get('teams', {}).items()}, 'records': recs, 'results': (box, spreads),
        'cold3': cold3, 'season3': season3, 'mu_units': units, 'mu_games': mu.cover_log_box(box, spreads) if not box.empty else {},
        'featured': fx.game_of_the_day(days, rating, dict(zip(power['abbr'], power['rank'])), HFA_POINTS),
        'mu_prof': mu.profiles(units, mu.BASKETBALL_CATS, mu.BASKETBALL_STYLES) if not units.empty else {},
        'opened': first_lines(days)})


if __name__ == '__main__':
    main()
