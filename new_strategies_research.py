"""
new_strategies_research.py (research, 2026-12-06; internal, nothing here feeds the site)
Dylan's request: look for new strategies, NBA and NHL first, then CBB, NFL, CFB (luck that should even out, things the
public may overrate, schedule spots, totals), without repeating anything in pro_systems_research.py, system_test.py,
prior_game_systems.py, stat_matchup_test.py, nfl_systems_research.py or nhl_system_test.py.

PRE-REGISTERED: every rule below was written and committed before any result was seen (only --dry, which prints
bet counts and no results, was run first). Each idea has ONE direction. Only games before the one being bet count.
Regular season only unless the rule says playoffs / bowls. If both teams qualify, no bet.

DATA (local files only, no fetches except the free nflverse games file)
  NBA  closing spreads, totals and moneylines 2020-23, 2026, 2027 to Nov 19 (ESPN; none exist for 2024 and 2025). ~5,800 games
  NHL  real two-way closing moneylines only for half of 2020, 2026, 2027 to Nov 19: ~1,900 games. The 'invalid' 2020-24
       pairs (implied ~82%) are Unibet's THREE-WAY 60-minute prices. They can't be settled here (no overtime flag), so
       they are only a SCREEN: turned into a two-way chance (regulation chance + half the tie chance at a 5.5% margin,
       one slope fitted to results so favorites and dogs are fair), then priced with DraftKings' usual 4.3% margin.
       An NHL side can only PASS on real prices. Totals are real prices, full game, 2020-24, 2026-27: ~6,900 games.
  CBB  closing spreads 2022-27; openers and totals 2025-27.   NFL  openers, closes, totals (close) 2006-26.
  CFB  closing spreads and totals 2016-26, openers 2021-26.   (NBA/NHL/CBB seasons are named by the year they end)
BENCH  the close everywhere; NFL, CFB, CBB sides also vs the opener. Each idea x bench counts as a test.
HALVES (discovery / holdout)  NBA, NHL: before / after 2022-09-01.  NFL 2006-15 / 2016-26.  CFB close 2016-20 / 2021-26,
  opener and the AP-rank ideas (A6, C4, C5; ranks start 2021) 2021-22 / 2023-26.  CBB close 2022-24 / 2025-27, opener and totals before / from 2026-01-01.
  'Top quarter' cutoffs are set on the discovery half only.
BAR (Dylan's strict bar)  300+ decided bets; both halves above break-even (52.38%, teaser legs 72.38%, moneylines and NHL
  totals: return > 0 at the posted price); 95% low end >= 51% (teaser legs: >= 72.38%; returns: > 0); z above the luck
  bar for EVERY test in this round (criteria_audit.luck_bar); last 5 seasons with lines above break-even.
  CLOSE = 100+ bets, both halves above break-even, z >= 1.64, but something else missing. Everything else FAILED.

IDEAS ('luck' = win% minus the win% its points scored and allowed imply)
every sport
  A1  back the team with the unluckier record, top-quarter gap (10+ games each; football 4+)
  A2  fade a win streak: NBA 6+, NHL 5+, CBB 8+, NFL 4+, CFB 5+
  A3  back a losing streak: NBA 6+, NHL 5+, NFL 4+, CFB 4+                      (CBB done before, B22)
  A4  fade big names when favored: NBA LAL GS BOS NY; NHL TOR MTL NYR BOS CHI PIT; CBB Duke, North Carolina, Kansas,
      Kentucky; NFL DAL GB PIT KC; CFB Alabama, Ohio State, Notre Dame, Michigan, Texas, USC
  A5  revenge: back a team that lost the last meeting this season by NBA 15+, NHL 3+, CBB 10+, NFL 10+; CFB last
      season's meeting by 21+
  A6  hype: fade last season's 6 best records in a team's first 15 games (NBA, NHL); NFL 8 best, weeks 1-4;
      CBB / CFB fade a preseason AP top-25 team favored over one that isn't, first 5 games / weeks 1-4
  A7  back last season's 6 worst records in the first 15 games (NBA, NHL); NFL 8 worst, weeks 1-4; CFB last season's
      win% <= .25, weeks 1-4; CBB last season's win% <= .30, first 8 games
  A8  fade the first home game after a road trip: NBA / NHL 4+ games, CBB 3+
  A9  fade a team off a blowout win: NBA 25+, NHL 4+, CBB 30+                   (football done before)
NBA
  N1  back the team with the worse net 3P% over its LAST 5 games, top-quarter gap (N1 of pro_systems was season-long)
  N2  back the team whose opponents have shot better free throws this season, top-quarter gap
  N3  fade a team that hit 50%+ of 20+ threes last game        N4  back a team that hit 22% or less of 20+ threes
  N5  fade a team on its 4th+ straight road game               N6  fade a visitor to Denver or Utah that played yesterday
  N7  same two teams again within 4 days: back the loser of the first game
  N8  back teams under .300 in their last 12 games of the season ('tanking' priced too hard)
  N9  moneyline on underdogs of +400 or longer                 N10 moneyline on favorites of -400 or shorter
  N11 playoffs: back the team that lost the previous game of the series
  N12 under: both teams' last 5 games averaged 6+ over the total   N13 over: both averaged 6+ under
  N14 under: both teams' last 5 games had top-quarter combined 3P%  N15 over: both bottom-quarter
  N16 under: every playoff game                                 N17 under: both teams in their first 5 games
NHL
  H1  back the lower PDO over the LAST 10 games, top-quarter gap (season-long done before)
  H2  back the team with the worse net power-play % (own minus allowed) this season, top-quarter gap
  H3  fade a team off a shutout win                             H4  back a team that was shut out last game
  H5  back a team that lost despite 10+ more shots              H6  fade a team that won despite 10+ fewer shots
  H7  fade a hot goalie: tonight's starter at .935+ over his last 5 starts   H8  back a cold one: .880 or lower
  H9  fade a goalie who also started yesterday                  H10 fade a team on its 4th+ straight road game
  H11 playoffs: back the team that lost the previous game of the series
  H12 under: both teams' last 5 games averaged 7+ goals         H13 over: both averaged 5 or fewer
  H14 under: both teams' last-10 shooting % top quarter         H15 over: both bottom quarter
  H16 over: both starters hot (H7)     H17 under: every playoff game     H18 under: total 6.5 or higher
CBB
  B1  back the team with the worse net 3P% over its LAST 5 games, top-quarter gap (cousin of the proven season-long rule)
  B2  back an unranked favorite over a ranked team              B3  back an unranked home underdog vs a ranked team
  B4  back a preseason top-25 team that is unranked, January on
  B5  back underdogs on neutral courts from March 15            B6  under in those games
  B7  under: both teams' last 5 games averaged 6+ over the total    B8  over: both averaged 6+ under
  B9  under: both teams' last 5 games had top-quarter combined 3P%  B10 under: second or later meeting this season
NFL
  F1  back the team whose margins are furthest below what its EPA per play implies, top-quarter gap, 4+ games
  F2  back 0-2 teams in game 3         F3  fade 2-0 teams in game 3
  F4  weeks 1-4: back the team with the unluckier record LAST season, top-quarter gap     F5  back home underdogs of 7+
  F6  under: both teams' last 3 games averaged 5+ over the total    F7  over: both averaged 5+ under
  F8  under: second division meeting   F9  over: total 38 or lower   F10 under: every playoff game
CFB
  C1  back the team whose margins are furthest below what its success rates imply, top-quarter gap, 4+ games
  C2  back the team that has recovered the smaller share of its own fumbles, top-quarter gap, 4+ games, 6+ fumbles each
  C3  weeks 1-4: back the team with the unluckier record LAST season, top-quarter gap
  C4  back an unranked favorite over a ranked team              C5  back a preseason top-25 team now unranked, week 6 on
  C6  back bowl / playoff underdogs    C7  under in those games
  C8  under: both teams' last 3 games averaged 7+ over the total    C9  over: both averaged 7+ under
  C10 6-point teaser legs: underdogs of +1.5 to +3, total 48 or lower
  C11 6-point teaser legs: favorites of -7.5 to -9, total 48 or lower
NOT TESTED, no data here: national TV, ticket splits, NFL red-zone luck, NHL goals vs expected goals.

Run: python new_strategies_research.py [--dry] [nba nhl cbb nfl cfb]   -> research_log_new_strategies.csv
"""
import json
import sys

