"""
extras.py
AlphaPoint Sports — shared research features used by all three dashboards
Dylan Kelly

  Rating history   ratings_history_{sport}.csv keeps one composite rating per team per day
                   (committed by the GitHub build), which drives "Biggest movers" and the
                   rating trend on team pages.
  Freshness strip  one line per data source showing how current it is; stale sources turn amber.
  Line movement    opened (or first seen) → current posted line on each game card, and whether
                   the market has moved toward or away from our number.
  Situational tags labels on game cards for researched betting spots (CFB bounce-back, NFL teasers).
  Team pages       a team's rating trend, value metrics and game log with ATS results, embedded
                   in the page as JSON and shown in a pop-up when a team name is clicked.
  Best spots       spots_{sport}.json — each dashboard's top upcoming games, read by build_site.py
                   for the home page.
"""

import json
import os
import re
from datetime import datetime, timedelta

import pandas as pd

import dashboard_theme as theme

MOVER_LOOKBACK_DAYS = 7      # "biggest movers" compares today's rating with the snapshot about a week ago
STALE_HOURS         = 12     # a source fetched longer ago than this is shown as stale (fetches run every ≤6h)
SPOT_DAYS           = 7      # home page shows games within this many days


def _nan(v):
    return v is None or (isinstance(v, float) and v != v)


# ==========================================
# RATING HISTORY + MOVERS
# ==========================================
def conf_effects(sport):
    """
    {conference: points} that our own model under- (+) or over- (-) rates that conference by in non-conference games
    (conf_strength_test.py, 2026-11-24: passed its pre-set walk-forward rule for CFB and CBB). Our model's line gets
    + E[home conference] - E[away conference]; in-conference games are unchanged. {} if the table is missing or failed.
    """
    try:
        with open(f'conf_effects_{sport}.json', encoding='utf-8') as f:
            c = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: float(v) for k, v in c.get('effects', {}).items()} if c.get('passed') else {}


def conf_group(team, conference, table):
    """The conference-adjustment group for a team: its own entry if the table has one (Notre Dame), else its conference."""
    return team if team in table else conference


def snapshot_ratings(sport, ratings):
    """Save today's composite rating per team (replacing any earlier snapshot today). Returns the full history."""
    path = f'ratings_history_{sport}.csv'
    today = datetime.now().strftime('%Y-%m-%d')
    hist = (pd.read_csv(path, dtype={'team': str, 'date': str}) if os.path.exists(path)
            else pd.DataFrame(columns=['date', 'team', 'rating']))
    new = pd.DataFrame([{'date': today, 'team': str(t), 'rating': round(float(r), 2)}
                        for t, r in ratings.items() if not _nan(r)])
    hist = pd.concat([hist[hist['date'] != today], new], ignore_index=True).sort_values(['date', 'team'])
    hist.to_csv(path, index=False)
    since = RATING_RESET.get(sport)        # a new rating method: movers and charts compare it only with itself
    if since:
        hist = hist[hist['date'] >= since]
        early = f'ratings_backfill_{sport}.csv'      # the same method re-run for the days before (rating_backfill.py)
        if os.path.exists(early):
            b = pd.read_csv(early, dtype={'team': str, 'date': str})
            hist = pd.concat([b[b['date'] < since], hist])
    start = SEASON_START.get(sport)                  # this season only (in the offseason, the one that just ended)
    if start:
        year = int(today[:4]) - (today[5:] < start)
        hist = hist[hist['date'] >= f'{year}-{start}']
    return hist.reset_index(drop=True)


# Saved ratings use today's method from these dates (2026-11-24: our own models replaced the restricted blends; NFL
# 2026-11-30: the backup-QB adjustment left the rating; CBB 2026-11-29: Haslametrics left it). Older snapshots measure
# something else: they stay in ratings_history_{sport}.csv, and the chart shows ratings_backfill_{sport}.csv instead.
RATING_RESET = {'nfl': '2026-11-30', 'cfb': '2026-11-24', 'cbb': '2026-11-29', 'nba': '2026-12-06', 'nhl': '2026-12-06'}
SEASON_START = {'nfl': '09-01', 'cfb': '08-20', 'cbb': '10-25', 'nba': '10-15', 'nhl': '09-20'}      # month-day
DAILY_DAYS = 14        # the team chart keeps every day this recent, then every third day (smaller page files)


def snapshot_sources(sport, df, key, cols):
    """
    Calibration log: each rating source's (rescaled) rating for every team today, in source_history_{sport}.csv
    (replacing any earlier snapshot today). df: the power table; key: team column; cols: source columns.
    """
    path = f'source_history_{sport}.csv'
    today = datetime.now().strftime('%Y-%m-%d')
    new = df[[key] + [c for c in cols if c in df]].melt(id_vars=key, var_name='source', value_name='rating').dropna()
    new = new.rename(columns={key: 'team'}).assign(date=today)[['date', 'team', 'source', 'rating']]
    new['rating'] = new['rating'].round(2)
    old = (pd.read_csv(path, dtype={'team': str, 'date': str}) if os.path.exists(path)
           else pd.DataFrame(columns=['date', 'team', 'source', 'rating']))
    pd.concat([old[old['date'] != today], new], ignore_index=True).to_csv(path, index=False)


