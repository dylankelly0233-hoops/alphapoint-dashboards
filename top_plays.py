"""
top_plays.py
AlphaPoint Sports: Dylan's PRIVATE daily Top Plays (asked 2026-12-11; private, Dylan's call whether it ever shows anywhere
else). It combines what each build already makes: our ratings, the strategies that
passed our tests (Best spots) and the Research Assistant notes. It adds no new Claude runs and no new odds fetches.

These rules were written and committed BEFORE any result of them was looked at (Dylan has no hard rules of his own, so
Claude set them). Change them only with Dylan, and say so in CLAUDE.md with the date: the log keeps the old plays.

WHAT CAN BE A PLAY
  Strategy pick   a game on Best spots (build_site.best_spots: the strict proven bar, criteria.json, the kill switch, no
                  held, lopsided or mixed-signal games, teasers only while criteria_ok). Each reason on the row
                  (Fair Line Value price, proven system, teaser leg) is a candidate on that side.
                  Teaser legs: two legs on the same day make ONE play (a 2-team 6-point teaser at -110); a lone leg is
                  not a bet, so it is not a play.
  News pick       NBA or NHL only, no strategy needed. Big confirmed news the line hasn't moved for:
                  NBA  one player's change worth NEWS_NBA_PTS (2.0)+ points by our player values (the research file's
                       what_changed 'out' / 'back' pts). A player back after missing games counts at BACK_DISCOUNT
                       (0.7) of his value (rust, minutes limits).
                  NHL  a goalie change (the confirmed starter is the team's backup, gr.goalie_role) or a skater worth
                       NEWS_NHL_PCT (2.0)+ points of win chance (nhl_dashboard.skater_effects 'new' / 'back').
                  Confirmed: the Research Assistant's note for that game has basis 'official' or 'team' and names the
                       player (NHL goalie: the team note says goalie_status 'confirmed').
                       Clarified 2026-12-13 while building, before any list ran: NBA / NHL notes often carry no
                       'basis'; then a reason or team note naming the player whose source is an official injury
                       report, the team or its coach counts as confirmed.
                  Not moved: Pinnacle's line has moved toward the news side by less than half the news value since we
                       first saw it (gap_candidates 'pinnacle'; NHL: in win chance from our line history), and the
                       market is not already more than half the news value past our line toward that side.
                  Side: the team the news helps (the other team when a player is out).

THE RESEARCH ASSISTANT (it can knock a strategy pick out, never create one)
  A strategy candidate is removed, and logged as removed with the reason, when the game's note:
    R1  has verdict 'explained' (the news explains the gap; such games are usually already held off Best spots);
    R2  names a key player whose status is still unclear: the research file lists a questionable / doubtful /
        game-time player worth KEY_PTS (2.0)+ points ('maybe' / 'if_out'), or an NHL starter not confirmed within
        2 hours of the start;
    R3  rests on weak sources: verdict 'partly' with basis 'reported' or 'unclear'.
  A news pick needs a note (it supplies the facts and the one-line why: the note's 'why', else its first reason).
  Waiting for the note: a candidate is listed only once its game has a Research Assistant check in the last 12 hours,
  or once the game is within 3 hours of its start (games the Research Assistant never covers list then).

RANKING (one number per candidate: expected profit per $1 at -110, using an adjusted win chance p)
  Strategy pick   p = midpoint of the strategy's backtest rate and its 95% low end (proof strength: a small or
                  shaky record counts for less), then, in percentage points:
                  + price  opener-tested strategies: -1.5 per point the line has already moved away from the side since
                           the opener (+1.5 per point better, at most +3); Fair Line Value instead uses its own cover
                           chance at the current line (p = its cover chance, shrunk halfway to the proof midpoint);
                           closing-line strategies: 0.
                  + ratings  +0.5 per point our line is on the pick's side of the market (minus if it leans the other
                           way), at most 3 either way; NBA and NHL at most 1 (their gaps have not predicted results).
                           Totals use our total vs the market total.
                  + move   closing-line strategies only: +0.5 per point Pinnacle (else our line history) moved toward
                           the side since first seen, at most 2 either way.
                  + agree  +1 for each extra proven reason on the same side of the same game.
                  Teaser play: each leg p = midpoint of the teaser record and its low end; profit = p1 x p2 x 1.909 - 1.
  News pick       p = 52.38% + half of the unpriced news value (points not yet moved, NBA 3.0 pp per point; NHL the
                  win-chance points directly), plus the ratings term above. Half, because news picks are untested.
  Profit = p x 1.909 - 1 (NHL moneylines: p x payout at the current price - 1).
  A candidate needs profit > 0. Take the best first; one play per game; ties go to the earlier start.

THE DAY'S LIST
  1-3 plays per ET day, games starting that ET day; "nothing today" is allowed. No other cap or filter.
  Each build adds the best qualifying candidates until the day has 3 plays. A play is LOCKED the build it is first
  listed (its line, price and reasons as of then) and never changes or leaves the list after that, even if a later
  build would rank it lower; later builds can only add plays while the day has fewer than 3.

LOG AND GRADES (append-only)
  top_plays.log: one encrypted line per record (AES-256 via openssl, key = the TOP_PLAYS_KEY secret), because the repo
  is public. Records are only ever appended: 'play' (locked), 'removed' (a Research Assistant knock-out, with what it
  would have been) and 'grade'. Git history shows nothing was edited.
  Grades, kept apart for strategy picks, news picks and removed picks:
    result  win / loss / push at the listed line (teaser: both legs +6; NHL: moneyline at the listed price, in units);
    CLV     whether the closing line (last market line we logged before the start) moved toward the play.

PRIVATE
  Never on the public site, spots files, Best spots, the data branch or the build log (counts only). The only reader
  is the login-gated Cloudflare copy's /top-plays page, served only to the testers named in the TOP_PLAYS_VIEWERS
  Cloudflare variable.

BACKTEST (pre-registered with these rules): the strategy-pick ranking on past seasons, using the pick-level research
caches that exist: CBB Brick Bounce-Back (net 3P% gap 7+, graded at the close, 2022-27; our line = the walk-forward
CBB v2 line, cbbm_v2_preds.csv) and CFB Opener Snipe (|v2 - opener| >= 3, weeks 5+, graded at the opener,
cfbm_v2_preds.csv). Components that can't be rebuilt historically (line at listing time, Research Assistant, move) are
left out. Per day, the top 3 by the ranking vs the rest. The ranking "adds value" only if the top 3 beat the rest by
2+ points with one-sided z >= 1.645; otherwise Dylan is told it only orders picks whose edge is the strategy's own.
Known going in (CLAUDE.md): Brick picks did better when CBB v2 agreed (54.8% vs 51.7%).
"""
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, 'top_plays.log')
KEY = 'TOP_PLAYS_KEY'
NEED = 100 * 110 / 210                 # 52.38%: break-even at -110
PAY = 1 + 100 / 110                    # decimal payout at -110
NEWS_NBA_PTS, BACK_DISCOUNT, NEWS_NHL_PCT, KEY_PTS = 2.0, 0.7, 2.0, 2.0
NBA_PP = 3.0                           # win-chance points per point of spread, NBA
PER_PT, RATE_CAP, PRO_CAP = 0.5, 3.0, 1.0
PRICE_PP, PRICE_UP, MOVE_CAP, AGREE = 1.5, 3.0, 2.0, 1.0
MAX_PLAYS, FRESH_H, LATE_H = 3, 12, 3
NHL_VIG, NHL_TOTAL = 0.02, 6.2         # price = no-vig chance + 2 pts of vig; goals per game (nhl_dashboard.TOTAL)
TEASE = 6
UNSURE = re.compile(r'questionable|doubtful|game[- ]time|day-to-day|uncertain', re.I)
CONFIRMS = re.compile(r'official|\bteam\b|coach|club|announced|press release', re.I)
FLV = 'Fair Line Value'


