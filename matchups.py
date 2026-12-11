"""
matchups.py
AlphaPoint Sports — style matchups ("styles make fights")
Dylan Kelly

For each game, built from each sport's unit stats (one row per team, offense and defense):
  Scoreboard     "Ravens have the edge in 3 of 8 matchups · Bills in 2"
  Matchup grid   one row per category, one column for each team's possessions; each cell says who has the
                 edge in words ("Ravens big edge") with the league ranks behind it ("#6 vs #29")
  Style trends   chips for how each team has done against the spread versus opponents shaped like this one

Ranks and percentiles are against every team in the league (FBS for CFB). The mismatch score averages
the offense's percentile (higher = better) and the defense's weakness percentile (higher = easier to
attack), minus 50: an elite unit against a weak one scores high, a weak one against an elite one low.
These are research context only; they do not change the projected line.
"""

import html
from dataclasses import dataclass

import pandas as pd

import dashboard_theme as theme

# Mismatch-score thresholds (points above or below an even matchup). Each game has ~10 unit pairings, so the
# bar is high: "Big edge" needs both units near the extremes (roughly a top-15% unit against a bottom-20%
# one), and only pairings of EDGE+ count toward the scoreboard and the card's headline.
BIG, EDGE, SLIGHT = 33, 25, 12
HI, LO = 67, 33                   # style buckets: an opponent in the top or bottom third
MIN_SPLIT = 2                     # games needed to show a style trend


@dataclass
class Cat:
    """One unit-vs-unit category. off/def_ are column names in the unit table (defense = what it allows)."""
    key: str
    label: str            # grid row label: "Run game"
    off: str
    def_: str
    off_noun: str         # "run game"
    def_noun: str         # "run defense"
    higher_is_better: bool = True    # for the offense; False for things like sacks allowed
    note: str = ''        # what the row measures, for a reader who doesn't follow the sport (Dylan, 2026-12-10)


@dataclass
class Style:
    """A style dimension for trends: an opponent in the top third is `hi`, bottom third is `lo`."""
    key: str
    col: str
    hi: str               # "run-first offenses"
    lo: str               # "pass-first offenses"
    side: str             # 'off' = describes the opponent's offense, 'def' = its defense
    higher_is_more: bool = True      # False when a low raw value means "more" of the style (e.g. yards allowed)


def _pct(s, higher_is_better=True):
    """0–100 percentile rank, where 100 = the highest value (or the lowest, when higher_is_better is False)."""
    return (s if higher_is_better else -s).rank(pct=True, method='average') * 100


def _rank(s, best_is_high):
    """League rank, 1 = best."""
    return s.rank(ascending=not best_is_high, method='min')


def profiles(units, cats, styles):
    """
    units: DataFrame indexed by team with the off / def_ / style columns.
    Returns {team: {'cats': {key: (off_pct, def_weak_pct)}, 'rank': {key: (off_rank, def_rank)}, 'style': {key: pct},
    'n': teams}}. def_weak_pct: 100 = the easiest defense to attack; def_rank: 1 = the best defense.
    """
    n = len(units)
    out = {t: {'cats': {}, 'rank': {}, 'style': {}, 'n': n} for t in units.index}
    for c in cats:
        op = _pct(units[c.off], c.higher_is_better)
        dw = _pct(units[c.def_], c.higher_is_better)            # a defense that "allows more" of a good thing is weaker
        orank = _rank(units[c.off], c.higher_is_better)
        drank = _rank(units[c.def_], not c.higher_is_better)    # best defense allows the least of a good thing
        for t in units.index:
            out[t]['cats'][c.key] = (op.get(t), dw.get(t))
            out[t]['rank'][c.key] = (orank.get(t), drank.get(t))
    for s in styles:
        sp = _pct(units[s.col], s.higher_is_more)
        for t in units.index:
            out[t]['style'][s.key] = sp.get(t)
    return out


def _verb(name):
    """'have' for plural-looking names (Ravens, Hawkeyes), 'has' otherwise (Iowa, Ohio State)."""
    return 'have' if name.endswith('s') else 'has'


def _poss(name):
    """Possessive: Bills → Bills', Iowa → Iowa's."""
    return f"{name}'" if name.endswith('s') else f"{name}'s"