def calibrated(sport, hfa, weights):
    """
    (home edge, source weights) as tuned by the weekly calibration (calibrate.py, calibration.json),
    falling back to the dashboard's own defaults. Sources the calibration doesn't tune keep their default.
    """
    try:
        with open('calibration.json', encoding='utf-8') as f:
            c = json.load(f).get(sport, {})
    except (OSError, ValueError):
        c = {}
    tuned = c.get('weights', {})
    return float(c.get('hfa', hfa)), {s: float(tuned.get(s, w)) for s, w in weights.items()}


def calibrated_value(sport, key, default):
    """One tuned setting from calibration.json (e.g. 'scale', 'tie_boost', 'dc_rho'), or the default."""
    try:
        with open('calibration.json', encoding='utf-8') as f:
            return float(json.load(f).get(sport, {}).get(key, default))
    except (OSError, ValueError, TypeError):
        return default


def _inj_text(e):
    if e['kind'] == 'cluster':
        parts = []
        for p in e['players']:
            m = p.get('missed')
            parts.append(f"{p['name']}" + (f' ({m} gm)' if m else ' (new)' if m == 0 else ''))
        return f"{len(e['players'])} {e['unit']} out: " + ', '.join(parts)
    m, tg = e.get('missed'), e.get('team_games')
    who = f"{e['name']}" + (f" ({e['pos']})" if e.get('pos') else '')
    if e['kind'] == 'waiting':
        return (f"{who} missed the last {'game' if m == 1 else f'{m} games'} · no game status yet"
                + (f" ({e['practice']})" if e.get('practice') else ''))
    if e['kind'] == 'returning':
        return f"{who} returning ({e['status'].lower()}) after missing {m} game{'s' if m != 1 else ''}"
    status = e['status'].lower().replace('injured reserve', 'on IR')
    if m is None:
        return f"{who} {status}"
    if e.get('season_total'):
        return f"{who} {status}" + (f" · has missed {m} of {tg} games" if m else ' · has played every game')
    return f"{who} {status}" + (f" · {m} straight game{'s' if m != 1 else ''} missed" if m else ' · newly out (played last game)')


LIQ_RATIO = 3.0      # one side has 3x the other's resting money ...
LIQ_MIN = 5000.0     # ... and at least this many dollars: flag it as lopsided


def _money(x):
    return f'${x / 1000:,.0f}K' if x >= 1000 else f'${x:,.0f}'


def liquidity_row(sp, name=lambda t: t):
    """
    Game-card row: Kalshi spread-market money resting near the price on each side, at the number closest to the
    posted spread. On Kalshi every resting order is a bet on one side that anyone can take from the other, so
    money resting on the underdog is what's "available to bet the favorite", and vice versa. A big imbalance
    (LIQ_RATIO x and LIQ_MIN+) often means a market maker is leaning toward the side with the big resting money.
    sp: markets.kalshi_spread() result with fav / dog names added.
    """
    if not sp or sp.get('depth_fav') is None:
        return ''
    fav, dog, pts = name(sp['fav']), name(sp['dog']), theme.spread_num(sp['points'])
    to_fav, to_dog = float(sp.get('depth_dog') or 0), float(sp.get('depth_fav') or 0)   # available to bet each side
    hi, lo = max(to_fav, to_dog), min(to_fav, to_dog)
    flag = ''
    if hi >= LIQ_MIN and hi >= LIQ_RATIO * max(lo, 1):
        lean = dog if to_fav > to_dog else fav          # the resting money is on this side
        flag = (f' <span class="newsflag">Lopsided ({hi / max(lo, 1):.0f}:1): resting money is leaning {theme.esc(lean)}, '
                f'often a market maker taking a position</span>')
    thin = ' <span class="muted">(thin market)</span>' if sp.get('thin') else ''
    return (f'<div class="lmove">{theme.k("Kalshi liquidity")}Available to bet {theme.esc(fav)} −{pts}: '
            f'<b>{_money(to_fav)}</b> · {theme.esc(dog)} +{pts}: <b>{_money(to_dog)}</b>{thin}{flag}</div>')


def injury_card_row(cards, away, home, name=lambda t: t, sport=None, gen=None):
    """
    Game-card injury row: key players out or questionable, cluster injuries, and players returning, with games
    missed so a reader can judge whether the market has already priced it in. cards: {team: [card entries]}
    (injury_wire.card_entries) or, for news-based sports, {team: [curated wire items]}.
    """
    lines = []
    for t in (away, home):
        for e in (cards or {}).get(t, []):
            if 'kind' in e:
                txt = _inj_text(e)
                cls = 'ret' if e['kind'] == 'returning' else ''
            elif e.get('tag') in ('QB', 'KEY', 'CLUSTER', 'RETURNING'):
                txt = ' '.join(str(e.get('text', '')).split())
                if e.get('impact') and e['impact'].get('team_games'):
                    gp, tg = e['impact']['games'], e['impact']['team_games']
                    txt = f"{e.get('player') or txt.split(' — ')[0]} {e.get('status', '').lower()} · has played {gp} of {tg} games"
                txt = txt if len(txt) <= 240 else txt[:239].rsplit(' ', 1)[0] + '…'   # curation allows 200; show it all
                cls = 'ret' if e.get('tag') == 'RETURNING' else ''
            else:
                continue
            lines.append(f'<span class="inj {cls}"><b>{theme.esc(name(t))}:</b> {theme.esc(txt)}</span>')
    if not lines:
        return ''
    asof = ''
    if sport:        # when the curated wire was last checked (Dylan, 2026-11-20: say when everything was updated)
        try:
            import gap_research as gr
            gen = gen or json.load(open(f'injury_wire_{sport}.json', encoding='utf-8')).get('generated')
            asof = f'<span class="hint injasof">Checked {theme.esc(gr.when_text(gen))}</span>' if gen else ''
        except (OSError, ValueError):
            pass
    return f'<div class="lmove injrow">{theme.k("Injuries")}<span class="injlist">{"".join(lines)}</span>{asof}</div>'