# ---------------- the encrypted, append-only log ----------------
def _openssl():
    for p in (shutil.which('openssl'), r'C:\Program Files\Git\usr\bin\openssl.exe', r'C:\Program Files\Git\mingw64\bin\openssl.exe'):
        if p and os.path.exists(p):
            return p
    return None


def ready():
    return bool(os.environ.get(KEY)) and bool(_openssl())


def _crypt(data, decrypt=False):
    r = subprocess.run([_openssl(), 'enc', '-aes-256-cbc', '-pbkdf2', '-salt', '-a', '-A', '-pass', f'env:{KEY}']
                       + (['-d'] if decrypt else []), input=data, capture_output=True, timeout=30)
    if r.returncode:
        raise RuntimeError('openssl failed')
    return r.stdout


def read_log():
    out = []
    if not os.path.exists(LOG) or not ready():
        return out
    with open(LOG, encoding='ascii') as f:
        for line in f:
            if line.strip():
                try:
                    out.append(json.loads(_crypt(line.strip().encode() + b'\n', True).decode('utf-8')))
                except Exception:
                    out.append({'type': 'unreadable'})
    return out


def append(recs):
    """Only ever appends: one encrypted line per record."""
    if not recs:
        return
    with open(LOG, 'a', encoding='ascii', newline='\n') as f:
        for r in recs:
            f.write(_crypt(json.dumps(r, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).decode().strip() + '\n')


# ---------------- helpers ----------------
def _num(x):
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _sgn(side):
    return 1 if side in ('home', 'over') else -1


def _clip(v, cap):
    return max(-cap, min(cap, v))


def wilson_lo(rate, n, z=1.96):
    if not n:
        return rate
    d = 1 + z * z / n
    c = rate + z * z / (2 * n)
    return (c - z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n))) / d


def _mid(rate, lo):
    return 100 * (rate + lo) / 2


def _kick(s):
    t = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    return (t if t.tzinfo else t.replace(tzinfo=ET)).astimezone(ET)