import numpy as np
import pandas as pd

C = 'research_cache'
BE, TBE = 110 / 210, 0.7238
DRY = '--dry' in sys.argv
ROWS = []


# ---------------- shared features: one row per team per game ----------------
def shared(L, k):
    L = L.sort_values(['team', 'season', 'day', 'gid']).reset_index(drop=True)
    by = L.groupby(['team', 'season'], sort=False)
    L['n'] = by.cumcount()
    L['left'] = by['gid'].transform('size') - L.n          # only used for NBA's last 12 (schedule known in advance)
    L['won'] = (L.margin > 0).astype(float)
    pf, pa = cum(by, 'pf'), cum(by, 'pa')
    L['wp'] = cum(by, 'won') / L.n.where(L.n > 0)
    L['luck'] = L.wp - pf ** k / (pf ** k + pa ** k)
    for c, v in (('ws', 1), ('ls', 0)):                    # current win / losing streak before the game
        run, prev = [], None
        for t, s, w in zip(L.team, L.season, L.won):
            if (t, s) != prev:
                r, prev = 0, (t, s)
            run.append(r)
            r = r + 1 if w == v else 0
        L[c] = run
    run, prev = [], None                                   # straight true road games before this one
    for t, s, v in zip(L.team, L.season, L.venue):
        if (t, s) != prev:
            r, prev = 0, (t, s)
        run.append(r)
        r = r + 1 if v == -1 else 0
    L['trip'] = run
    L['p_margin'] = by['margin'].shift()
    L['rest'] = (L.day - by['day'].shift()).dt.days
    L['tot_res'] = L.pf + L.pa - L.tot_c
    m = L.groupby(['team', 'opp', 'season'], sort=False)
    L['meet'] = m.cumcount()
    L['m_margin'], L['m_day'] = m['margin'].shift(), m['day'].shift()
    # last season: win%, rank of win%, final luck
    e = by.agg(w=('won', 'mean'), gp=('won', 'size'), f=('pf', 'sum'), a=('pa', 'sum')).reset_index()
    e['lk'] = e.w - e.f ** k / (e.f ** k + e.a ** k)
    e['best'] = e.groupby('season').w.rank(ascending=False, method='first')
    e['worst'] = e.groupby('season').w.rank(method='first')
    e['season'] += 1
    L = L.merge(e.rename(columns={'w': 'ly_w', 'lk': 'ly_luck', 'best': 'ly_best', 'worst': 'ly_worst'})
                [['team', 'season', 'ly_w', 'ly_luck', 'ly_best', 'ly_worst']], on=['team', 'season'], how='left')
    return L