PROJ_COLS = ['game_id', 'kickoff', 'home', 'away', 'neutral', 'first_logged', 'last_logged', 'ours_first', 'ours_last',
             'market_first', 'market_last', 'opened', 'confidence', 'flags', 'sources_last', 'hfa', 'context']
PROJ_TEXT = ['kickoff', 'home', 'away', 'first_logged', 'last_logged', 'confidence', 'flags', 'sources_last', 'context']


def source_lines(home_vals, away_vals, hfa):
    """{source: that source's own projected home margin} for the calibration log."""
    return {s: round(home_vals[s] - away_vals[s] + hfa, 2) for s in home_vals
            if s in away_vals and not _nan(home_vals[s]) and not _nan(away_vals[s])}


_PREGAME = {}


def pregame_line(sport, game_id, home, away):
    """
    Our last logged pre-kickoff line (home margin, from projections_{sport}.csv) for a game that has started, oriented
    to this card's home team, or None. Final cards show this instead of a line rebuilt from today's ratings, which
    already include the game's own result (Dylan, 2026-12-06 audit: Liberty showed −17.5 after the game, −21.7 before).
    """
    if sport not in _PREGAME:
        path = f'projections_{sport}.csv'
        try:
            df = pd.read_csv(path, dtype={'game_id': str}, usecols=['game_id', 'home', 'away', 'ours_last'])
            _PREGAME[sport] = {g: (h, a, v) for g, h, a, v in df.itertuples(index=False) if not _nan(v)}
        except (OSError, ValueError):
            _PREGAME[sport] = {}
    h, a, v = _PREGAME[sport].get(str(game_id), (None, None, None))
    if v is None:
        return None
    if (h, a) == (home, away):
        return float(v)
    if (h, a) == (away, home):
        return -float(v)
    return None


NAN = float("nan")
_PREMKT = {}


def pregame_market(sport, game_id, home, away):
    """
    (market line as a home margin, market total) from our last look before kickoff, NaN when we never saw one. The NFL feed
    drops the line of a game while it is being played, so Monday night's card said 'Not posted yet' under a note about the
    market (Dylan, 2026-12-28 audit).
    """
    if sport not in _PREMKT:
        try:
            df = pd.read_csv(f'projections_{sport}.csv', dtype={'game_id': str}, usecols=['game_id', 'home', 'away', 'market_last', 'context'])
            _PREMKT[sport] = {g: (h, a, m, c) for g, h, a, m, c in df.itertuples(index=False)}
        except (OSError, ValueError):
            _PREMKT[sport] = {}
    h, a, m, c = _PREMKT[sport].get(str(game_id), (None, None, NAN, None))
    if {h, a} != {home, away}:
        return NAN, NAN
    try:
        t = (json.loads(c) or {}).get('total', [None, None])[1]
    except (TypeError, ValueError):
        t = None
    m = NAN if _nan(m) else float(m)
    return (m if h == home else -m), (NAN if t is None else float(t))


def current_items(items, played):
    """
    Injury Wire items {team: [...]} without the ones written about a game that is over: 'a full go for Texas Tech' was still on
    Miami's next card (Dylan, 2026-12-28 audit). played: {team: [(opponent, 'YYYY-MM-DD')]}, finished games only. Quarterback
    items stay: they hold leans and strategies until the wire itself drops them.
    """
    import injury_wire as iw

    def old(team, i):
        return i.get('tag') != 'QB' and any(
            str(i.get('date') or '9') < day and re.search(r'\b(?:for|against|vs\.?|versus|to face)\s+(?:the\s+)?' + re.escape(opp) + r'\b' + iw.LONGER_NAME, str(i.get('text') or ''))
            for opp, day in played.get(team, ()))
    out = {t: [i for i in its if not old(t, i)] for t, its in (items or {}).items()}
    return {t: its for t, its in out.items() if its}


