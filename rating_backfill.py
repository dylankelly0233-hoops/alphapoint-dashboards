"""
rating_backfill.py
AlphaPoint Sports: this season's ratings before we started saving them, for the team pop-up's Rating trend (Dylan,
2026-12-06: "should show going back to the very start of the year").

Re-runs today's rating method as of every earlier day, using only games played by then, and writes
ratings_backfill_{sport}.csv (committed; extras.snapshot_ratings puts it in front of the saved history). The saved
history in ratings_history_{sport}.csv is never touched. Run locally, once per method change:

    python rating_backfill.py nfl cfb cbb nba nhl

Reads only files already on this PC plus nflverse (free): no CFBD, CBBD, odds or score calls.
CFB starts the day after the first game (the model needs one). NBA and NHL ratings are built from past lines, so they
start once 60 games have been played (market_rating.MIN_GAMES); their early lines are in bt_{sport}_2027.csv.
"""
import sys

import numpy as np
import pandas as pd

import extras as ex

NFL_YEAR, CFB_YEAR, SEASON = 2026, 2026, 2027
DAY = pd.Timedelta(days=1)


def nfl():
    import nfl_model as m
    import nfl_model_fetch as nmf
    g, tg = m._games(NFL_YEAR), nmf._season(NFL_YEAR)       # fetched once, then reused for every day
    m._games, nmf._season = (lambda y: g.copy()), (lambda y: tg.copy())
    m.qb_table = lambda *a, **k: {}                         # the QB adjustment is not in our line (QB_IN_LINE)
    return g['date'].min() - DAY, lambda d: m.team_ratings(NFL_YEAR, asof=d + DAY)


def cfb():
    import cfb_model as m
    m._stale = lambda *a, **k: False                        # cached files only
    graw, adv, box = m.fetch_live(None, CFB_YEAR)
    m.fetch_live = lambda get, year: (graw.copy(), adv.copy(), box.copy())
    games = pd.read_csv(f'cfbv_v2games_{CFB_YEAR}.csv')
    sched = pd.read_csv(f'research_cache/cfb_sched_{CFB_YEAR}.csv')
    conf = {**dict(zip(sched['homeTeam'], sched['homeConference'])), **dict(zip(sched['awayTeam'], sched['awayConference']))}
    games = games[(games['homeClassification'] == 'fbs') & (games['awayClassification'] == 'fbs')]
    fbs, adj = set(pd.read_csv(f'cfbv_fbs_teams_{CFB_YEAR}.csv')['team']), ex.conf_effects('cfb')
    first = pd.to_datetime(games['startDate'], utc=True).dt.tz_convert('America/New_York').dt.tz_localize(None).dt.normalize().min()

    def day(d):
        r = m.team_ratings(m.model(None, CFB_YEAR, asof=d))
        return {t: v + adj.get(ex.conf_group(t, conf.get(t), adj), 0.0) for t, v in r.items() if t in fbs}
    return first + DAY, day


def cbb():
    import cbb_model as m
    box, teams = pd.read_csv(f'cbbv_box2_{SEASON}.csv'), pd.read_csv(f'cbbv_teams_{SEASON}.csv')
    prior, adj = m.load_prior(SEASON), ex.conf_effects('cbb')
    conf = dict(zip(teams['team'], teams['conference']))

    def day(d):
        r = m.team_ratings(m.fit(box, set(teams['team']), asof=(d + DAY).strftime('%Y-%m-%d'), prior=prior))
        r = {t: v + adj.get(conf.get(t), 0.0) for t, v in r.items()}
        mean = np.mean(list(r.values()))
        return {t: v - mean for t, v in r.items()}
    return pd.to_datetime(box['date']).min() - DAY, day


def market(sport):
    import market_rating as m
    early = pd.read_csv(f'bt_{sport}_{SEASON}.csv').rename(columns={'close': 'line'})
    early[['home', 'away']] = early[['home', 'away']].replace({'UTA': 'UTAH'} if sport == 'nhl' else {})
    early['kick'] = (pd.to_datetime(early['date']) + pd.Timedelta(hours=19)).dt.tz_localize(m.ET).dt.tz_convert('UTC')
    m.scores = lambda s: {}                                 # results come from results_{sport}.csv, no feed call
    log = m.games(sport, {}, pd.Timestamp.now(tz='UTC'))
    key = lambda x: list(zip(pd.to_datetime(x['kick'], utc=True).dt.tz_convert(m.ET).dt.strftime('%Y-%m-%d'), x['home'], x['away']))
    have = set(key(early))
    late = log[[k not in have for k in key(log)]]
    cols = ['kick', 'home', 'away', 'neutral', 'result', 'line']
    g = pd.concat([early[cols], late[cols]], ignore_index=True).dropna(subset=['line'])
    g['kick'] = pd.to_datetime(g['kick'], utc=True)

    def day(d):
        now = (d + pd.Timedelta(hours=23.9)).tz_localize(m.ET).tz_convert('UTC')       # the day's last saved build
        return m.fit(sport, g[g['kick'] < now].reset_index(drop=True), now)[0]
    return pd.to_datetime(early['date']).min(), day


def run(sport):
    start, day = {'nfl': nfl, 'cfb': cfb, 'cbb': cbb}.get(sport, lambda: market(sport))()
    rows = []
    for d in pd.date_range(start.normalize(), pd.Timestamp.now().normalize()):
        rows += [{'date': d.strftime('%Y-%m-%d'), 'team': str(t), 'rating': round(float(v), 2)} for t, v in day(d).items()]
    df = pd.DataFrame(rows)
    live = pd.read_csv(f'ratings_history_{sport}.csv', dtype={'team': str, 'date': str})
    both = df.merge(live, on=['date', 'team'], suffixes=('', '_live'))
    gap = (both['rating'] - both['rating_live']).abs().groupby(both['date']).mean().round(2)
    print('  average gap to the saved rating by day:', gap[gap.index >= '2026-11-22'].to_dict())
    live = live[live['date'] == live['date'].max()].set_index('team')['rating']
    df = df[(df['date'] < ex.RATING_RESET[sport]) & df['team'].isin(live.index)]
    df.to_csv(f'ratings_backfill_{sport}.csv', index=False)
    move = df.pivot(index='date', columns='team', values='rating').diff().abs().mean(axis=1)
    print(f'{sport}: {df.date.min()} to {df.date.max()}, {df.team.nunique()} of {len(live)} teams, {len(df)} rows | '
          f'biggest average daily move {move.max():.2f} on {move.idxmax()}')


if __name__ == '__main__':
    for s in sys.argv[1:]:
        run(s)