def cum(by, c):
    return by[c].transform(lambda s: s.shift().cumsum())


def last(by, c, w, how='mean'):
    return by[c].transform(lambda s: getattr(s.shift().rolling(w), how)())


def opp(L, c):
    """The opponent's value of c in the same game."""
    s = L.set_index(['gid', 'team'])[c]
    return s.reindex(pd.MultiIndex.from_arrays([L.gid, L.opp])).to_numpy()


def lower(L, c, ok, early):
    """Flag the team with the LOWER c when the gap is in the top quarter (cutoff from the discovery half)."""
    gap = L[c] - opp(L, c)
    ok = ok & gap.notna()
    q = gap[ok & early].abs().quantile(0.75)
    return ok & (gap <= -q)


def both(L, mask):
    m = pd.Series(np.asarray(mask, bool), index=L.index)
    return m & (m.groupby(L.gid).transform('sum') == 2)


# ---------------- scoring ----------------
def rec(sport, idea, bench, kind, x, split, note=''):
    """x: DataFrame with v (1/0 cover, or return per unit), day, season."""
    x = x.dropna(subset=['v'])
    n = len(x)
    row = {'sport': sport, 'idea': idea, 'bench': bench, 'kind': kind, 'n': n, 'note': note}
    if DRY or n < 30:
        ROWS.append(row)
        return
    v, early = x.v.to_numpy(float), (x.day < split).to_numpy()
    r = v.mean()
    be = {'ats': BE, 'tease': TBE, 'ret': 0.0}[kind]
    if kind == 'ret':
        z = r / (v.std(ddof=1) / np.sqrt(n))
        lo, need = r - 1.96 * v.std(ddof=1) / np.sqrt(n), 0.0
    else:
        base = 0.5 if kind == 'ats' else TBE
        z = (r - base) / np.sqrt(base * (1 - base) / n)
        lo, need = r - 1.96 * np.sqrt(r * (1 - r) / n), 0.51 if kind == 'ats' else TBE
    a = v[early].mean() if early.any() else np.nan
    b = v[~early].mean() if (~early).any() else np.nan
    r5 = x.v[x.season.isin(sorted(x.season.unique())[-5:])].mean()
    halves = a > be and b > be
    row.update(rate=r, lo=lo, z=z, half1=a, n1=int(early.sum()), half2=b, n2=int((~early).sum()), recent5=r5,
               halves=halves, rules=n >= 300 and halves and lo >= need and r5 > be and note != 'screen')
    ROWS.append(row)


def side(L, sport, idea, mask, splits, fade=False):
    """Spread bet on (or against) the flagged team vs each bench."""
    d = L[np.asarray(mask, bool)]
    d = d[~d.gid.duplicated(keep=False)]
    for bench, split in splits.items():
        m = d.margin - d['line_' + bench[0]]
        v = ((m < 0) if fade else (m > 0)).astype(float).where(m.notna() & (m != 0))
        rec(sport, idea, bench, 'ats', d.assign(v=v), split)


def total(L, sport, idea, mask, pick, split, priced=False):
    d = L[np.asarray(mask, bool)].drop_duplicates('gid')
    t = d.pf + d.pa - d.tot_c
    v = ((t > 0) if pick == 'over' else (t < 0)).astype(float).where(t.notna() & (t != 0))
    if priced:
        o = d.over_odds if pick == 'over' else d.under_odds
        v = ret(v, o)
    rec(sport, idea, 'close', 'ret' if priced else 'ats', d.assign(v=v), split)


def ret(won, odds):
    pay = np.where(odds > 0, odds / 100, 100 / np.abs(odds))
    return pd.Series(np.where(won.isna() | odds.isna(), np.nan, np.where(won == 1, pay, -1.0)), index=won.index)


def ml(L, sport, idea, mask, split, fade=False, screen=True):
    """Moneyline: real two-way prices; NHL also gets the three-way screen (never counts as a pass)."""
    d = L[np.asarray(mask, bool)]
    d = d[~d.gid.duplicated(keep=False)]
    won = (1 - d.won) if fade else d.won
    rec(sport, idea, 'close', 'ret', d.assign(v=ret(won, d.oml if fade else d.ml)), split)
    if screen:
        p = (1 - d.syn) if fade else d.syn
        v = won / (p * 1.043) - 1
        rec(sport, idea, 'screen', 'ret', d.assign(v=v), split, 'screen')


# ---------------- NBA / NHL ----------------
IMP = lambda o: np.where(o < 0, -o / (-o + 100), 100 / (o + 100))  # noqa: E731