def log_projections(sport, rows):
    """
    Calibration log (internal, never shown as a picks record): our pregame line for every upcoming game in
    projections_{sport}.csv — first and last values before kickoff for our line and the market, the opener,
    confidence, guard flags, and each source's own line. Results and closing lines are joined later.
    rows: dict(game_id, kickoff, home, away, neutral, ours, market, opened, confidence, flags, sources) — home margins.
    context (optional, for the Model performance tab): {signals: {team: BUY/SELL}, tags: [[label, team]],
    mu_side: team the biggest matchup edge favors, total, probs: [home, (draw,) away]}.
    """
    path = f'projections_{sport}.csv'
    df = pd.read_csv(path, dtype={'game_id': str}) if os.path.exists(path) else pd.DataFrame(columns=PROJ_COLS)
    df = df.reindex(columns=PROJ_COLS)
    df[PROJ_TEXT] = df[PROJ_TEXT].astype(object)
    now = pd.Timestamp.now(tz='UTC')
    stamp = now.isoformat(timespec='minutes')
    idx = {g: i for i, g in enumerate(df['game_id'].astype(str))}
    r2 = lambda v: None if _nan(v) else round(float(v), 2)
    new = []
    for r in rows:
        if r.get('kickoff') is None or pd.isna(r['kickoff']):
            continue
        k = pd.Timestamp(r['kickoff'])
        k = (k.tz_localize('America/New_York') if k.tzinfo is None else k).tz_convert('UTC')
        if k <= now:
            continue                                   # only pregame values are logged
        last = {'kickoff': k.isoformat(), 'last_logged': stamp, 'ours_last': r2(r.get('ours')),
                'market_last': r2(r.get('market')), 'opened': r2(r.get('opened')), 'confidence': r.get('confidence') or '',
                'flags': ','.join(r.get('flags') or []), 'sources_last': json.dumps(r.get('sources') or {}), 'hfa': r2(r.get('hfa')),
                'context': json.dumps(r.get('context') or {})}
        gid = str(r['game_id'])
        if gid in idx and df.at[idx[gid], 'home'] == r['away'] and df.at[idx[gid], 'away'] == r['home']:
            # the source swapped home/away (CFBD did on a neutral-site title game, 2026-12-02): re-orient what we stored
            i = idx[gid]
            df.at[i, 'home'], df.at[i, 'away'] = r['home'], r['away']
            for c in ('ours_first', 'market_first'):
                if not _nan(df.at[i, c]):
                    df.at[i, c] = -float(df.at[i, c])
        if gid in idx:
            for c, v in last.items():
                df.at[idx[gid], c] = v
            if _nan(df.at[idx[gid], 'market_first']) and last['market_last'] is not None and 'pinnacle_market' not in (r.get('flags') or []):
                df.at[idx[gid], 'market_first'] = last['market_last']     # first line we saw for a game logged before posting
        else:
            new.append({'game_id': gid, 'home': r['home'], 'away': r['away'], 'neutral': int(bool(r.get('neutral'))),
                        'first_logged': stamp, 'ours_first': last['ours_last'],
                        'market_first': None if 'pinnacle_market' in (r.get('flags') or []) else last['market_last'], **last})   # a Pinnacle stand-in is never the first book line
    if new:
        df = pd.concat([df, pd.DataFrame(new)], ignore_index=True)
    df.to_csv(path, index=False)


def movers(hist, teams, n=5):
    """
    Biggest rating changes among `teams`: today vs. the snapshot about MOVER_LOOKBACK_DAYS ago (or the
    oldest snapshot while history is shorter). Returns ([(team, change)], base date) or ([], None).
    """
    dates = sorted(hist['date'].unique()) if not hist.empty else []
    if len(dates) < 2:
        return [], None
    latest = dates[-1]
    cutoff = (datetime.strptime(latest, '%Y-%m-%d') - timedelta(days=MOVER_LOOKBACK_DAYS)).strftime('%Y-%m-%d')
    older = [d for d in dates[:-1] if d <= cutoff]
    base = older[-1] if older else dates[0]
    now = hist[hist['date'] == latest].set_index('team')['rating']
    then = hist[hist['date'] == base].set_index('team')['rating']
    chg = (now - then).dropna()
    chg = chg[chg.index.isin({str(t) for t in teams}) & (chg.abs() >= 0.1)]
    chg = chg.reindex(chg.abs().sort_values(ascending=False).index)
    return list(chg.head(n).items()), base


def delta_html(change):
    cls, arrow = ('up', '▲') if change > 0 else ('down', '▼')
    return f'<span class="delta {cls}">{arrow} {abs(change):.1f}</span>'


def movers_card(items, base, label_fn, tracking_since):
    """items from movers(); label_fn(team key) → (display name, logo class, sub-label)."""
    rows = [(*label_fn(t)[:2], delta_html(c), label_fn(t)[2]) for t, c in items]
    since = datetime.strptime(base, '%Y-%m-%d').strftime('%b %d').replace(' 0', ' ') if base else ''
    note = f'Rating change since {since}.' if base else ''
    empty = (f'Tracking started {tracking_since}; movers appear after the ratings first update.'
             if tracking_since else 'No rating changes yet.')
    return theme.summary_card('Biggest movers', rows, note, empty=empty)


def series(hist):
    """{team: [[date, rating], ...]} for the team pages."""
    if hist.empty:
        return {}
    dates = sorted(hist['date'].unique())
    cut = (datetime.strptime(dates[-1], '%Y-%m-%d') - timedelta(days=DAILY_DAYS)).strftime('%Y-%m-%d')
    older = [d for d in dates if d < cut]
    hist = hist[hist['date'].isin(set(older[::3]) | {d for d in dates if d >= cut})]
    return {t: g.sort_values('date')[['date', 'rating']].values.tolist() for t, g in hist.groupby('team')}


def tracking_since(hist):
    if hist.empty:
        return ''
    return datetime.strptime(hist['date'].min(), '%Y-%m-%d').strftime('%b %d').replace(' 0', ' ')