def mismatches(prof, cats, off_team, def_team):
    """[(cat, off_pct, def_weak_pct, score, off_rank, def_rank)] for one offense against one defense."""
    rows = []
    for c in cats:
        op = prof[off_team]['cats'].get(c.key, (None, None))[0]
        dw = prof[def_team]['cats'].get(c.key, (None, None))[1]
        if op is None or dw is None or op != op or dw != dw:
            continue
        orank = prof[off_team]['rank'][c.key][0]
        drank = prof[def_team]['rank'][c.key][1]
        rows.append((c, op, dw, (op + dw) / 2 - 50, int(orank), int(drank)))
    return rows


def verdict(score, off_name, def_name):
    """(text, css class) for one cell: who has the edge, from the offense's point of view."""
    if score >= BIG:
        return f'{off_name} big edge', 'a-big'
    if score >= EDGE:
        return f'{off_name} edge', 'a'
    if score <= -BIG:
        return f'{def_name} big edge', 'd-big'
    if score <= -EDGE:
        return f'{def_name} edge', 'd'
    if score >= SLIGHT:
        return f'Small {off_name} edge', 'slight'
    if score <= -SLIGHT:
        return f'Small {def_name} edge', 'slight'
    return 'Even', 'even'


def headline(prof, cats, away, home, name):
    """The single biggest mismatch in the game, for the line on the game card: (text, score) or None."""
    best = None
    for off_t, def_t in ((away, home), (home, away)):
        for c, op, dw, s, orank, drank in mismatches(prof, cats, off_t, def_t):
            if best is None or abs(s) > abs(best[3]):
                best = (off_t, def_t, c, s, orank, drank)
    if not best or abs(best[3]) < EDGE:
        return None
    off_t, def_t, c, s, orank, drank = best
    if s > 0:
        return f'{name(off_t)} {c.off_noun} (#{orank}) vs {name(def_t)} {c.def_noun} (#{drank})', s
    return f'{name(def_t)} {c.def_noun} (#{drank}) vs {name(off_t)} {c.off_noun} (#{orank})', s


def headline_side(prof, cats, away, home):
    """The team the game's biggest mismatch favors (for the performance log), or None."""
    best = None
    for off_t, def_t in ((away, home), (home, away)):
        for c, op, dw, s, orank, drank in mismatches(prof, cats, off_t, def_t):
            if best is None or abs(s) > abs(best[2]):
                best = (off_t, def_t, s)
    if not best or abs(best[2]) < EDGE:
        return None
    return best[0] if best[2] > 0 else best[1]


def style_trends(team, games, prof, styles, opponent):
    """
    How `team` has done against opponents in the same style bucket as `opponent`.
    games: [(opp, cover margin)] — cover margin = the team's margin plus its line (positive = covered).
    Returns [(label, n, record, avg cover, n_rest, record_rest, avg_rest)] for the most relevant buckets
    (record = 'W-L' or 'W-L-P' against the spread).
    """
    out = []
    opp_style = prof.get(opponent, {}).get('style', {})

    def rec(xs):
        w, l, p = sum(x > 0 for x in xs), sum(x < 0 for x in xs), sum(x == 0 for x in xs)
        return f'{w}-{l}' + (f'-{p}' if p else ''), sum(xs) / len(xs) if xs else 0.0

    for s in sorted(styles, key=lambda s: -abs((opp_style.get(s.key) or 50) - 50)):
        p = opp_style.get(s.key)
        if p is None or p != p or LO < p < HI:
            continue
        hi = p >= HI
        in_bucket = lambda o: (prof[o]['style'][s.key] >= HI) if hi else (prof[o]['style'][s.key] <= LO)
        known = [(o, cm) for o, cm in games if o in prof and prof[o]['style'].get(s.key) is not None]
        same = [cm for o, cm in known if in_bucket(o)]
        rest = [cm for o, cm in known if not in_bucket(o)]
        if len(same) < MIN_SPLIT:
            continue
        out.append((s.hi if hi else s.lo, len(same), *rec(same), len(rest), *rec(rest)))
        if len(out) == 2:
            break
    return out