def pro(sport, cols):
    g = pd.read_csv(f'{C}/pro/{sport}_games.csv', dtype={'gid': str})
    g = g[g.stype.isin([2, 3]) & g.hs.notna() & g['as'].notna() & (g.hs != g['as'])].drop_duplicates('gid').copy()
    g['day'] = pd.to_datetime(pd.to_datetime(g.start, utc=True).dt.tz_convert('America/New_York').dt.date)
    s = pd.Series(IMP(g.ml_home) + IMP(g.ml_away), index=g.index)
    g['syn'] = np.nan
    if sport == 'nhl':
        w3 = s.between(0.74, 0.92)
        p = (IMP(g.ml_home) + (1.055 - s) / 2) / 1.055
        x = np.log(p / (1 - p))
        y = (g.hs > g['as']).astype(float)
        a = b = 0.0                                        # y ~ logistic(a + b x): one calibration for all three-way games
        X = np.column_stack([np.ones(w3.sum()), x[w3]])
        w = np.array([0.0, 1.0])
        for _ in range(25):
            q = 1 / (1 + np.exp(-X @ w))
            w += np.linalg.solve((X * (q * (1 - q))[:, None]).T @ X, X.T @ (y[w3].to_numpy() - q))
        a, b = w
        g.loc[w3, 'syn'] = (1 / (1 + np.exp(-(a + b * x))))[w3]
    g.loc[~s.between(1.0, 1.12), ['ml_home', 'ml_away']] = np.nan
    ot = pd.Series(IMP(g.over_odds) + IMP(g.under_odds), index=g.index)
    g.loc[~ot.between(1.0, 1.12), ['over_odds', 'under_odds']] = np.nan
    parts = []
    for me, op, sg in (('h', 'a', 1), ('a', 'h', -1)):
        hm = me == 'h'
        d = pd.DataFrame({'gid': g.gid, 'season': g.season, 'stype': g.stype, 'day': g.day,
                          'team': g.home if hm else g.away, 'opp': g.away if hm else g.home,
                          'venue': np.where(g.neutral.astype(str).str.lower().isin(['true', '1', '1.0']), 0, sg),
                          'pf': g.hs if hm else g['as'], 'pa': g['as'] if hm else g.hs,
                          'line_c': sg * g.spread_home if 'spread_home' in g else np.nan, 'tot_c': g.total,
                          'over_odds': g.over_odds, 'under_odds': g.under_odds,
                          'ml': g.ml_home if hm else g.ml_away, 'oml': g.ml_away if hm else g.ml_home,
                          'syn': g.syn if hm else 1 - g.syn})
        for c in cols:
            d[c], d['x_' + c] = g[f'{me}_{c}'], g[f'{op}_{c}']
        parts.append(d)
    L = pd.concat(parts)
    L['margin'] = L.pf - L.pa
    big = L[L.stype == 2].groupby(['season', 'team']).gid.size()
    big = big[big >= (8 if sport == 'nba' else 8)].reset_index()[['season', 'team']]      # drops All-Star teams
    L = L.merge(big, on=['season', 'team'])
    L = L[L.groupby('gid').gid.transform('size') == 2]
    return L


def zigzag(P):
    """Playoff rows where the team lost the previous game of the series."""
    P = P.sort_values(['team', 'season', 'day'])
    return P, P.groupby(['team', 'opp', 'season'])['margin'].shift() < 0


def nba():
    A = pro('nba', ['fg3m', 'fg3a', 'ftm', 'fta'])
    L = shared(A[A.stype == 2], 14)
    sp = {'close': pd.Timestamp('2022-09-01')}
    S = sp['close']
    E = L.day < S
    by = L.groupby(['team', 'season'], sort=False)
    ok = (L.n >= 10) & (opp(L, 'n') >= 10)
    L['net3_5'] = last(by, 'fg3m', 5, 'sum') / last(by, 'fg3a', 5, 'sum') - last(by, 'x_fg3m', 5, 'sum') / last(by, 'x_fg3a', 5, 'sum')
    L['noft'] = -cum(by, 'x_ftm') / cum(by, 'x_fta')
    L['g3'] = (L.fg3m + L.x_fg3m) / (L.fg3a + L.x_fg3a)
    L['g3_5'], L['tr5'] = last(by, 'g3', 5), last(by, 'tot_res', 5)
    p3, p3a = by['fg3m'].shift() / by['fg3a'].shift(), by['fg3a'].shift()
    q1, q3 = L.g3_5[ok & E].quantile([.25, .75])
    f = lambda *a, **k: side(L, 'nba', *a, splits=sp, **k)  # noqa: E731
    f('A1 unluckier record', lower(L, 'luck', ok, E))
    f('A2 fade 6+ win streak', L.ws >= 6, fade=True)
    f('A3 back 6+ losing streak', L.ls >= 6)
    f('A4 fade big names when favored', L.team.isin(['LAL', 'GS', 'BOS', 'NY']) & (L.line_c > 0), fade=True)
    f('A5 revenge for a 15+ loss', L.m_margin <= -15)
    f('A6 fade last season\'s top 6, first 15 games', (L.ly_best <= 6) & (L.n < 15), fade=True)
    f('A7 back last season\'s bottom 6, first 15 games', (L.ly_worst <= 6) & (L.n < 15))
    f('A8 fade first home game after 4+ road games', (L.venue == 1) & (L.trip >= 4), fade=True)
    f('A9 fade a team off a 25+ win', L.p_margin >= 25, fade=True)
    f('N1 worse last-5 net 3P%', lower(L, 'net3_5', ok, E))
    f('N2 unlucky on opponents\' free throws', lower(L, 'noft', ok, E))
    f('N3 fade 50%+ from three last game', (p3 >= .5) & (p3a >= 20), fade=True)
    f('N4 back 22% or less from three last game', (p3 <= .22) & (p3a >= 20))
    f('N5 fade 4th+ straight road game', (L.venue == -1) & (L.trip >= 3), fade=True)
    f('N6 fade visitor to DEN/UTAH on a back-to-back', (L.venue == -1) & L.opp.isin(['DEN', 'UTAH', 'UTA']) & (L.rest == 1), fade=True)
    f('N7 rematch within 4 days: back the loser', (L.m_margin < 0) & ((L.day - L.m_day).dt.days <= 4))
    full = L.season < 2027
    f('N8 back sub-.300 teams, last 12 games', full & (L.left <= 12) & (L.wp < .3))
    ml(L, 'nba', 'N9 moneyline dogs +400 or longer', L.ml >= 400, S, screen=False)
    ml(L, 'nba', 'N10 moneyline favorites -400 or shorter', L.ml <= -400, S, screen=False)
    P, z = zigzag(A[A.stype == 3])
    side(P, 'nba', 'N11 playoffs: back the last game\'s loser', z, sp)
    t = lambda *a: total(L, 'nba', *a, S)  # noqa: E731
    t('N12 under: both last 5 averaged 6+ over', both(L, L.tr5 >= 6), 'under')
    t('N13 over: both last 5 averaged 6+ under', both(L, L.tr5 <= -6), 'over')
    t('N14 under: both last-5 games hot from three', both(L, ok & (L.g3_5 >= q3)), 'under')
    t('N15 over: both last-5 games cold from three', both(L, ok & (L.g3_5 <= q1)), 'over')
    total(P, 'nba', 'N16 under: playoffs', P.gid.notna(), 'under', S)
    t('N17 under: both in first 5 games', both(L, L.n < 5), 'under')