# ==========================================
# FRESHNESS STRIP
# ==========================================
def fetched(path):
    """('fetched Oct 28, 9:17 AM', ok) from a cache file's age; ok = False when older than STALE_HOURS or missing."""
    if not os.path.exists(path):
        return 'not available', False
    t = datetime.fromtimestamp(os.path.getmtime(path))
    age_h = (datetime.now() - t).total_seconds() / 3600
    return 'fetched ' + t.strftime('%b %d, %I:%M %p').replace(' 0', ' '), age_h < STALE_HOURS


def freshness_bar(items):
    """items: [(source, detail, ok)] or (source, detail, ok, warning text). Sources that aren't ok are amber."""
    chips = ''
    for src, detail, ok, *warn in items:
        note = '' if ok else f' · {warn[0] if warn else "stale"}'
        chips += f'<span class="fresh{"" if ok else " stale"}"><b>{theme.esc(src)}</b> {theme.esc(detail)}{theme.esc(note)}</span>'
    return f'<div class="freshbar"><span class="fk">Data</span>{chips}</div>'


def wire_freshness(wire_data):
    """Freshness chip for the Injury Wire: amber until the daily curated version replaces the automatic scan."""
    curated = wire_data['mode'] == 'curated'
    return ('Injury Wire', f"{'curated' if curated else 'auto scan'} {wire_data['as_of']}", curated, 'not reviewed yet')


# ==========================================
# LINE MOVEMENT + TAGS (game cards)
# ==========================================
def line_text(home, away, margin):
    """'Georgia −3.5' from a home margin (positive = home favored)."""
    if _nan(margin):
        return '—'
    m = theme.round_half(abs(margin))
    return 'PICK' if m < 0.25 else f'{home if margin >= 0 else away} −{theme.spread_num(m)}'


# Guards (from the Nov 5 accuracy audit). Lines that moved 2+ points after we first saw them were where our misses
# concentrated (news the ratings can't see: injuries, QB changes), and in college mismatches of 20+ points the
# market has beaten linear ratings. Flagged games keep their cards but stay out of Best spots and Featured leans.
NEWS_MOVE = 2.5      # points of line movement since the open / first sighting that usually means news
LOPSIDED  = 20       # college lines this big (or bigger) are flagged as lopsided


def news_move(opened, current):
    """True when the line has moved NEWS_MOVE+ points since it opened (or was first seen)."""
    return not _nan(opened) and not _nan(current) and abs(current - opened) >= NEWS_MOVE


def lopsided(market, ours=None):
    """True for a college game priced (or, with no line yet, projected) at LOPSIDED+ points."""
    ref = market if not _nan(market) else ours
    return not _nan(ref) and abs(ref) >= LOPSIDED


def line_move(opened, current, ours, home, away, label='Opened'):
    """
    One line for a game card: where the posted line opened (or was first seen) and where it is now,
    and whether the move went toward our projected line. All values are home margins.
    A move of NEWS_MOVE+ points adds a warning: it usually means news the ratings don't know yet.
    """
    if _nan(opened) or _nan(current):
        return ''
    was, now = theme.esc(line_text(home, away, opened)), theme.esc(line_text(home, away, current))
    if abs(current - opened) < 0.5:
        return f'<div class="lmove">{theme.k("Line")}{label} {was} · no move</div>'
    verdict = ''
    if not _nan(ours) and (opened - ours) * (current - ours) < 0 and min(abs(opened - ours), abs(current - ours)) >= 0.25:
        verdict = ' · <span class="neg">moved past our number</span>'       # crossed it: not 'toward' (Dylan, 2026-12-11)
    elif not _nan(ours) and abs(abs(ours - current) - abs(ours - opened)) >= 0.25:
        toward = abs(ours - current) < abs(ours - opened)
        verdict = (f' · <span class="{"pos" if toward else "neg"}">'
                   f'{"toward" if toward else "away from"} our number</span>')
    news = ('<span class="newsflag">Big move: likely news (injury or lineup). Check the Injury Wire.</span>'
            if news_move(opened, current) else '')
    return f'<div class="lmove">{theme.k("Line")}{label} {was} → now <b>{now}</b>{verdict}{news}</div>'


AGREE_PTS = 2.0      # sources within this many points of each other → High confidence
SPLIT_PTS = 4.0      # more than this apart → Low confidence (in between → Medium)
CONFIDENCE = {'High': ('high', 'the rating sources agree on this line'),
              'Medium': ('med', 'the rating sources differ by a few points'),
              'Low': ('low', 'the rating sources disagree on this line')}


def confidence_level(home_vals, away_vals, hfa, lopsided_game=False, scale=1.0):
    """
    'High' / 'Medium' / 'Low' from how far apart the sources' own lines are; None with fewer than two sources.
    A lopsided college game is always 'Low': the market has beaten ratings in those.
    scale converts the point thresholds to another unit (NHL goals: 0.1).
    """
    if lopsided_game:
        return 'Low'
    lines = [home_vals[s] - away_vals[s] + hfa for s in home_vals
             if s in away_vals and not _nan(home_vals[s]) and not _nan(away_vals[s])]
    if len(lines) < 2:
        return None
    gap = max(lines) - min(lines)
    return 'High' if gap <= AGREE_PTS * scale else 'Medium' if gap <= SPLIT_PTS * scale else 'Low'


