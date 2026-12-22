"""
totals_card.py — AlphaPoint Sports: our total next to the market's on every NFL, CFB and CBB card (Dylan, 2026-12-18).

  front()       the row under the spread: our total, the market's, the gap. A comparison, never a pick.
  details()     Full details: what our total is built from, each team's pace, how the posted total has moved.
  sentences()   the Research Assistant's paragraph: both numbers, what the conditions are worth where we measured it, and the
                note's `total.why` (what changed that our total can't know).
  candidate()   the same facts for the research runs (gap_candidates 'total'), so a note starts from what the number is made of.

Each page calls remember() once per upcoming game; the rest read from it.
"""
import numpy as np
import pandas as pd

import dashboard_theme as theme

GAP_MIN = {'nfl': 3.0, 'cfb': 4.0, 'cbb': 6.0}     # about the biggest quarter to third of gaps; smaller ones are ordinary
PACE = {'nfl': 'plays', 'cfb': 'plays', 'cbb': 'possessions'}
AVERAGE = {'nfl': 'NFL', 'cfb': 'college football', 'cbb': 'college basketball'}
# Actual points minus our projected total, NFL 2015-2026, our total (nfl_totals.py, 2026-12-21) built from earlier games only
# (3,179 games). Interim head coaches: no effect we can claim (measured on the older total). Not measured for college.
NFL_MEASURED = {'wind 10-14 mph, outdoors': -2.0, 'wind 15+ mph, outdoors': -3.4, 'indoors or roof closed': 2.2,
                'one team starting a backup quarterback': -1.3}
MODEL = {
    'built_on': ("points each team has scored and allowed this season, adjusted for the opponents it played; newer games count "
                 "more, and last season's ratings fill in early in the year"),
    'not_in_it': ['weather', 'injuries and who is playing', 'coaching or play-calling changes', 'a change in pace',
                  'opt-outs and transfers', 'rest and travel', 'what is at stake'],
}
UPGRADED = ('nfl', 'cfb')          # nfl_totals.py, cfb_totals.py: efficiency, pace and pass share on top of points
UP_MODEL = {
    'built_on': ("points each team has scored and allowed this season, plus how efficiently it moves the ball and stops others, how "
                 "many plays it runs and how often it passes, all adjusted for opponents; newer games count more, last season fills in "
                 "early in the year, and the result is pulled toward an average game because extreme totals rarely hold up"),
    'not_in_it': [x for x in MODEL['not_in_it'] if x != 'a change in pace'] + ['a pace change in the last game or two (only partly in)'],
}
MIN_GAMES = 4
GAMES = {}                                         # (sport, gid) -> facts for this build


def _ok(x):
    return x is not None and x == x


def half(x):
    return round(x * 2) / 2


def pace_table(rows):
    """{team: {'season', 'last3', 'games'}} from a frame with team, date (or week) and n, one row per team per game."""
    out = {}
    if rows is None or not len(rows):
        return out
    d = rows.dropna(subset=['n']).sort_values('date', kind='stable')
    for t, x in d.groupby('team'):
        out[t] = {'season': round(float(x['n'].mean()), 1), 'last3': round(float(x['n'].tail(3).mean()), 1), 'games': int(len(x))}
    return out


def _recent(games, team, n=3):
    """The team's last n finals: total points, newest first."""
    g = games[(games['home'] == team) | (games['away'] == team)].sort_values('date').tail(n)
    return [{'opponent': r.away if r.home == team else r.home, 'scored': int(r.hp if r.home == team else r.ap),
             'allowed': int(r.ap if r.home == team else r.hp), 'total': int(r.hp + r.ap)} for r in g.iloc[::-1].itertuples()]