def nhl():
    A = pro('nhl', ['shots', 'ppg', 'ppo', 'goalie', 'g_sa', 'g_ga'])
    L = shared(A[A.stype == 2], 2)
    S = pd.Timestamp('2022-09-01')
    E = L.day < S
    by = L.groupby(['team', 'season'], sort=False)
    ok = (L.n >= 10) & (opp(L, 'n') >= 10)
    r10 = lambda c: last(by, c, 10, 'sum')  # noqa: E731
    L['sh10'] = r10('pf') / r10('shots')
    L['pdo10'] = L.sh10 + 1 - r10('pa') / r10('x_shots')
    L['pp'] = cum(by, 'ppg') / cum(by, 'ppo') - cum(by, 'x_ppg') / cum(by, 'x_ppo')
    L['g5'] = last(by, 'tot_g', 5) if 'tot_g' in L else (L.pf + L.pa).groupby([L.team, L.season], sort=False).transform(lambda s: s.shift().rolling(5).mean())
    G = L[['gid', 'team', 'season', 'day', 'goalie', 'g_sa', 'g_ga']].dropna().sort_values(['goalie', 'season', 'day'])
    gb = G.groupby(['goalie', 'season'], sort=False)
    G['sv5'] = 1 - last(gb, 'g_ga', 5, 'sum') / last(gb, 'g_sa', 5, 'sum')
    G['grest'] = (G.day - gb['day'].shift()).dt.days
    L = L.merge(G[['gid', 'team', 'sv5', 'grest']], on=['gid', 'team'], how='left')
    by = L.groupby(['team', 'season'], sort=False)
    E, ok = L.day < S, (L.n >= 10) & (opp(L, 'n') >= 10)
    ps = by['shots'].shift() - by['x_shots'].shift()
    ppf, ppa = by['pf'].shift(), by['pa'].shift()
    q1, q3 = L.sh10[ok & E].quantile([.25, .75])
    f = lambda i, m, fade=False: ml(L, 'nhl', i, m, S, fade)  # noqa: E731
    fav = (L.ml < L.oml) | (L.syn > .5)
    f('A1 unluckier record', lower(L, 'luck', ok, E))
    f('A2 fade 5+ win streak', L.ws >= 5, True)
    f('A3 back 5+ losing streak', L.ls >= 5)
    f('A4 fade big names when favored', L.team.isin(['TOR', 'MTL', 'NYR', 'BOS', 'CHI', 'PIT']) & fav, True)
    f('A5 revenge for a 3+ goal loss', L.m_margin <= -3)
    f('A6 fade last season\'s top 6, first 15 games', (L.ly_best <= 6) & (L.n < 15), True)
    f('A7 back last season\'s bottom 6, first 15 games', (L.ly_worst <= 6) & (L.n < 15))
    f('A8 fade first home game after 4+ road games', (L.venue == 1) & (L.trip >= 4), True)
    f('A9 fade a team off a 4+ goal win', L.p_margin >= 4, True)
    f('H1 lower last-10 PDO', lower(L, 'pdo10', ok, E))
    f('H2 worse net power play', lower(L, 'pp', ok, E))
    f('H3 fade a team off a shutout win', ppa == 0, True)
    f('H4 back a team shut out last game', ppf == 0)
    f('H5 back: lost with 10+ more shots', (L.p_margin < 0) & (ps >= 10))
    f('H6 fade: won with 10+ fewer shots', (L.p_margin > 0) & (ps <= -10), True)
    f('H7 fade a hot goalie (.935+ last 5)', L.sv5 >= .935, True)
    f('H8 back a cold goalie (.880 or lower last 5)', L.sv5 <= .880)
    f('H9 fade a goalie who started yesterday', L.grest == 1, True)
    f('H10 fade 4th+ straight road game', (L.venue == -1) & (L.trip >= 3), True)
    P, z = zigzag(A[A.stype == 3].assign(won=lambda d: (d.margin > 0).astype(float)))
    ml(P, 'nhl', 'H11 playoffs: back the last game\'s loser', z, S)
    t = lambda *a: total(L, 'nhl', *a, S, priced=True)  # noqa: E731
    t('H12 under: both last 5 averaged 7+ goals', both(L, L.g5 >= 7), 'under')
    t('H13 over: both last 5 averaged 5 or fewer', both(L, L.g5 <= 5), 'over')
    t('H14 under: both last-10 shooting % hot', both(L, ok & (L.sh10 >= q3)), 'under')
    t('H15 over: both last-10 shooting % cold', both(L, ok & (L.sh10 <= q1)), 'over')
    t('H16 over: both goalies hot', both(L, L.sv5 >= .935), 'over')
    total(P, 'nhl', 'H17 under: playoffs', P.gid.notna(), 'under', S, priced=True)
    t('H18 under: total 6.5+', L.tot_c >= 6.5, 'under')