def rating_confidence(home_vals, away_vals, hfa, lopsided_game=False, scale=1.0):
    """
    How much to trust our projected line, judged only by how closely the rating sources agree: each source's
    own line (same scale and home field as the blend) is compared, and the spread between them sets
    High / Medium / Low. Says nothing about injuries, news or weather.
    home_vals / away_vals: {source label: rescaled rating}. Needs at least two sources rating both teams.
    """
    level = confidence_level(home_vals, away_vals, hfa, lopsided_game, scale)
    if not level:
        return ''
    cls, why = CONFIDENCE[level]
    if lopsided_game:
        why = (f'lopsided game ({LOPSIDED}+ points): in mismatches like this the market has been more accurate than '
               f'power ratings')
    return f'<div class="lmove">{theme.k("Confidence")}<span class="conf {cls}">{level}</span> {why}</div>'


def tag(label, cls, tip):
    return f'<span class="gtag {cls}" title="{theme.esc(tip)}">{theme.esc(label)}</span>'


# ==========================================
# TEAM PAGES
# ==========================================
def ats_result(team_margin, team_line):
    """'W' / 'L' / 'P' against the spread. team_line in betting convention (−3.5 = favored by 3.5)."""
    if _nan(team_margin) or _nan(team_line):
        return ''
    x = team_margin + team_line
    return 'P' if abs(x) < 1e-9 else 'W' if x > 0 else 'L'


def log_row(date, opp, where, pts, opp_pts, team_line):
    """One game-log entry. where: 'vs' (home), '@' (away), 'n' (neutral)."""
    res = 'W' if pts > opp_pts else 'L' if pts < opp_pts else 'T'
    line = '' if _nan(team_line) else ('PK' if abs(team_line) < 0.25 else
                                         f'{"+" if team_line > 0 else "−"}{theme.spread_num(abs(team_line))}')
    return {'d': str(date)[:10], 'opp': str(opp), 'w': where, 'r': f'{res} {int(pts)}-{int(opp_pts)}',
            'line': line, 'ats': ats_result(pts - opp_pts, team_line)}


def team_entry(name, sub, logo, rating, sd, rank, record, value, metrics, hist, log):
    """
    One team's page data. value = composite W − xW (for the Trade Signal pill, pre-rendered);
    metrics = [(label, value)] value-metric rows; hist = [[date, rating]]; log = [log_row(...)].
    """
    rec = {'W': 0, 'L': 0, 'P': 0}
    for g in log:
        if g['ats']:
            rec[g['ats']] += 1
    return {'name': name, 'sub': sub or '', 'logo': logo or '', 'chip': theme.rating_chip(rating, sd),
            'rank': '' if _nan(rank) else int(rank), 'record': record or '', 'signal': value or '',
            'metrics': [[k, None if _nan(v) else round(float(v), 2)] for k, v in metrics],
            'hist': hist or [], 'log': log,
            'ats': f"{rec['W']}-{rec['L']}" + (f"-{rec['P']}" if rec['P'] else '') if sum(rec.values()) else ''}


def team_modal(data):
    """Embedded team data + the pop-up shell; dashboard_theme's script opens it on any [data-team] click."""
    blob = json.dumps(data, separators=(',', ':'), ensure_ascii=False).replace('</', '<\\/')
    return (f'<script type="application/json" id="team-data">{blob}</script>'
            '<dialog id="team-modal" class="tmodal" aria-labelledby="tm-name">'
            '<button type="button" class="tclose" aria-label="Close">×</button><div class="tbody"></div></dialog>')


# ==========================================
# BEST SPOTS (home page feed)
# ==========================================
_FIRST_TOTAL = {}


def first_total(key, gid, total):
    """The first total we saw for a game (totals_first_{key}.json, committed by the build like line history)."""
    if gid is None:
        return None
    if key not in _FIRST_TOTAL:
        try:
            _FIRST_TOTAL[key] = json.load(open(f'totals_first_{key}.json'))
        except (OSError, ValueError):
            _FIRST_TOTAL[key] = {}
    d = _FIRST_TOTAL[key]
    if str(gid) not in d and total is not None and total == total:
        d[str(gid)] = float(total)
    return d.get(str(gid))


def save_first_totals(key):
    if key in _FIRST_TOTAL:
        with open(f'totals_first_{key}.json', 'w') as f:
            json.dump(_FIRST_TOTAL[key], f)