def remember(sport, gid, fn, home, away, home_name, away_name, neutral, market, opened=None, pace=None, weather=None, roof=None, backup=()):
    """Store this game's facts. fn: totals.projector; pace: pace_table(); backup: names of teams starting a backup QB."""
    ours = fn(home, away, neutral) if fn else np.nan
    if not _ok(ours):
        return None
    parts, games = fn.parts(home, away), fn.games
    if any(t not in fn.rated and ((games['home'] == t) | (games['away'] == t)).sum() < MIN_GAMES for t in (home, away)):
        return None                                 # a non-D1 opponent we have seen once or twice
    shown, market = half(ours), float(market) if _ok(market) else None
    r1 = lambda x: round(float(x), 1)
    f = {'ours': shown, 'market': market, 'gap': None if market is None else round(shown - market, 1),
         'opened': float(opened) if _ok(opened) else None, 'average': r1(parts['average']), 'recent_level': r1(parts['level']),
         'teams': {}, 'weather': weather, 'roof': roof, 'backup': list(backup)}
    f['gap_flag'] = f['gap'] is not None and abs(f['gap']) >= GAP_MIN[sport]
    for t, nm in ((away, away_name), (home, home_name)):
        f['teams'][nm] = {'scores_vs_average': r1(parts[t][0]), 'allows_vs_average': r1(parts[t][1]),
                          'pace': (pace or {}).get(t), 'last_games': _recent(games, t)}
    GAMES[(sport, str(gid))] = f
    return f


def get(sport, gid):
    return GAMES.get((sport, str(gid)))


def gap_text(gap):
    return '—' if gap is None else 'Even' if abs(gap) < 0.25 else f'{abs(gap):g} {"higher" if gap > 0 else "lower"}'


def front(sport, gid):
    f = get(sport, gid)
    if not f:
        return ''
    return (f'<div class="gtot"><div class="gours">{theme.k("Our total")}<b>{f["ours"]:g}</b></div>'
            f'<div>{theme.k("Market total")}<span>{"—" if f["market"] is None else format(f["market"], "g")}</span></div>'
            f'<div><span class="k">Gap</span><span>{gap_text(f["gap"])}</span></div></div>')


def _pts(x, more, less):
    return f'<b>{abs(x):.1f} {more if x > 0 else less}</b>'


def details(sport, gid):
    f = get(sport, gid)
    if not f:
        return ''
    bits = [f'average {AVERAGE[sport]} game {f["average"]:.1f}']
    for nm, x in f['teams'].items():
        bits.append(f'{theme.esc(nm)} {"projected to score" if sport in UPGRADED else "score"} {_pts(x["scores_vs_average"], "more", "fewer")} than average and allow '
                    f'{_pts(x["allows_vs_average"], "more", "fewer")}')
    if abs(f['recent_level']) >= 0.05:
        bits.append(f'scoring across the sport lately {_pts(f["recent_level"], "higher", "lower")} than expected')
    out = f'<span class="pline">Built from: {" · ".join(bits)}</span>'
    pace = [(nm, x['pace']) for nm, x in f['teams'].items() if x['pace']]
    if len(pace) == 2:
        out += (f'<span class="pline">Pace ({PACE[sport]} a game): '
                + ' · '.join(f'{theme.esc(nm)} {p["season"]:g}' + (f', last 3: {p["last3"]:g}' if p['games'] >= 5 else '') for nm, p in pace) + '</span>')
    o, m = f['opened'], f['market']
    if o is not None and m is not None and abs(o - m) >= 0.5:
        a, b = abs(f['ours'] - m), abs(f['ours'] - o)
        way = '' if abs(a - b) < 0.25 else ' · toward our number' if a < b else ' · away from our number'
        out += f'<span class="pline">First seen {o:g} → now {m:g}{way}</span>'
    return f'<div class="lmove totrow">{theme.k("Total points")}{out}</div>'