def _json(path):
    try:
        with open(os.path.join(HERE, path), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_CANDS = {}


def _candidates(sport):
    if sport not in _CANDS:
        _CANDS[sport] = {str(g.get('gid')): g for g in (_json(f'gap_candidates_{sport}.json').get('games') or [])}
    return _CANDS[sport]


def _nhl_p(margin):
    import nhl_model
    return float(nhl_model.prob_from_margin(margin, NHL_TOTAL))


def _hours(a, b):
    return (b - a).total_seconds() / 3600


def _fmt_line(side_name, line, side):
    """'Duke −4.5' from a home margin (+ = home favored) and the side; totals 'Under 47.5'."""
    if side in ('over', 'under'):
        return f'{side.title()} {line:g}'
    pts = -line if side == 'home' else line
    return f'{side_name} ' + ('PK' if abs(pts) < 0.25 else f'{pts:+g}'.replace('-', '−'))


# ---------------- the Research Assistant ----------------
def _note(sport, gid):
    import gap_research as gr
    try:
        return gr.game_note(sport, gid) or {}
    except Exception:
        return {}


def _note_texts(n):
    out = [(n.get('why') or '', n.get('basis') or ''), (n.get('story') or '', n.get('basis') or '')]
    out += [(r.get('text') or '', r.get('source') or '') for r in n.get('reasons') or []]
    up = n.get('update') if isinstance(n.get('update'), dict) else {}
    out.append((up.get('text') or '', ''))
    return [(t, s) for t, s in out if t]


def _checked(sport, gid, n, keys):
    """Latest Research Assistant check of this game (game note or either team's note), or None."""
    import gap_research as gr
    ts = [n.get('checked')]
    for k, name in keys:
        if k:
            try:
                ts.append((gr.team_note(sport, gid, k, name) or {}).get('checked'))
            except Exception:
                pass
    ts = [_kick(t) for t in ts if t]
    return max(ts) if ts else None


def knockout(cand_g, n):
    """R1-R3: why the Research Assistant removes a strategy candidate, or ''."""
    if n.get('verdict') == 'explained':
        return 'R1 the Research Assistant says the news explains the gap'
    for team, wc in ((cand_g or {}).get('what_changed') or {}).items():
        for x in wc.get('maybe') or []:
            if (x.get('pts') or 0) >= KEY_PTS:
                return f"R2 {x['player']} ({team}) is {x.get('status') or 'questionable'}, worth {x['pts']:g} pts"
    for x in (cand_g or {}).get('if_out') or []:
        if (x.get('pts') or 0) >= KEY_PTS and UNSURE.search(str(x.get('status') or '')):
            return f"R2 {x['player']} is {x['status']}, worth {x['pts']:g} pts"
    if n.get('verdict') == 'partly' and n.get('basis') in ('reported', 'unclear'):
        return f"R3 the Research Assistant's sources are weak ({n['basis']})"
    return ''


def ra_line(n):
    if not n:
        return 'No Research Assistant note for this game.'
    v = {'explained': 'news explains the gap', 'partly': 'news explains part of the gap',
         'unexplained': 'no news explains the gap'}.get(n.get('verdict'), 'checked')
    why = (n.get('why') or (n.get('reasons') or [{}])[0].get('text') or '').strip()
    return f'Research Assistant: {v}.' + (f' {why}' if why else '')


# ---------------- strategy candidates (from Best spots) ----------------
def _proof_system(sport, key):
    import systems as sy
    b = sy.bench(key)
    r = ((sy.results().get(sport) or {}).get(key) or {}).get(b if b in ('open', 'close') else 'close') or {}
    a = r.get('all') or {}
    if a.get('rate') is None:
        c = ((_json('criteria.json').get('strategies') or {}).get(key) or {})
        a = {'rate': c.get('rate'), 'n': c.get('n')}
    if a.get('rate') is None:
        return None, b
    lo = a.get('lo') if a.get('lo') is not None else wilson_lo(a['rate'], a.get('n') or 0)
    return (a['rate'], lo, a.get('n')), b


def _reasons(s):
    """[(key, name, market, side, line, p_base, bench, record)] for one Best spots row."""
    import systems as sy
    sport = s['sport'].lower()
    out = []
    for x in s.get('priced') or []:
        pr = x['proof']
        lo = pr.get('lo') if pr.get('lo') is not None else wilson_lo(pr['rate'], pr['n'])
        out.append(('priced', FLV, x['kind'].lower(), x['side'], _num(x.get('line')),
                    (100 * x['p'] + _mid(pr['rate'], lo)) / 2, 'priced',
                    f"{100 * pr['rate']:.0f}% of {pr['n']:,} vs the opener ({pr['slice']}); covers {100 * x['p']:.1f}% at this line"))
    for x in s.get('systems') or []:
        k = x.get('key')
        proof, b = _proof_system(sport, k)
        if not proof:
            continue
        out.append((k, sy.NAMES.get(k, x.get('label', k)), x.get('kind') or 'spread', x.get('side'), _num(x.get('line')),
                    _mid(proof[0], proof[1]), b, x.get('record') or f'{100 * proof[0]:.0f}% of {proof[2]:,}'))
    return out


def strategy_candidates(rows, now):
    """(candidates, removed, teaser legs) for today's Best spots games."""
    cands, removed, legs = [], [], []
    today = now.date()
    for s in rows or []:
        sport, gid = s['sport'].lower(), str(s.get('gid') or '')
        kick = _kick(s['kick'])
        if not gid or kick.date() != today or kick <= now:
            continue
        cg = _candidates(sport).get(gid) or {}
        n = _note(sport, gid)
        checked = _checked(sport, gid, n, [(cg.get('home'), cg.get('home_name')), (cg.get('away'), cg.get('away_name'))])
        waiting = not ((checked and _hours(checked, now) <= FRESH_H) or _hours(now, kick) <= LATE_H)
        ko = knockout(cg, n)
        base = {'sport': sport, 'gid': gid, 'gids': [f'{sport}|{gid}'], 'kick': kick.isoformat(), 'home': s['home'],
                'away': s['away'], 'kind': 'strategy', 'ra': ra_line(n)}
        mkt, opn, ours = _num(s.get('market_num')), _num(s.get('open_num')), _num(s.get('ours_num'))
        pin = cg.get('pinnacle') or {}
        groups = {}
        for r in _reasons(s):
            groups.setdefault((r[2], r[3]), []).append(r)
        for (market, side), rs in groups.items():
            if side not in ('home', 'away', 'over', 'under'):
                continue
            sg = _sgn(side)
            best = max(rs, key=lambda r: r[5])
            parts = {'proof': round(best[5], 2)}
            if market == 'spread':
                now_l, open_l, our_l, pmove = mkt, opn, ours, pin.get('spread_move')
            else:
                now_l, open_l, our_l, pmove = (_num(s.get('total_mkt')) or best[4], _num(s.get('open_total')),
                                               _num(s.get('total_ours')), pin.get('total_move'))
            move = pmove if pmove is not None else (None if now_l is None or open_l is None else now_l - open_l)
            line = best[4] if best[4] is not None else now_l
            if best[6] == 'open' and now_l is not None and open_l is not None:
                parts['price'] = round(min(PRICE_UP, -PRICE_PP * sg * (now_l - open_l)), 2)
            if our_l is not None and now_l is not None:
                parts['ratings'] = round(_clip(PER_PT * sg * (our_l - now_l), PRO_CAP if sport in ('nba', 'nhl') else RATE_CAP), 2)
            if best[6] == 'close' and move is not None:
                parts['move'] = round(_clip(PER_PT * sg * move, MOVE_CAP), 2)
            if len(rs) > 1:
                parts['agree'] = AGREE * (len(rs) - 1)
            p = best[5] + sum(v for k, v in parts.items() if k != 'proof')
            name = s['home'] if side == 'home' else s['away']
            why = [f'Strategy pick: {" + ".join(r[1] for r in rs)}. Record: ' + '; '.join(r[7] for r in rs) + '.']
            if market == 'spread' and s.get('ours') and s.get('market'):
                why.append(f"Our line {s['ours']}, market {s['market']}" + (f", opened {s['open_spread']}" if s.get('open_spread') else '') + '.')
            elif market == 'total' and our_l is not None and now_l is not None:
                why.append(f'Our total {our_l:g}, market {now_l:g}' + (f', opened {open_l:g}' if open_l is not None else '') + '.')
            if move:
                why.append(f"{'Pinnacle' if pmove is not None else 'The line'} has moved {abs(move):g} "
                           f"{'toward' if sg * move > 0 else 'away from'} this side since we first saw it.")
            c = {**base, 'id': f'{today}|{sport}|{gid}|{market}|{side}', 'market': market, 'side': side, 'line': line,
                 'pick': _fmt_line(name, line, side) if line is not None else name, 'strategies': [r[0] for r in rs],
                 'p': round(p, 2), 'parts': parts, 'ev': round(p / 100 * PAY - 1, 4), 'why': why, 'waiting': waiting}
            if ko:
                removed.append({**c, 'type': 'removed', 'reason': ko})
            else:
                cands.append(c)
        if s.get('teaser') and mkt is not None:
            team = s['teaser'][1]
            side = 'home' if team == s['home'] else 'away'
            leg = {**base, 'id': f'{today}|{sport}|{gid}|teaser|{side}', 'market': 'teaser', 'side': side, 'line': mkt,
                   'pick': _fmt_line(team, mkt, side) + ' teased +6', 'waiting': waiting}
            if ko:
                removed.append({**leg, 'type': 'removed', 'reason': ko, 'strategies': ['teaser'], 'why': []})
            else:
                legs.append(leg)
    return cands, removed, legs


def teaser_plays(legs, today):
    c = (_json('criteria.json').get('strategies') or {}).get('teaser') or {}
    rate, n = c.get('rate', 0.764), c.get('n', 717)
    p_leg = _mid(rate, wilson_lo(rate, n))
    legs = sorted([leg for leg in legs if not leg['waiting']], key=lambda leg: leg['kick'])
    out = []
    for a, b in zip(legs[0::2], legs[1::2]):
        out.append({'id': f"{today}|teaser|{a['gid']}+{b['gid']}", 'kind': 'strategy', 'market': 'teaser',
                    'sport': 'nfl', 'gid': f"{a['gid']}+{b['gid']}", 'gids': a['gids'] + b['gids'],
                    'kick': min(a['kick'], b['kick']), 'home': '', 'away': '',
                    'pick': f"Teaser: {a['pick']} + {b['pick']}",
                    'legs': [{k: leg[k] for k in ('sport', 'gid', 'side', 'line', 'pick', 'kick', 'home', 'away')} for leg in (a, b)],
                    'strategies': ['teaser'], 'p': round(p_leg, 2), 'parts': {'leg': round(p_leg, 2)},
                    'ev': round((p_leg / 100) ** 2 * PAY - 1, 4),
                    'why': [f'Strategy pick: Key Number Tease, two legs. Record: {100 * rate:.1f}% of {n:,} legs '
                            f'(needs 72.4% each at −110).'], 'ra': ' | '.join([a['ra'], b['ra']]), 'waiting': False})
    return out


# ---------------- news candidates (NBA, NHL) ----------------
def _confirmed(sport, gid, n, team_key, team_name, player):
    import gap_research as gr
    last = str(player).split()[-1].lower()
    texts = [(t, s) for t, s in _note_texts(n) if last in t.lower()]
    if texts and n.get('basis') in ('official', 'team'):
        return True
    if any(CONFIRMS.search(s or '') for t, s in texts):
        return True
    try:
        x = gr._tonight(sport, gid, team_key, team_name) or {}
    except Exception:
        x = {}
    return last in str(x.get('text') or '').lower() and bool(CONFIRMS.search(str(x.get('source') or '')))


def _proj_move(sport, kick, home, away):
    """(first, last) market home margin we logged for this game, or None."""
    import csv
    try:
        with open(os.path.join(HERE, f'projections_{sport}.csv'), encoding='utf-8') as f:
            for r in csv.DictReader(f):
                if r['home'] == home and r['away'] == away and _kick(r['kickoff']).date() == kick.date():
                    return _num(r['market_first']), _num(r['market_last'])
    except (OSError, ValueError, KeyError):
        pass
    return None


def _nhl_items(gid, g, side, key, name, other, wc, ours, skaters):
    import gap_research as gr
    items = []
    tn = gr.team_note('nhl', gid, key, name) or {}
    gl = tn.get('goalie')
    if gl and tn.get('goalie_status') == 'confirmed' and gr.goalie_role(key, gl) == 'backup':
        gv = next((x.get('goals_vs_usual') for x in wc.get('goalies') or []
                   if gr.goalie_last(x['name']) == gr.goalie_last(gl)), None)
        if gv:
            sg = 1 if side == 'home' else -1
            v = 100 * abs(_nhl_p(ours) - _nhl_p(ours - sg * gv))
            items.append((side if gv > 0 else other, v, gl, f'Backup goalie {gl} confirmed for the {name} '
                          f'({gv:+.2f} goals a game vs their usual mix, {v:.1f} pts of win chance)', True))
    for nm, pct, kind, _missed in skaters.get(key) or []:
        if kind in ('new', 'back') and pct >= NEWS_NHL_PCT:
            items.append((other if kind == 'new' else side, pct, nm,
                          f"{nm} ({name}) is {'out' if kind == 'new' else 'back'}, worth {pct:g} pts of win chance", False))
    return items


def news_candidates(now):
    out = []
    today = now.date()
    skaters = _json('news_cache_nhl_skaters.json')
    if not skaters or _hours(_kick(skaters.get('generated') or '2000-01-01T00:00:00+00:00'), now) > 3:
        skaters = {}
    for sport in ('nba', 'nhl'):
        for gid, g in _candidates(sport).items():
            if not g.get('kick'):
                continue
            kick = _kick(g['kick'])
            mkt, ours = _num(g.get('market')), _num(g.get('ours'))
            if kick.date() != today or kick <= now or mkt is None or ours is None:
                continue
            n = _note(sport, gid)
            items = []          # (side helped, value, player, what, already confirmed, team key, team name)
            for side, key, name in (('home', g['home'], g['home_name']), ('away', g['away'], g['away_name'])):
                other = 'away' if side == 'home' else 'home'
                wc = (g.get('what_changed') or {}).get(name) or {}
                if sport == 'nba':
                    for x in wc.get('out') or []:
                        if x['pts'] >= NEWS_NBA_PTS:
                            items.append((other, x['pts'], x['player'], f"{x['player']} ({name}) is out ({x.get('status')}), worth {x['pts']:g} pts", False, key, name))
                    for x in wc.get('back') or []:
                        v = BACK_DISCOUNT * x['pts']
                        if (x.get('missed') or 0) >= 1 and v >= NEWS_NBA_PTS:
                            items.append((side, v, x['player'], f"{x['player']} ({name}) is back after missing {x['missed']} games, worth {x['pts']:g} pts, counted {v:.1f} for a first game back", False, key, name))
                else:
                    items += [it + (key, name) for it in _nhl_items(gid, g, side, key, name, other, wc, ours, skaters)]
            for side, v, player, what, sure, key, name in items:
                if not sure and not _confirmed(sport, gid, n, key, name, player):
                    continue
                sg = _sgn(side)
                if sport == 'nba':
                    mv = (g.get('pinnacle') or {}).get('spread_move')
                    if mv is None and _num(g.get('opened')) is not None:
                        mv = mkt - _num(g['opened'])
                    moved, past = sg * (mv or 0), sg * (mkt - ours)
                    rating = _clip(PER_PT * sg * (ours - mkt), PRO_CAP)
                    p = NEED + 0.5 * (v - max(0.0, moved)) * NBA_PP + rating
                    price, market = PAY, 'spread'
                    pick = _fmt_line(g['home_name'] if side == 'home' else g['away_name'], mkt, side)
                else:
                    pm = _nhl_p(mkt)
                    fl = _proj_move('nhl', kick, g['home'], g['away'])
                    moved = 100 * sg * (_nhl_p(fl[1]) - _nhl_p(fl[0])) if fl and None not in fl else 0.0
                    past = 100 * sg * (pm - _nhl_p(ours))
                    p_side = pm if side == 'home' else 1 - pm
                    rating = _clip(PER_PT * 100 * sg * (_nhl_p(ours) - pm), PRO_CAP)
                    p = 100 * p_side + 0.5 * (v - max(0.0, moved)) + rating   # base = the market's no-vig chance
                    price, market = 1 / (p_side + NHL_VIG), 'moneyline'
                    us = round(100 * (price - 1)) if price >= 2 else round(-100 / (price - 1))
                    pick = f"{g['home_name'] if side == 'home' else g['away_name']} moneyline (about {us:+d})"
                if moved >= v / 2 or past >= v / 2:
                    continue
                out.append({'id': f'{today}|{sport}|{gid}|news|{side}', 'kind': 'news', 'sport': sport, 'gid': gid,
                            'gids': [f'{sport}|{gid}'], 'kick': kick.isoformat(), 'home': g['home'], 'away': g['away'],
                            'market': market, 'side': side, 'line': mkt, 'price': round(price, 4), 'pick': pick,
                            'p': round(p, 2), 'ev': round(p / 100 * price - 1, 4), 'strategies': [],
                            'parts': {'news': round(v, 2), 'moved': round(moved, 2), 'ratings': round(rating, 2)},
                            'why': [f'News pick: {what}.', f"The line has moved {max(0.0, moved):.1f} of that so far. "
                                    f"Our line {g.get('ours_text')}, market {g.get('market_text')}."],
                            'ra': ra_line(n), 'waiting': False})
    return out


# ---------------- grading ----------------
def _results(sport):
    """({game_id: margin}, {game_id: total}, projections rows by id, by (ET date, home, away))."""
    import pandas as pd
    import weekly_review as wr
    log = pd.read_csv(os.path.join(HERE, f'projections_{sport}.csv'), dtype={'game_id': str})
    log['kickoff'] = pd.to_datetime(log['kickoff'], utc=True)
    res = wr.results(sport, log)
    tot = wr.result_totals(sport) if sport not in ('nba', 'nhl') else {}
    rows = {r.game_id: r for r in log.itertuples()}
    alt = {(r.kickoff.tz_convert(ET).date().isoformat(), r.home, r.away): r for r in log.itertuples()}
    return res, tot, rows, alt


def _leg_result(leg, data, market):
    """(how far the side won by, how far the closing line moved toward it) or None until there is a final."""
    res, tot, rows, alt = data
    r = rows.get(str(leg['gid'])) or alt.get((_kick(leg['kick']).date().isoformat(), leg.get('home'), leg.get('away')))
    if r is None or r.game_id not in res:
        return None
    m, sg, line = res[r.game_id], _sgn(leg['side']), leg['line']
    close = _num(r.market_last)
    if market == 'total':
        t = tot.get(r.game_id)
        if t is None:
            return None
        try:
            close = _num(((json.loads(r.context) or {}).get('total') or [None, None])[1])
        except (TypeError, ValueError):
            close = None
        return sg * (t - line), None if close is None else sg * (close - line)
    if market == 'moneyline':
        return sg * m, None if close is None else round(100 * sg * (_nhl_p(close) - _nhl_p(line)), 2)
    return sg * (m - line) + (TEASE if market == 'teaser' else 0), None if close is None else sg * (close - line)


def grade(recs, now):
    done = {r['id'] for r in recs if r.get('type') == 'grade'}
    todo = [r for r in recs if r.get('type') in ('play', 'removed') and r['id'] not in done
            and _kick(r['kick']) + timedelta(hours=4) < now]
    out, cache = [], {}
    for r in todo:
        got = []
        for leg in r.get('legs') or [r]:
            sp = leg['sport']
            if sp not in cache:
                try:
                    cache[sp] = _results(sp)
                except Exception as e:
                    print(f'  Top Plays: no {sp} results ({type(e).__name__})')
                    cache[sp] = None
            got.append(_leg_result(leg, cache[sp], r['market']) if cache[sp] else None)
        if any(x is None for x in got):
            if _kick(r['kick']) + timedelta(days=7) < now:
                out.append({'type': 'grade', 'id': r['id'], 'result': 'no result', 'units': 0, 'clv': None,
                            'graded': now.isoformat(timespec='minutes')})
            continue
        vals = [x[0] for x in got]
        result = 'win' if all(v > 0 for v in vals) else 'loss' if any(v < 0 for v in vals) else 'push'
        price = r.get('price') or PAY
        clv = [x[1] for x in got if x[1] is not None]
        out.append({'type': 'grade', 'id': r['id'], 'result': result,
                    'units': round(price - 1, 3) if result == 'win' else -1 if result == 'loss' else 0,
                    'clv': None if not clv else round(sum(clv) / len(clv), 2), 'graded': now.isoformat(timespec='minutes')})
    return out


# ---------------- the build step ----------------
def held_removals(now):
    """Today's games held off Best spots (news explains the gap / QB change) that had a proven reason: logged as removed."""
    out = []
    for sport in ('nfl', 'cfb', 'cbb'):
        for s in _json(f'spots_{sport}.json') or []:
            if not s.get('hold') or not s.get('gid'):
                continue
            kick = _kick(s['kick'])
            if kick.date() != now.date() or kick <= now:
                continue
            import systems as sy
            proven = [x for x in s.get('systems') or [] if not x.get('tracking')] + [
                x for x in s.get('priced') or [] if x.get('proof') and sy.strict_proof(x['proof'], f"{sport}_{x['kind'].lower()}|{x['proof']['slice']}")]
            if not proven:
                continue
            x = proven[0]
            market = (x.get('kind') or 'spread').lower()
            line = _num(x.get('line')) if x.get('line') is not None else _num(s.get('market_num'))
            side = x.get('side')
            name = s['home'] if side == 'home' else s['away']
            out.append({'type': 'removed', 'id': f"{now.date()}|{sport}|{s['gid']}|held", 'kind': 'strategy', 'sport': sport,
                        'gid': str(s['gid']), 'gids': [f"{sport}|{s['gid']}"], 'kick': kick.isoformat(), 'home': s['home'],
                        'away': s['away'], 'market': market, 'side': side, 'line': line,
                        'pick': _fmt_line(name, line, side) if line is not None and side else str(side),
                        'strategies': [x.get('key') or 'priced'],
                        'reason': 'Held off Best spots: ' + (s['hold'] if isinstance(s['hold'], str) else 'news hold')})
    return out


def run(rows):
    """Called by build_site.main with Best spots' filtered rows. Prints counts only (the build log is public)."""
    if not ready():
        print('Top Plays: no key, skipped')
        return
    now = datetime.now(ET)
    log = read_log()
    today = now.date().isoformat()
    have = {r['id'] for r in log if r.get('type') in ('play', 'removed')}
    listed = [r for r in log if r.get('type') == 'play' and r.get('day') == today]
    taken = {g for r in listed for g in r['gids']}
    cands, removed, legs = strategy_candidates(rows, now)
    cands += teaser_plays(legs, today)
    try:
        cands += news_candidates(now)
    except Exception as e:
        print(f'  Top Plays: news picks skipped ({type(e).__name__})')
    new = [r for r in removed + held_removals(now) if r['id'] not in have]
    slots = MAX_PLAYS - len(listed)
    for c in sorted(cands, key=lambda c: (-c['ev'], c['kick'])):
        if slots <= 0:
            break
        if c['ev'] <= 0 or c['waiting'] or c['id'] in have or set(c['gids']) & taken:
            continue
        new.append({**c, 'type': 'play', 'day': today, 'listed': now.isoformat(timespec='minutes')})
        taken |= set(c['gids'])
        slots -= 1
    for r in new:
        r.pop('waiting', None)
    grades = grade(log + new, now)
    append(new + grades)
    print(f'Top Plays: {len(listed) + sum(r["type"] == "play" for r in new)} on today\'s list, '
          f'{sum(r["type"] == "removed" for r in new)} removed, {len(grades)} graded')


# ---------------- the private page (stdlib only: the Cloudflare deploy job has no pandas) ----------------
CSS = ('body{margin:0;background:#f8fafc;font:15px/1.5 system-ui,sans-serif;color:#0f172a}main{max-width:820px;margin:0 auto;padding:20px}'
       'h1{font-size:22px;margin:0}h2{font-size:17px;margin:28px 0 8px}.sub{color:#475569;font-size:13px;margin:4px 0 16px}'
       '.play{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;margin:10px 0}'
       '.pick{font-weight:700;font-size:16px}.tag{display:inline-block;font-size:11px;font-weight:700;border-radius:4px;'
       'padding:1px 6px;margin-right:6px;vertical-align:2px}.strategy{background:#ccfbf1;color:#115e59}.news{background:#fef3c7;color:#92400e}'
       '.removed{background:#fee2e2;color:#991b1b}.meta{color:#475569;font-size:13px}ul{margin:6px 0 0;padding-left:18px}'
       'table{border-collapse:collapse;width:100%;background:#fff;font-size:13px}td,th{border-bottom:1px solid #e2e8f0;padding:5px 6px;text-align:left}'
       '.win{color:#15803d;font-weight:600}.loss{color:#b91c1c;font-weight:600}')


def _e(x):
    return html.escape(str(x if x is not None else ''))


def _when(iso):
    t = _kick(iso)
    return t.strftime('%a %b %d, %I:%M %p').replace(' 0', ' ') + ' ET'


def _card(r, g):
    tag = 'removed' if r['type'] == 'removed' else r.get('kind', 'strategy')
    label = {'removed': 'Removed by the Research Assistant', 'news': 'News pick', 'strategy': 'Strategy pick'}[tag]
    res = ''
    if g:
        cls = 'win' if g['result'] == 'win' else 'loss' if g['result'] == 'loss' else ''
        clv = '' if g.get('clv') is None else f" · closing line {'moved toward it' if g['clv'] > 0 else 'moved against it' if g['clv'] < 0 else 'did not move'}"
        res = f'<div class="meta"><span class="{cls}">{_e(g["result"].title())}</span> ({g["units"]:+g} units){_e(clv)}</div>'
    lines = list(r.get('why') or [])
    if r['type'] == 'removed':
        lines.insert(0, f"Why removed: {r.get('reason')}")
    if r.get('ra'):
        lines.append(r['ra'])
    if r['type'] == 'play':
        lines.append(f"Our estimate: wins {r['p']:.1f}% (about {100 * r['ev']:+.1f}¢ per $1). Pieces: "
                     + ', '.join(f'{k} {v:+g}' if k not in ('proof', 'leg', 'news') else f'{k} {v:g}' for k, v in (r.get('parts') or {}).items()) + '.')
    sport = (r.get('sport') or '').upper()
    game = '' if r.get('legs') else f" · {_e(r.get('away'))} @ {_e(r.get('home'))}"
    return (f'<div class="play"><span class="tag {tag}">{label}</span><span class="pick">{_e(r.get("pick"))}</span>'
            f'<div class="meta">{sport}{game} · {_e(_when(r["kick"]))}'
            + (f" · listed {_e(_when(r['listed']))}" if r.get('listed') else '') + '</div>'
            + '<ul>' + ''.join(f'<li>{_e(x)}</li>' for x in lines) + '</ul>' + res + '</div>')


def _record(rows, grades):
    g = [grades[r['id']] for r in rows if r['id'] in grades and grades[r['id']]['result'] in ('win', 'loss', 'push')]
    w, l, p = (sum(x['result'] == k for x in g) for k in ('win', 'loss', 'push'))
    units = sum(x['units'] for x in g)
    c = [x['clv'] for x in g if x.get('clv') is not None]
    toward = sum(x > 0 for x in c)
    pct = f'{100 * w / (w + l):.0f}%' if w + l else '-'
    return (f'<td>{w}-{l}' + (f'-{p}' if p else '') + f'</td><td>{pct}</td><td>{units:+.2f}</td>'
            f'<td>{f"{toward} of {len(c)}" if c else "-"}</td><td>{len(rows) - len(g)}</td>')


def page(out):
    recs = read_log()
    grades = {r['id']: r for r in recs if r.get('type') == 'grade'}
    plays = [r for r in recs if r.get('type') == 'play' and r.get('kick')]
    removed = [r for r in recs if r.get('type') == 'removed' and r.get('kick')]
    now = datetime.now(ET)
    today = now.date().isoformat()
    day = [r for r in plays if r.get('day') == today]
    body = [f'<h1>Top Plays</h1><p class="sub">Private. Updated {_e(_when(now.isoformat()))}. Built by the hourly build '
            'from our ratings, the strategies that passed our tests, and the Research Assistant (rules: top_plays.py). '
            'Each play is locked when it is first listed and graded at that line.</p>',
            f'<h2>Today, {_e(now.strftime("%a %b %d").replace(" 0", " "))}</h2>']
    body += [_card(r, grades.get(r['id'])) for r in day] or ['<p class="meta">Nothing today yet. "Nothing today" is allowed: '
                                                              'a play shows up only when a game clears the rules.</p>']
    rm_today = [r for r in removed if r['id'].startswith(today)]
    if rm_today:
        body.append('<h2>Removed today</h2>' + ''.join(_card(r, grades.get(r['id'])) for r in rm_today))
    body.append('<h2>Record</h2><table><tr><th></th><th>W-L</th><th>Win %</th><th>Units</th><th>Line moved toward it</th><th>Not graded yet</th></tr>')
    for name, rows in (('Strategy picks', [r for r in plays if r.get('kind') == 'strategy']),
                       ('News picks', [r for r in plays if r.get('kind') == 'news']),
                       ('Removed by the Research Assistant', removed)):
        body.append(f'<tr><td>{name}</td>{_record(rows, grades)}</tr>')
    body.append('</table><p class="meta">Win % needs 52.4% at −110. Removed picks are graded as if they had been '
                'listed, to see whether the Research Assistant helps. Small samples mean little.</p>')
    past = sorted([r for r in plays + removed if not r['id'].startswith(today)], key=lambda r: r['kick'], reverse=True)[:60]
    if past:
        body.append('<h2>Earlier</h2>' + ''.join(_card(r, grades.get(r['id'])) for r in past))
    import desk_block                                  # private, same gate (2026-12-29)
    body.insert(0, desk_block.block())
    import nba_props_log                               # private NBA player projections test, same gate (2026-12-27)
    body.append(nba_props_log.page_block())
    doc = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
           f'initial-scale=1"><meta name="robots" content="noindex"><title>Top Plays</title><style>{CSS}</style></head>'
           f'<body><main>{"".join(body)}</main></body></html>')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(doc)
    print(f'Top Plays page written ({len(plays)} plays in the log)')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--page':
        if ready():
            page(sys.argv[2])
        else:
            print('Top Plays: no key, no page')