# ==========================================
# BASKETBALL (CBB and NBA share these)
# ==========================================
# The Four Factors plus 3-point shooting. Offense columns are what a team does; def_ columns what it allows.
BASKETBALL_CATS = [
    Cat('shoot', 'Shooting', 'off_efg', 'def_efg', 'shooting', 'shooting defense', note='How often shots go in, with threes counting extra'),
    Cat('tov', 'Turnovers', 'off_tov', 'def_tov', 'ball security', 'pressure defense', higher_is_better=False, note='Losing the ball, or forcing the other team to'),
    Cat('orb', 'Second chances', 'off_orb', 'def_orb', 'offensive rebounding', 'defensive rebounding', note='Getting the rebound after your own miss'),
    Cat('ftr', 'Free throws', 'off_ftr', 'def_ftr', 'free-throw attack', 'foul discipline', note='Getting to the line, or fouling too much'),
    Cat('three', '3-point shooting', 'off_3p', 'def_3p', '3-point shooting', '3-point defense', note='How often threes go in'),
]
BASKETBALL_STYLES = [
    Style('tempo', 'tempo', 'fast-paced teams', 'slow-paced teams', 'off'),
    Style('three_rate', 'three_rate', '3-point-heavy offenses', 'inside-first offenses', 'off'),
    Style('glass', 'off_orb', 'glass-crashing teams', "teams that don't crash the glass", 'off'),
    Style('press', 'def_tov', 'turnover-forcing defenses', 'low-pressure defenses', 'def'),
    Style('def_efg', 'def_efg', 'top-third shooting defenses', 'bottom-third shooting defenses', 'def', higher_is_more=False),
]


def basketball_units(box, teams=None, min_games=3):
    """
    Season unit stats per team from team box scores (one row per team per game, opponent columns prefixed o_):
      efg   effective FG% = (points − free throws made) / (2 × FGA)
      tov   turnovers per possession            orb   offensive rebounds per missed field goal
      ftr   free-throw attempts per FGA         3p    3-point percentage
      tempo possessions per 40 (CBB) or 48 (NBA) minutes      three_rate  share of FGA that are 3s
    Possessions come from the box score when present, else the standard estimate. Teams need min_games.
    """
    b = box.copy()
    est = lambda p: (b[f'{p}fga'] - b[f'{p}oreb'] + b[f'{p}tov'] + 0.44 * b[f'{p}fta'])
    poss_est = (est('') + est('o_')) / 2
    b['poss'] = b['poss'].fillna(poss_est) if 'poss' in b else poss_est
    if teams is not None:
        b = b[b['team'].isin(teams) & b['opponent'].isin(teams)]
    cols = ['pts', 'ftm', 'fga', 'fg3m', 'fg3a', 'fta', 'oreb', 'tov', 'poss',
            'opp_pts', 'o_ftm', 'o_fga', 'o_fg3m', 'o_fg3a', 'o_fta', 'o_oreb', 'o_tov']
    g = b.groupby('team')
    t = g[cols].sum()
    t['games'] = g.size()
    full = 40.0 if 'minutes' in b else 48.0
    t['minutes'] = g['minutes'].sum() if 'minutes' in b else t['games'] * full
    t = t[t['games'] >= min_games]
    if t.empty:
        return pd.DataFrame()
    miss = lambda pts, ftm, fg3m, fga: fga - (pts - ftm - fg3m) / 2
    u = pd.DataFrame(index=t.index)
    u['off_efg'] = (t['pts'] - t['ftm']) / (2 * t['fga'])
    u['def_efg'] = (t['opp_pts'] - t['o_ftm']) / (2 * t['o_fga'])
    u['off_tov'] = t['tov'] / t['poss']
    u['def_tov'] = t['o_tov'] / t['poss']
    u['off_orb'] = t['oreb'] / miss(t['pts'], t['ftm'], t['fg3m'], t['fga'])
    u['def_orb'] = t['o_oreb'] / miss(t['opp_pts'], t['o_ftm'], t['o_fg3m'], t['o_fga'])
    u['off_ftr'] = t['fta'] / t['fga']
    u['def_ftr'] = t['o_fta'] / t['o_fga']
    u['off_3p'] = t['fg3m'] / t['fg3a']
    u['def_3p'] = t['o_fg3m'] / t['o_fg3a']
    u['tempo'] = t['poss'] / t['minutes'] * full
    u['three_rate'] = t['fg3a'] / t['fga']
    return u