# ---------------- CBB / NFL / CFB ----------------
def ranks(g):
    """{(date, home, away): (home rank, away rank)} from system_test's AP lookups (poll in force before the game)."""
    return {(d, h, a): (x, y) for d, h, a, x, y in zip(g.date, g.home, g.away, g.hrank, g.arank)}


def put_ranks(L, rk):
    k1, k2 = list(zip(L.day, L.team, L.opp)), list(zip(L.day, L.opp, L.team))
    r = [rk.get(a) or (rk[b][::-1] if b in rk else (None, None)) for a, b in zip(k1, k2)]
    L['rk'] = pd.to_numeric(pd.Series([x[0] for x in r], index=L.index))
    L['ork'] = pd.to_numeric(pd.Series([x[1] for x in r], index=L.index))
    L['rk_known'] = [a in rk or b in rk for a, b in zip(k1, k2)]
    return L


def cbb():
    import prior_game_systems as pg
    import system_test as st
    L = pg.cbb_log().rename(columns={'pts_for': 'pf', 'pts_against': 'pa'})
    L['day'] = pd.to_datetime(L.date)
    b = pd.concat([pd.read_csv(f'{C}/cbbv_box2_{s}.csv') for s in range(2022, 2028)]).drop_duplicates(['game_id', 'team'])
    L = L.merge(b[['game_id', 'team', 'fg3m', 'fg3a', 'o_fg3m', 'o_fg3a']], left_on=['gid', 'team'], right_on=['game_id', 'team'], how='left')
    L = shared(L, 11.5)
    L = put_ranks(L, ranks(st.cbb_games()))
    pre = {}
    for s in range(2022, 2028):
        r = [x for x in json.load(open(f'{C}/cbb_rank_{s}.json')) if x['pollType'] == 'AP Top 25']
        d0 = min(x['pollDate'] for x in r)
        pre.update({(s, x['team']): 1 for x in r if x['pollDate'] == d0 and x.get('ranking')})
    L['pre'] = [(s, t) in pre for s, t in zip(L.season, L.team)]
    sp = {'close': pd.Timestamp('2024-07-01'), 'open': pd.Timestamp('2026-01-01')}
    E = L.day < sp['close']
    T = sp['open']
    by = L.groupby(['team', 'season'], sort=False)
    ok = (L.n >= 10) & (opp(L, 'n') >= 10)
    L['net3_5'] = last(by, 'fg3m', 5, 'sum') / last(by, 'fg3a', 5, 'sum') - last(by, 'o_fg3m', 5, 'sum') / last(by, 'o_fg3a', 5, 'sum')
    L['g3'] = (L.fg3m + L.o_fg3m) / (L.fg3a + L.o_fg3a)
    L['g3_5'], L['tr5'] = last(by, 'g3', 5), last(by, 'tot_res', 5)
    q3 = L.g3_5[ok & E].quantile(.75)
    mar = (L.day.dt.month.isin([3, 4])) & ((L.day.dt.month == 4) | (L.day.dt.day >= 15)) & (L.venue == 0)
    f = lambda *a, **k: side(L, 'cbb', *a, splits=sp, **k)  # noqa: E731
    f('A1 unluckier record', lower(L, 'luck', ok, E))
    f('A2 fade 8+ win streak', L.ws >= 8, fade=True)
    f('A4 fade blue bloods when favored', L.team.isin(['Duke', 'North Carolina', 'Kansas', 'Kentucky']) & (L.line_c > 0), fade=True)
    f('A5 revenge for a 10+ loss', L.m_margin <= -10)
    f('A6 fade preseason top-25 favorite, first 5 games', L.pre & ~opp(L, 'pre').astype(bool) & (L.line_c > 0) & (L.n < 5), fade=True)
    f('A7 back last season\'s .300-or-worse, first 8 games', (L.ly_w <= .3) & (L.n < 8))
    f('A8 fade first home game after 3+ road games', (L.venue == 1) & (L.trip >= 3), fade=True)
    f('A9 fade a team off a 30+ win', L.p_margin >= 30, fade=True)
    f('B1 worse last-5 net 3P%', lower(L, 'net3_5', ok, E))
    f('B2 unranked favorite over a ranked team', L.rk_known & L.rk.isna() & L.ork.notna() & (L.line_c > 0))
    f('B3 unranked home dog vs a ranked team', L.rk_known & L.rk.isna() & L.ork.notna() & (L.line_c < 0) & (L.venue == 1))
    f('B4 preseason top 25 now unranked, January on', L.rk_known & L.pre & L.rk.isna() & L.day.dt.month.between(1, 4))
    f('B5 neutral-court dogs from March 15', mar & (L.line_c < 0))
    t = lambda *a: total(L, 'cbb', *a, T)  # noqa: E731
    t('B6 under: neutral courts from March 15', mar, 'under')
    t('B7 under: both last 5 averaged 6+ over', both(L, L.tr5 >= 6), 'under')
    t('B8 over: both last 5 averaged 6+ under', both(L, L.tr5 <= -6), 'over')
    t('B9 under: both last-5 games hot from three', both(L, ok & (L.g3_5 >= q3)), 'under')
    t('B10 under: second or later meeting', L.meet >= 1, 'under')