def _conditions(sport, f):
    """Sentences about what our total can't see, from live data; a size only where we measured one."""
    out, w = [], (f['weather'] or {}).get('wind')
    wind = round(w) if _ok(w) and f['roof'] == 'outdoor' else 0
    if wind >= 15:
        out.append(f'The forecast has {wind} mph wind. ' + ('NFL games that windy have finished about 3 points below our totals.' if sport == 'nfl' else
                                                            'Wind that strong can make passing and kicking harder.'))
    elif wind >= 10 and sport == 'nfl' and f['gap_flag']:
        out.append(f'The forecast has {wind} mph wind. NFL games with 10 to 14 mph wind have finished about 2 points below our totals.')
    if f['backup']:
        who = ' and '.join(f['backup'])
        out.append(f'The {who} {"are" if len(f["backup"]) == 1 else "both"} {"starting a backup" if len(f["backup"]) == 1 else "start a backup"} quarterback. '
                   'Those games have finished about 1 point below our totals.')
    return out


DRIVER = {'nfl': 1.5, 'cfb': 4.0, 'cbb': 4.0}       # a team's scoring or allowing vs average this big is worth naming
RECENT = {'nfl': 3.0, 'cfb': 4.0, 'cbb': 5.0}       # recent game totals this far from our total
PACE_STEP = {'nfl': 4.0, 'cfb': 5.0, 'cbb': 3.0}    # last 3 vs season, plays or possessions


def _the(sport, n, cap=False):
    return f'{"The" if cap else "the"} {n}' if sport == 'nfl' else n


def _poss(sport, n, cap=False):
    t = _the(sport, n, cap)
    return t + ("'" if t.endswith('s') else "'s")


def explain(sport, f):
    """
    Why our total and the market's differ, from what the total is made of (Dylan, 2026-12-21): what our number leans on,
    how these teams' recent games actually scored, and recent pace changes our total has barely picked up (it sees pace only through scores). Facts only; '' items dropped.
    Only for a flagged gap.
    """
    if not f or not f.get('gap_flag') or f['market'] is None:
        return []
    g, out = f['gap'], []
    comps = [(x[k], nm, k) for nm, x in f['teams'].items() for k in ('scores_vs_average', 'allows_vs_average')]
    drv = sorted([c for c in comps if abs(c[0]) >= DRIVER[sport] and c[0] * g > 0], key=lambda c: -abs(c[0]))[:2]
    does = ('we project to score', 'we project to allow') if sport in UPGRADED else ('scores', 'allows')
    bits = [(f'{_poss(sport, nm)} offense, which {does[0]} about {abs(v):g} points {"more" if v > 0 else "fewer"} than an average team'
             if k == 'scores_vs_average' else
             f'{_poss(sport, nm)} defense, which {does[1]} about {abs(v):g} points {"more" if v > 0 else "fewer"} than average') for v, nm, k in drv]
    if bits:
        out.append(f'Our total leans on {", and on ".join(bits)}.')
    per = {nm: [y['total'] for y in x['last_games']] for nm, x in f['teams'].items()}
    if all(len(v) >= 2 for v in per.values()):
        r = sum(sum(v) for v in per.values()) / sum(len(v) for v in per.values())
        a, b = abs(r - f['ours']), abs(r - f['market'])
        if max(a, b) >= RECENT[sport] and abs(a - b) >= 1:
            (n1, v1), (n2, v2) = per.items()
            avg = lambda v: f'{sum(v) / len(v):.0f}'
            near = "the market's number than ours" if b < a else "our number than the market's"
            words = {2: 'two', 3: 'three'}
            out.append(f'{_poss(sport, n1, True)} last {words.get(len(v1), len(v1))} games averaged {avg(v1)} total points and '
                       f'{_poss(sport, n2)} averaged {avg(v2)}, closer to {near}.')
    for nm, x in f['teams'].items():
        p = x.get('pace')
        if not p or p.get('games', 0) < 5 or abs(p['last3'] - p['season']) < PACE_STEP[sport]:
            continue
        up = p['last3'] > p['season']
        if up != (g < 0):            # only a change that points toward the market's side
            continue
        verb = 'have run' if sport != 'cbb' and sport == 'nfl' else 'has run' if sport == 'cfb' else 'has played'
        out.append(f'{_the(sport, nm, True)} {verb} about {p["last3"]:.0f} {PACE[sport]} a game over the last three, '
                   f'{"up" if up else "down"} from {p["season"]:.0f} on the season, which points to {"more" if up else "less"} scoring. '
                   + ('Our total uses pace from the whole season, so this recent change is only partly in it.' if sport in UPGRADED else
                      'Our total sees pace only through past scores, so this recent change is barely in it yet.'))
    return out