def pace_line(units, away, home, name):
    """One line on each team's tempo, flagging a fast-vs-slow style clash."""
    if away not in units.index or home not in units.index:
        return ''
    rank = units['tempo'].rank(ascending=False, method='min')
    n = len(units)
    pct = units['tempo'].rank(pct=True) * 100
    word = lambda p: 'fast' if p >= HI else 'slow' if p <= LO else 'average pace'
    pa, ph = pct[away], pct[home]
    clash = (' · <b>style clash</b>: someone has to play at the other\'s speed'
             if (pa >= HI and ph <= LO) or (ph >= HI and pa <= LO) else '')
    part = lambda t, p: (f'{theme.esc(name(t))} {units.at[t, "tempo"]:.1f} possessions (#{int(rank[t])} of {n}, '
                         f'{word(p)})')
    return f'<p class="mu-pace"><b>Pace</b> · {part(away, pa)} · {part(home, ph)}{clash}</p>'


def cover_log_box(box, spreads):
    """
    {team: [(opponent, cover margin)]} from team box scores and closing spreads.
    spreads: DataFrame(game_id, home_team, spread) — home perspective, negative = home favored.
    """
    sp = {str(gid): (h, s) for gid, h, s in zip(spreads['game_id'], spreads['home_team'], spreads['spread']) if s == s}
    out = {}
    for r in box.itertuples():
        hit = sp.get(str(r.game_id))
        if not hit:
            continue
        line = hit[1] if r.team == hit[0] else -hit[1]       # the team's own line (− = favored)
        out.setdefault(r.team, []).append((r.opponent, (r.pts - r.opp_pts) + line))
    return out


# ==========================================
# HOCKEY
# ==========================================
# Rebuilt 2026-12-10 (Dylan: 'What do these stats mean? Are these the best we got? Scoring vs goalies??'). The grid holds the
# two things an attack does against a defense; tonight's goalies, shot control and recent form have their own rows below it.
# Our licensed feed's free plan has no power-play success rates.
HOCKEY_CATS = [
    Cat('xg', 'Good scoring chances', 'off_xg', 'def_xg', 'scoring chances', 'defense against scoring chances',
        note='Dangerous shots, not counting penalties'),
    Cat('goals', 'Goals scored', 'off_g', 'def_g', 'scoring', 'defense', note='Goals per game this season, scored or given up'),
]
FEW_GOALIE = 8            # games a goalie needs to be ranked
GOALIE_STEPS = (0.10, 0.25, 0.40)      # goals saved per game apart: small edge / edge / big edge
SHOT_STEPS = (2.0, 5.0, 8.0)           # points of shot share apart


def hockey_units(res, xg, min_games=10):
    """
    Per team, per game: expected goals at 5-on-5 (xg: pro_feeds.nhl_teams), goals this season and over the last 10 games
    (res: pro_feeds.nhl_scores; the extra goal a shootout winner is given is left out), wins in the last 10, and the share of
    shot attempts at 5-on-5 (corsi).
    """
    r = res.copy()
    so = r['end'] == 'SO'
    r.loc[so & (r['home_goals'] > r['away_goals']), 'home_goals'] -= 1
    r.loc[so & (r['away_goals'] > res['home_goals']), 'away_goals'] -= 1
    r['hw'] = (res['home_goals'] > res['away_goals']).astype(int)
    r['aw'] = 1 - r['hw']
    cols = ['date', 'team', 'gf', 'ga', 'win']
    g = pd.concat([r[['date', 'home', 'home_goals', 'away_goals', 'hw']].set_axis(cols, axis=1),
                   r[['date', 'away', 'away_goals', 'home_goals', 'aw']].set_axis(cols, axis=1)]).sort_values('date')
    by, last = g.groupby('team')[['gf', 'ga']], g.groupby('team').tail(10).groupby('team')[['gf', 'ga', 'win']].mean()
    u = by.mean().rename(columns={'gf': 'off_g', 'ga': 'def_g'})
    u['off_g10'], u['def_g10'], u['w10'] = last['gf'], last['ga'], (last['win'] * 10).round()
    x = xg.set_index('abbr')
    u['off_xg'], u['def_xg'] = x['xgf_raw'] / x['gp'], x['xga_raw'] / x['gp']
    u['corsi'] = pd.to_numeric(x['corsi'], errors='coerce') if 'corsi' in x else float('nan')
    u['corsi_rank'] = _rank(u['corsi'], True)
    return u[by.size() >= min_games]