def spot(sport, page, kick, away, home, ours, market, tags=(), signals=(), opened=None, lopsided_game=False, tbd=False,
         key=None, total=(None, None), gid=None, ctx=None, systems=(), open_src=None, feat=None, hold=None):
    """
    One upcoming game for the home page. open_src: where `opened` came from ('cfbd' = the data provider's real opening
    line; None = the first line our hourly log saw). ours / market = home margins; tags = [(label, team the tag favors)];
    signals = [(team, 'BUY'|'SELL')]. opened / lopsided_game set the guard flags ('news', 'lopsided').
    tbd = only the date is set (kick is midnight ET); the game counts as upcoming through the end of that day.
    Returns None for games already started or without a kickoff time.
    """
    if kick is None or (isinstance(kick, float) and kick != kick) or pd.isna(kick):
        return None
    ts = pd.Timestamp(kick)
    ts = ts.tz_localize('America/New_York') if ts.tzinfo is None else ts.tz_convert('America/New_York')
    last = ts + pd.Timedelta(hours=23, minutes=59) if tbd else ts
    if last < pd.Timestamp.now(tz='America/New_York') or ts > pd.Timestamp.now(tz='America/New_York') + pd.Timedelta(days=SPOT_DAYS):
        return None
    edge = None if _nan(ours) or _nan(market) else theme.round_half(ours) - market
    return {'sport': sport, 'page': page + (f'~g-{gid}' if gid is not None else ''), 'kick': ts.isoformat(), 'tbd': bool(tbd), 'away': away, 'home': home,
            'ours': line_text(home, away, theme.round_half(ours)) if not _nan(ours) else '—',
            'market': line_text(home, away, market) if not _nan(market) else '—',
            'edge': None if edge is None else round(abs(edge), 1),
            'edge_side': None if edge is None or abs(edge) < theme.EDGE_MIN else (home if edge > 0 else away),
            'tags': [list(t) for t in tags], 'signals': [list(s) for s in signals if s[1]],
            'flags': (['news'] if news_move(opened, market) else []) + (['lopsided'] if lopsided_game else [])
                     + (['hold'] if hold else []),
            'hold': hold,      # gap_research.lean_hold: QB change or a gap the news explains -> never on Best spots
            # key = valuation's sport code: lines that clear −110 at a fair number built from a PROVEN slice, and the
            # line-move watch. ctx: phase / conference-game / Power 4 flags for slice membership.
            'priced': [] if not key or lopsided_game else _val().proven_lines(
                key, ours, market, home, away, *total, ctx={'phase': _val().phase(key, ts), **(ctx or {})}),
            'watch': None if not key or lopsided_game else _val().watch(key, ours, market),
            'open_spread': line_text(home, away, opened) if not _nan(opened) else None,
            'open_num': None if _nan(opened) else float(opened), 'open_src': open_src or 'first seen',
            'open_total': first_total(key, gid, total[1]) if key else None,
            'systems': list(systems or []), 'gid': None if gid is None else str(gid),
            'market_num': None if _nan(market) else float(market),
            # numbers behind the texts above, for the private Top Plays ranking (top_plays.py)
            'ours_num': None if _nan(ours) else round(float(ours), 2),
            'total_ours': None if _nan(total[0]) else round(float(total[0]), 2), 'total_mkt': None if _nan(total[1]) else float(total[1]),
            # featured-game signals (build_site.featured_games): {'key': sport, 'home_key', 'away_key', 'marquee',
            # 'tv', 'held'}: teams keyed as in the Research Assistant notes
            'feat': feat or {}}


NATIONAL_TV = ('ESPN', 'ESPN2', 'ABC', 'CBS', 'FOX', 'FS1', 'NBC', 'TNT', 'TBS', 'truTV', 'NBA TV', 'Peacock', 'Prime Video',
               'Amazon', 'NFL Network', 'ESPN+', 'Big Ten Network', 'BTN', 'SEC Network', 'ACC Network', 'CBSSN', 'NBCSN')


def national_tv(comp):
    """The national broadcast names ESPN lists for a game (featured-game signal), or ''."""
    names = []
    for b in comp.get('broadcasts') or []:
        if (b.get('market') or 'national') == 'national':
            names += [n for n in b.get('names') or [] if n]
    return ', '.join(dict.fromkeys(names))


def _val():
    import valuation
    return valuation


def write_spots(sport, spots):
    import featured
    for s in spots:          # the sport's Featured-tab preview rides along for the home page (build_site.featured_games)
        if s and s.get('gid') in featured.PREVIEWS:
            s.setdefault('feat', {})['preview'] = featured.PREVIEWS[s['gid']]
    with open(f'spots_{sport}.json', 'w', encoding='utf-8') as f:
        json.dump([s for s in spots if s], f, ensure_ascii=False, indent=1)
    save_first_totals(sport.lower())