def sentences(sport, gid, note):
    """(text for the paragraph, True if the note covers the total). '' when the two totals are close and nothing stands out."""
    f = get(sport, gid)
    if not f or f['market'] is None:
        return '', '', False
    why = str((note.get('total') or {}).get('why') or '') if isinstance(note.get('total'), dict) else ''
    if not f['gap_flag'] and ('no news' in why.lower() or 'the difference' in why.lower()):
        why = ''            # written for a gap that has since closed: there is nothing left to explain
    cond = _conditions(sport, f)
    if not f['gap_flag'] and not why and not cond:
        return '', '', False
    g = f['gap']
    live = f'For total points, we project {f["ours"]:g} and the market has {f["market"]:g}'
    live += '.' if abs(g) < 0.25 else f', so we are {abs(g):g} {"point" if abs(g) == 1 else "points"} {"higher" if g > 0 else "lower"}.'
    miss = 'injuries and coaching changes' if sport == 'cbb' else 'injuries, weather and coaching changes'
    ex = explain(sport, f)
    if not ex:          # the general reminder, only when we have nothing specific to say
        live += (f' Our total is built on the points both teams have scored and allowed{" and how efficiently they play" if sport in UPGRADED else ""}, '
                 f'so it can miss {miss}.')
    return ' '.join([live] + cond + ex), why, bool(why)


def candidate(sport, gid):
    """This game's entry in gap_candidates_{sport}.json."""
    f = get(sport, gid)
    if not f:
        return None
    return {k: v for k, v in f.items() if k not in ('weather', 'recent_level')}


def model_note(sport):
    """What the number is made of, once per candidates file."""
    import totals as t
    out = {**(UP_MODEL if sport in UPGRADED else MODEL), 'half_life_days': t.PARAMS[sport][0], 'gap_min': GAP_MIN[sport]}
    if sport == 'nfl':
        out['measured_points_vs_our_total'] = NFL_MEASURED
    return out


# ---------- pace, from files the build already has (no extra calls) ----------
def nfl_pace(season):
    try:
        import nfl_model_fetch as nmf
        d = nmf._season(season)
        return pace_table(pd.DataFrame({'team': d['team'], 'date': d['week'], 'n': d['plays']}))
    except Exception as e:
        print(f'  ! NFL pace: {type(e).__name__} {e}')
        return {}


def cfb_pace(season):
    try:
        g = pd.read_csv(f'cfbv_v2games_{season}.csv')
        a = pd.read_csv(f'cfbv_v2box_{season}.csv').drop_duplicates(['game_id', 'team'])
        # rushes + pass attempts: the advanced stats' play count leaves out garbage time, so blowouts looked slow
        a['plays'] = pd.to_numeric(a['rushingAttempts'], errors='coerce') + pd.to_numeric(
            a['completionAttempts'].astype(str).str.split('-').str[1], errors='coerce')
        a = a.merge(g[['id', 'startDate']].drop_duplicates('id'), left_on='game_id', right_on='id')
        return pace_table(pd.DataFrame({'team': a['team'], 'date': a['startDate'], 'n': a['plays']}))
    except Exception as e:
        print(f'  ! CFB pace: {type(e).__name__} {e}')
        return {}


def cbb_pace(box):
    try:
        mins = pd.to_numeric(box['minutes'], errors='coerce')
        per40 = box['poss'] * (40 / mins.where(mins.between(40, 80), 40))              # overtime back to 40 minutes
        return pace_table(pd.DataFrame({'team': box['team'], 'date': box['date'], 'n': per40}))
    except Exception as e:
        print(f'  ! CBB pace: {type(e).__name__} {e}')
        return {}