def _step(diff, steps, a, h):
    """(words, 'away' / 'home' / None, css) for how far apart two numbers are (+ = the away team is better)."""
    d = abs(diff)
    if diff != diff or d < steps[0]:
        return 'Even', None, ''
    who, side = (a, 'away') if diff > 0 else (h, 'home')
    if d < steps[1]:
        return f'Small {who} edge', None, ''
    return f'{who} {"big " if d >= steps[2] else ""}edge', side, ' big' if d >= steps[2] else ''


def _rows(rows, a, h):
    """A two-team comparison: [(label, what it means, away cell, home cell)]; a cell is (big text, small text, css)."""
    cell = lambda c: f'<div class="mg-c{c[2]}"><b>{theme.esc(c[0])}</b>' + (f'<span>{theme.esc(c[1])}</span>' if c[1] else '') + '</div>'
    return ('<div class="mu-grid"><div class="mg-h"></div>' + ''.join(f'<div class="mg-h">{theme.esc(x)}</div>' for x in (a, h))
            + ''.join(f'<div class="mg-l">{theme.esc(l)}<small>{theme.esc(n)}</small></div>{cell(x)}{cell(y)}' for l, n, x, y in rows) + '</div>')


def hockey_extra(away, home, name, units, goalies, starters):
    """
    The hockey panel's own sections: (goalie section HTML, sections below the grid, [who has each edge: 'away' / 'home' / None]).
    starters: {team: (goalie row of `goalies`, 'Expected to start' ..., role)}; a team without one is left out with its section.
    """
    a, h, edges = name(away), name(home), []
    top = below = ''
    ok = lambda v: v is not None and v == v
    tint = lambda side, big: {'away': (f' mg-away{big}', ''), 'home': ('', f' mg-home{big}')}.get(side, ('', ''))
    x, y = starters.get(away), starters.get(home)
    no_stats = [z for z in (x, y) if isinstance(z, str)]
    if no_stats:
        top = (f'<h3 class="mu-sec">The goalies</h3><p class="mu-note">We have no stats yet for {theme.esc(" or ".join(no_stats))}, who is expected in goal, '
               f'so we can\'t compare the goalies in this game.</p>')
    elif x and y:
        reg = goalies[goalies['gp'] >= FEW_GOALIE]
        n = len(reg)

        def stat(g, col):
            if not ok(g[col]):
                return '—', '', ''
            rank = int((reg[col] > g[col]).sum()) + 1
            return f'{100 * g[col]:.1f}%', f'#{rank} of {n} goalies' if g['gp'] >= FEW_GOALIE else f'only {int(g["gp"])} games', ''
        say, side, big = _step(x[0]['value'] - y[0]['value'], GOALIE_STEPS, a, h)
        edges.append(side)
        ca, ch = tint(side, big)

        def saved(g):
            v = g['gsax']
            if not ok(v):
                return '—', '', ''
            return 'About average' if abs(v) < 0.5 else f'{abs(v):.0f} {"more" if v > 0 else "fewer"} than average', f'in {int(g["gp"])} games', ''

        def form(g):
            if not ok(g['sv10']) or not ok(g['sv']) or g['gp'] < FEW_GOALIE:
                return '—', 'too few games', ''
            d = 100 * (g['sv10'] - g['sv'])
            return f'{100 * g["sv10"]:.1f}%', 'better than his season' if d >= 0.5 else 'worse than his season' if d <= -0.5 else 'about the same as his season', ''
        rows = [('Who is in goal', '', (x[0]['name'], ' · '.join(b for b in x[1:] if b), ca), (y[0]['name'], ' · '.join(b for b in y[1:] if b), ch)),
                ('Goals saved', 'Next to an average goalie facing the same shots', saved(x[0]), saved(y[0]))]
        if reg['sv'].notna().any():
            avg = 100 * (reg['sv'] * reg['gp']).sum() / reg.loc[reg['sv'].notna(), 'gp'].sum()
            rows += [('Shots stopped', f'This season. Average is {avg:.1f}%', stat(x[0], 'sv'), stat(y[0], 'sv')),
                     ('Hardest shots stopped', 'Shots from right in front of the net', stat(x[0], 'sv_hd'), stat(y[0], 'sv_hd')),
                     ('Lately', 'Shots stopped, his last 10 games', form(x[0]), form(y[0]))]
        top = f'<h3 class="mu-sec">The goalies<span>{theme.esc(say)}</span></h3>' + _rows(rows, a, h)
    u, v = units.loc[away], units.loc[home]
    n = len(units)
    if ok(u['corsi']) and ok(v['corsi']):
        say, side, big = _step(u['corsi'] - v['corsi'], SHOT_STEPS, a, h)
        edges.append(side)
        ca, ch = tint(side, big)
        below += (f'<h3 class="mu-sec">Who controls the puck<span>{theme.esc(say)}</span></h3>'
                  + _rows([('Share of the shots', 'Not counting penalties. 50% is even',
                            (f'{u["corsi"]:.0f}%', f'#{int(u["corsi_rank"])} of {n} teams', ca),
                            (f'{v["corsi"]:.0f}%', f'#{int(v["corsi_rank"])} of {n} teams', ch))], a, h))
    rec = lambda z: (f'{int(z["w10"])} win{"" if z["w10"] == 1 else "s"}, {10 - int(z["w10"])} loss{"" if z["w10"] == 9 else "es"}', '', '')
    per = lambda z, k: (f'{z[k + "10"]:.1f} a game', f'{z[k]:.1f} for the season', '')
    below += ('<h3 class="mu-sec">Last 10 games</h3>'
              + _rows([('Record', '', rec(u), rec(v)), ('Goals scored', '', per(u, 'off_g'), per(v, 'off_g')),
                       ('Goals given up', '', per(u, 'def_g'), per(v, 'def_g'))], a, h)
              + '<p class="mu-note">Ten games can be mostly luck, so this part is not counted as an edge for either team.</p>')
    return top, below, edges