def write_home_featured(sport, games):
    """
    NBA / NHL Game of the Day for the home page's Featured games (build_site.featured_games). Kept out of spots_{sport}.json
    so it can never reach Best spots. games: [{gid, kick, away, home (names), away_key, home_key, ours, market (texts), market_num}]
    """
    import featured
    out = []
    for g in games:
        kick = pd.Timestamp(g['kick'])
        kick = kick.tz_localize('America/New_York') if kick.tzinfo is None else kick
        out.append({'sport': sport.upper(), 'page': f'{sport}.html#games~g-{g["gid"]}', 'kick': kick.isoformat(), 'away': g['away'], 'home': g['home'],
                    'ours': g['ours'], 'market': g['market'], 'gid': str(g['gid']),
                    'market_num': None if _nan(g['market_num']) else float(g['market_num']),
                    'feat': {'key': sport, 'away_key': g['away_key'], 'home_key': g['home_key'], 'marquee': 'Game of the Day',
                             'preview': featured.PREVIEWS.get(str(g['gid']))}})
    with open(f'spots_home_{sport}.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


NO_EDGE = 'At standard −110 prices, our numbers show no value on either side or the total right now.'
LOPSIDED_NOTE = 'Not priced: in lopsided games the market has been more accurate than ratings.'
HOME_LABELS = ('Home court', 'Home field', 'Home ice')


def why_row(parts, ours, market, home, away, name=lambda t: t, unit='', digits=1, lead='', note=''):
    """
    'Our pricing' block for a game card: any notable spread / total lines (lead, from valuation.card_row and
    totals.card_row; empty unless they clear −110 or the total gap is big), then how our line is built: parts =
    [(label, points to the home side)], the first being the rating gap; they add up to `ours` (home margin).
    note: shown in place of the price lines when there are none (NO_EDGE, LOPSIDED_NOTE), so every upcoming game's
    block has the same two parts: the price, then 'Built from' (Dylan, 2026-11-23: cards looked inconsistent).
    """
    if not lead and note:
        lead = f'<span class="hint">{theme.esc(note)}</span>'
    if _nan(ours):
        return f'<div class="lmove pricing">{theme.k("Our pricing")}{lead}</div>' if lead else ''
    bits = []
    for lab, v in parts:
        if lab in HOME_LABELS and v is not None and not _nan(v) and abs(v) < 0.5 / 10 ** digits:
            bits.append('Neutral site')
            continue
        if v is None or _nan(v) or abs(v) < 0.5 / 10 ** digits:
            continue
        team = name(home) if v > 0 else name(away)
        bits.append(f'{theme.esc(lab)}: <b>{theme.esc(team)} by {abs(v):.{digits}f}</b>')   # not '+0.5' (reads as the underdog)
    if not bits and not lead:
        return ''
    built = f'<span class="pline">Built from: {" · ".join(bits)}</span>' if bits else ''
    chart = why_chart(parts, ours, market, name(home), name(away), digits)
    return f'<div class="lmove pricing">{theme.k("Our pricing")}{lead}{built}{chart}</div>'


def why_chart(parts, ours, market, home_name, away_name, digits=1):
    """
    Our line next to the market on a number line (Dylan, 2026-11-24, option C): away team favored to the left, home
    team to the right, 'even' in the middle; the market is a hollow dot (labelled below), our line a filled dot
    (labelled above), the gap between them shaded. The parts stay in the 'Built from' text above it. Inline SVG using
    the page's colour variables, so it follows light / dark mode. parts is unused here (kept for the call signature).
    """
    if ours is None or _nan(ours) or market is None or _nan(market):
        return ''
    ours, mk = float(ours), float(market)
    if digits == 1:                # same half-point line as the numbers at the top of the card ('gap 4.6' under 'Gap 4.5', 2026-12-28)
        ours = theme.round_half(ours)
    unit = 0.5 / 10 ** digits
    span = max(abs(ours), abs(mk), 20 * unit) * 1.25
    W, P = 340, 14
    x = lambda v: P + (W - 2 * P) * (v + span) / (2 * span)
    fmt = lambda v: ('even' if abs(v) < unit else
                     f'{home_name if v > 0 else away_name} \u2212{abs(v):.{digits}f}'.replace('.0', '') if digits == 1 and float(abs(v)).is_integer()
                     else f'{home_name if v > 0 else away_name} \u2212{abs(v):.{digits}f}')
    xo, xm, x0 = x(ours), x(mk), x(0)
    lo, hi = min(xo, xm), max(xo, xm)
    gap = abs(ours - mk)
    H, ya = 56, 24
    e = theme.esc
    out = [f'<svg class="whychart" viewBox="0 0 {W} {H}" width="100%" role="img" '
           f'aria-label="Our line {e(fmt(ours))} next to the market {e(fmt(mk))}">',
           f'<line x1="{P}" y1="{ya}" x2="{W - P}" y2="{ya}" class="wz"/>',
           f'<line x1="{x0:.1f}" y1="{ya - 5}" x2="{x0:.1f}" y2="{ya + 5}" class="wz"/>']
    if gap >= unit:
        out.append(f'<rect x="{lo:.1f}" y="{ya - 4}" width="{hi - lo:.1f}" height="8" class="wg"/>')
    anchor = lambda xv: 'start' if xv < 70 else 'end' if xv > W - 70 else 'middle'
    out += [f'<circle cx="{xm:.1f}" cy="{ya}" r="5.5" class="wmk"/>',
            f'<circle cx="{xo:.1f}" cy="{ya}" r="5.5" class="wo"/>',
            f'<text x="{xo:.1f}" y="{ya - 10}" class="wl wol" text-anchor="{anchor(xo)}">ours {e(fmt(ours))}</text>',
            f'<text x="{xm:.1f}" y="{ya + 19}" class="wl" text-anchor="{anchor(xm)}">market {e(fmt(mk))}</text>']
    # which end is which: team names under the axis ends, unless the market label sits there
    if xm > P + 90:
        out.append(f'<text x="{P}" y="{ya + 19}" class="wl" opacity=".75">← {e(away_name)}</text>')
    if xm < W - P - 90:
        out.append(f'<text x="{W - P}" y="{ya + 19}" class="wl" text-anchor="end" opacity=".75">{e(home_name)} →</text>')
    if gap >= unit and hi - lo > 60:
        out.append(f'<text x="{(lo + hi) / 2:.1f}" y="{ya + 32}" class="wl" text-anchor="middle">gap '
                   f'{gap:.{digits}f}</text>')
    out.append('</svg>')
    return ''.join(out)