def implied_gap(L, by, x, E):
    """Average margin minus the margin its efficiency edge x implies (line fitted on discovery-half single games)."""
    m = E & x.notna()
    b = np.polyfit(x[m], L.margin[m], 1)
    L['resid'] = L.margin - np.polyval(b, x)
    return L.groupby(['team', 'season'], sort=False)['resid'].transform(lambda s: s.shift().expanding().mean())


def nfl():
    import nfl_model_v2_test as m
    import nfl_systems_research as ns
    G = m.games()
    L = ns.long_table(G, m.team_games())
    g = G.set_index('game_id')
    L['gid'], L['day'] = L.game_id, L.date
    L['pf'] = np.where(L.is_home, L.gid.map(g.home_score), L.gid.map(g.away_score))
    L['pa'] = np.where(L.is_home, L.gid.map(g.away_score), L.gid.map(g.home_score))
    L['venue'] = np.where(L.neutral, 0, np.where(L.is_home, 1, -1))
    L['line_c'], L['line_o'], L['tot_c'] = L.close, L.open, L.gid.map(g.total_line)
    post = L[L.post].copy()
    L = shared(L[~L.post].drop(columns=['close', 'open']), 2.37)
    S = pd.Timestamp('2016-07-01')
    sp = {'close': S, 'open': S}
    E = L.day < S
    by = L.groupby(['team', 'season'], sort=False)
    ok = (L.n >= 4) & (opp(L, 'n') >= 4)
    L['gap'] = implied_gap(L, by, L.epa - L.a_epa, E)
    L['tr3'] = last(by, 'tot_res', 3)
    f = lambda *a, **k: side(L, 'nfl', *a, splits=sp, **k)  # noqa: E731
    f('A1 unluckier record', lower(L, 'luck', ok, E))
    f('A2 fade 4+ win streak', L.ws >= 4, fade=True)
    f('A3 back 4+ losing streak', L.ls >= 4)
    f('A4 fade big names when favored', L.team.isin(['DAL', 'GB', 'PIT', 'KC']) & (L.line_c > 0), fade=True)
    f('A5 revenge for a 10+ loss', L.m_margin <= -10)
    f('A6 fade last season\'s top 8, weeks 1-4', (L.ly_best <= 8) & (L.week <= 4), fade=True)
    f('A7 back last season\'s bottom 8, weeks 1-4', (L.ly_worst <= 8) & (L.week <= 4))
    f('F1 margins below what EPA implies', lower(L, 'gap', ok, E))
    f('F2 back 0-2 teams', (L.n == 2) & (L.ls == 2))
    f('F3 fade 2-0 teams', (L.n == 2) & (L.ws == 2), fade=True)
    f('F4 unluckier record last season, weeks 1-4', lower(L, 'ly_luck', L.week <= 4, E))
    f('F5 home underdogs of 7+', (L.venue == 1) & (L.line_c <= -7))
    t = lambda *a: total(L, 'nfl', *a, S)  # noqa: E731
    t('F6 under: both last 3 averaged 5+ over', both(L, L.tr3 >= 5), 'under')
    t('F7 over: both last 3 averaged 5+ under', both(L, L.tr3 <= -5), 'over')
    t('F8 under: second division meeting', L['div'] & (L.meet >= 1), 'under')
    t('F9 over: total 38 or lower', L.tot_c <= 38, 'over')
    total(post, 'nfl', 'F10 under: playoffs', post.gid.notna(), 'under', S)