# ==========================================
# HTML
# ==========================================
def panel(away, home, name, prof, cats, styles, games_by_team, when='', our_line='', extra='', head=True,
          ball='ball', hockey=None):
    """
    The full matchup panel for one game (rendered into a hidden <template>). name(team) → display name.
    extra: optional line under the scoreboard (basketball's pace line). No styles = no style trends section (hockey).
    hockey: hockey_extra's sections and edges (goalies above the grid, shot control and form below it).
    """
    a, h = name(away), name(home)
    sides = {away: ('mg-away', a), home: ('mg-home', h)}
    pairs = {(away, home): mismatches(prof, cats, away, home), (home, away): mismatches(prof, cats, home, away)}
    n_total = sum(len(v) for v in pairs.values())
    edges = {away: 0, home: 0}
    for (off_t, def_t), rows in pairs.items():
        for *_, s, _o, _d in rows:
            if s >= EDGE:
                edges[off_t] += 1
            elif s <= -EDGE:
                edges[def_t] += 1
    for side in (hockey or ('', '', []))[2]:
        n_total += 1
        if side:
            edges[away if side == 'away' else home] += 1
    if edges[away] or edges[home]:
        lead, trail = (away, home) if edges[away] >= edges[home] else (home, away)
        score = (f'{theme.esc(name(lead))} {_verb(name(lead))} the edge in '
                 f'{edges[lead]} of {n_total} matchups' + (f' · {theme.esc(name(trail))} in {edges[trail]}' if edges[trail] else ''))
    else:
        score = 'No clear edges: these units line up evenly, so the game likely turns on overall strength'

    # Grid: one row per category, a column for each team's possessions
    by_cat = {k: {} for k in (c.key for c in cats)}
    for (off_t, def_t), rows in pairs.items():
        for c, op, dw, s, orank, drank in rows:
            by_cat[c.key][off_t] = (s, orank, drank, def_t)
    cells = '<div class="mg-h"></div>' + ''.join(
        f'<div class="mg-h">{theme.esc(f"{x} attack" if hockey and x.endswith("s") else f"{x} attacks" if hockey else f"{x} {_verb(x)} the {ball}")}</div>' for x in (a, h))
    for c in cats:
        cells += f'<div class="mg-l">{theme.esc(c.label)}' + (f'<small>{theme.esc(c.note)}</small>' if c.note else '') + '</div>'
        for off_t in (away, home):
            hit = by_cat[c.key].get(off_t)
            if not hit:
                cells += '<div class="mg-c even">—</div>'
                continue
            s, orank, drank, def_t = hit
            text, cls = verdict(s, name(off_t), name(def_t))
            team_cls = sides[off_t][0] if cls in ('a', 'a-big') else sides[def_t][0] if cls in ('d', 'd-big') else ''
            big = ' big' if cls.endswith('big') else ''
            cells += (f'<div class="mg-c {cls.split("-")[0]} {team_cls}{big}"><b>{theme.esc(text)}</b>'
                      f'<span>Offense #{orank} · Defense #{drank}</span></div>')
    n = prof[away]['n']

    # Style trends as chips
    chips = ''
    for team, opp in ((away, home), (home, away)):
        for label, cnt, rec1, avg, n2, rec2, avg2 in style_trends(team, games_by_team.get(team, []), prof, styles, opp):
            cls = 'pos' if avg > 1.5 else 'neg' if avg < -1.5 else ''
            rest = f' · others {rec2}, {avg2:+.1f}' if n2 else ''
            chips += (f'<span class="mu-chip {cls}"><b>{theme.esc(name(team))} vs {theme.esc(label)}</b>'
                      f'{rec1} ATS, {avg:+.1f} ({cnt} games){rest}</span>')
    trends = (f'<div class="mu-chips">{chips}</div><p class="mu-note">ATS record and average points beyond the spread '
              f'against opponents like this one, next to the record against everyone else. Small samples: leads to '
              f'check, not proof.</p>' if chips else
              '<p class="mu-note">Neither opponent has an extreme style yet, or there are too few games against '
              'similar teams to say anything.</p>')

    sub = ' · '.join(x for x in (when, f'our line {our_line}' if our_line else '') if x)
    top = (f'<div class="mu-head"><h2>{theme.esc(a)} @ {theme.esc(h)} · Matchup</h2><span class="sub">{theme.esc(sub)}</span></div>'
           if head else '<h3 class="fx-mu-title">Matchup</h3>')
    return (top +
            f'<p class="mu-score">{score}</p>{extra}'
            + (f'{hockey[0]}<h3 class="mu-sec">Attack against defense</h3>' if hockey else '')
            + f'<div class="mu-grid">{cells}</div>' + (hockey[1] if hockey else '') +
            f'<p class="mu-note">{"In the attack against defense part, each" if hockey else "Each"} box compares one team\'s offense with the defense it faces. Ranks are out of {n} teams, and #1 is the best. Colors '
            f'follow the team with the edge: {theme.esc(a)} <i class="mg-key mg-away"></i> · {theme.esc(h)} '
            f'<i class="mg-key mg-home"></i>; darker = bigger edge.</p>'
            + (f'<section class="mu-card"><h3>Style trends · vs opponents like this one</h3>{trends}</section>' if styles else '') +
            f'<p class="mu-note">Season stats, not adjusted for opponents. Matchups are research context: they don\'t '
            f'change our projected line.</p>')


def card_row(game_id, text_score):
    """The one-line Matchup summary + button for a game card."""
    if text_score:
        text, s = text_score
        badge = 'Big advantage' if abs(s) >= BIG else 'Advantage'     # not 'edge': that word means a betting edge here
        summary = f'<span class="mu-pill{" big" if abs(s) >= BIG else ""}">{badge}</span> {theme.esc(text)}'
    else:
        summary = '<span class="hint">No big mismatches</span>'
    return (f'<div class="lmove mu-line">{theme.k("Matchup")}{summary}'
            f'<button type="button" class="mubtn" data-matchup="{html.escape(str(game_id))}" '
            f'aria-label="See the full matchup breakdown">Full matchup breakdown →</button></div>')


def templates(panels):
    """Hidden templates for every panel plus the dialog shell; dashboard_theme's script opens them."""
    tpl = ''.join(f'<template id="mu-{html.escape(str(gid))}">{body}</template>' for gid, body in panels.items())
    return (tpl + '<dialog id="mu-modal" class="tmodal mumodal" aria-label="Matchup">'
            '<button type="button" class="tclose" aria-label="Close">×</button><div class="tbody"></div></dialog>')