def cfb():
    import prior_game_systems as pg
    import system_test as st
    L = pg.cfb_log().rename(columns={'pts_for': 'pf', 'pts_against': 'pa'}).drop_duplicates(['gid', 'team'])
    wk, fum = {}, {}
    for y in range(2016, 2027):
        wk.update({x['id']: (x['week'], x.get('seasonType')) for x in json.load(open(f'{C}/cfbm_{y}.json'))['games']})
        for x in json.load(open(f'{C}/cfbm_box_{y}.json')):
            fum[(x['game_id'], x['team'])] = (pg._num(x.get('totalFumbles')), pg._num(x.get('fumblesLost')))
    L['day'] = pd.to_datetime(L.date)
    L['week'] = [wk.get(i, (np.nan, None))[0] for i in L.gid]
    # bowls / playoff: from December 14 on, neutral or not (conference title games are the first weekend of December)
    L['bowl'] = ((L.day.dt.month == 12) & (L.day.dt.day >= 14)) | (L.day.dt.month == 1)
    L.loc[L.season == 2020, 'bowl'] = ((L.day.dt.month == 12) & (L.day.dt.day >= 21)) | (L.day.dt.month == 1)
    L['fum'] = [fum.get(k, (np.nan, np.nan))[0] for k in zip(L.gid, L.team)]
    L['fl'] = [fum.get(k, (np.nan, np.nan))[1] for k in zip(L.gid, L.team)]
    L = shared(L, 2.37)
    L = put_ranks(L, ranks(st.cfb_games()))
    pre = {(s, t) for (s, w, t) in st._ranks_cfb(range(2021, 2027)) if w == 1}
    L['pre'] = [(s, t) in pre for s, t in zip(L.season, L.team)]
    reg = ~L.bowl
    sp = {'close': pd.Timestamp('2021-07-01'), 'open': pd.Timestamp('2023-07-01')}
    S = sp['close']
    E = L.day < S
    by = L.groupby(['team', 'season'], sort=False)
    ok = reg & (L.n >= 4) & (opp(L, 'n') >= 4)
    L['gap'] = implied_gap(L, by, L.sr - L.sr_opp, E)
    L['cf'], cl = cum(by, 'fum'), cum(by, 'fl')
    L['recov'] = 1 - cl / L.cf.where(L.cf > 0)
    L['tr3'] = last(by, 'tot_res', 3)
    m = L[['season', 'team', 'opp', 'margin']].drop_duplicates(['season', 'team', 'opp'])
    L = L.merge(m.assign(season=m.season + 1).rename(columns={'margin': 'ly_meet'}), on=['season', 'team', 'opp'], how='left')
    early = reg & (L.week <= 4)
    f = lambda *a, **k: side(L, 'cfb', *a, splits=sp, **k)  # noqa: E731
    fr = lambda *a, **k: side(L, 'cfb', *a, splits={'close': sp['open'], 'open': sp['open']}, **k)  # noqa: E731
    f('A1 unluckier record', lower(L, 'luck', ok, E))
    f('A2 fade 5+ win streak', reg & (L.ws >= 5), fade=True)
    f('A3 back 4+ losing streak', reg & (L.ls >= 4))
    f('A4 fade big names when favored', reg & L.team.isin(['Alabama', 'Ohio State', 'Notre Dame', 'Michigan', 'Texas', 'USC']) & (L.line_c > 0), fade=True)
    f('A5 revenge for last season\'s 21+ loss', reg & (L.ly_meet <= -21))
    fr('A6 fade preseason top-25 favorite, weeks 1-4', early & L.pre & ~opp(L, 'pre').astype(bool) & (L.line_c > 0), fade=True)
    f('A7 back last season\'s .250-or-worse, weeks 1-4', early & (L.ly_w <= .25))
    f('C1 margins below what success rates imply', lower(L, 'gap', ok, E))
    f('C2 recovered fewer of its own fumbles', lower(L, 'recov', ok & (L.cf >= 6) & (opp(L, 'cf') >= 6), E))
    f('C3 unluckier record last season, weeks 1-4', lower(L, 'ly_luck', early, E))
    fr('C4 unranked favorite over a ranked team', reg & L.rk_known & L.rk.isna() & L.ork.notna() & (L.line_c > 0))
    fr('C5 preseason top 25 now unranked, week 6 on', reg & L.rk_known & L.pre & L.rk.isna() & (L.week >= 6))
    f('C6 bowl underdogs', L.bowl & (L.line_c < 0))
    t = lambda *a: total(L, 'cfb', *a, S)  # noqa: E731
    t('C7 under: bowls', L.bowl, 'under')
    t('C8 under: both last 3 averaged 7+ over', both(L, reg & (L.tr3 >= 7)), 'under')
    t('C9 over: both last 3 averaged 7+ under', both(L, reg & (L.tr3 <= -7)), 'over')
    for idea, k in (('C10 teaser legs: dogs +1.5 to +3, total 48 or lower', L.line_c.between(-3, -1.5)),
                    ('C11 teaser legs: favorites -7.5 to -9, total 48 or lower', L.line_c.between(7.5, 9))):
        d = L[reg & k & (L.tot_c <= 48)]
        x = d.margin - d.line_c + 6
        rec('cfb', idea, 'close', 'tease', d.assign(v=(x > 0).astype(float).where(x != 0)), S)


if __name__ == '__main__':
    import criteria_audit as ca
    want = [a for a in sys.argv[1:] if not a.startswith('-')] or ['nba', 'nhl', 'cbb', 'nfl', 'cfb']
    for s in want:
        globals()[s]()
    R = pd.DataFrame(ROWS)
    pd.set_option('display.width', 250, 'display.max_rows', 400, 'display.max_colwidth', 60)
    if DRY:
        print(R[['sport', 'idea', 'bench', 'n']].to_string(index=False))
        print(len(R), 'tests')
        sys.exit()
    N = len(R)
    bar = ca.luck_bar(N)
    R['verdict'] = np.where(R.rules.fillna(False).astype(bool) & (R.z >= bar), 'PASSED',
                            np.where((R.n >= 100) & R.halves.fillna(False).astype(bool) & (R.z >= 1.64), 'close', 'failed'))
    print(f'{N} tests, luck bar z {bar:.2f}')
    print(R.drop(columns=['kind', 'note', 'halves']).round(3).to_string(index=False))
    if len(want) == 5:
        R.round(4).to_csv('research_log_new_strategies.csv', index=False)
