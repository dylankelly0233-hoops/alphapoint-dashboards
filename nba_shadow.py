"""
nba_shadow.py
AlphaPoint Sports: the live NBA line + player availability, LOGGED ONLY (no card, page or Best spots use; the card line
changes only with Dylan's OK). Tested 2026-12-06: nba_stronger_research.py, reports/nba_stronger_model_2026-12-06.md.

A player is worth his usual minutes (last 10 games played) x per-minute box value above a bench player. Who was missing is
taken out of every past line before market_rating's fit, and who is missing tonight is put back in, so a returning player
counts as much as a new absence. Players under MIN_ROT usual minutes are ignored.
Tonight: on the team now (balldontlie's active list) and not listed Out, Doubtful or suspended. Questionable and
day-to-day players keep their last-game status. Feed rows stay in git-ignored nbav_feed_* files.
"""
import json

import numpy as np
import pandas as pd

import market_rating as mr
import pro_feeds as pf

LABEL = 'Market + players (shadow)'
FIT = json.load(open('nba_player_weights.json'))      # learned on balldontlie 2024-25 only (nba_weights_fit.py, 2026-12-07)
K = FIT['K']                     # points per unit of value
SHRINK, MIN_ROT = 300, 12
W = {k: v for k, v in FIT['weights'].items() if k != 'home'}
FEED = {'tpm': 'fg3m', 'tpa': 'fg3a'}


def box_value(p):
    return sum(w * p[FEED.get(s, s)].astype(float).fillna(0) for s, w in W.items())


def values(players, prior):
    """{player: points-scale value of his usual minutes}. prior: earlier seasons' totals (player, minutes, val)."""
    p = players.assign(val=box_value(players)).sort_values('date', kind='stable')
    t = pd.concat([p[['player', 'minutes', 'val']], prior[['player', 'minutes', 'val']]]).groupby('player').sum()
    low = t[t['minutes'] <= t['minutes'].quantile(0.4)]
    repl = low['val'].sum() / low['minutes'].sum()
    usual = p.groupby('player').tail(10).groupby('player')['minutes'].mean()
    v = ((t['val'] + repl * SHRINK) / (t['minutes'] + SHRINK) - repl).reindex(usual.index) * usual
    return v[usual >= MIN_ROT].to_dict()


def tonight(team, roster, last, status):
    """Players expected to play. last: who played the team's last game. status: {player: listed status}."""
    out = set()
    for p in roster.get(team, set()):
        s = str(status.get(p, '')).lower()
        if any(x in s for x in ('out', 'doubtful', 'susp')):
            continue
        if s and 'probable' not in s and 'available' not in s and p not in last:
            continue
        out.add(p)
    return out


def build(d, players, prior, roster, status, now):
    """line(home, away, neutral) -> home margin before back-to-backs, or None. d: market_rating.games rows."""
    v = values(players, prior)
    d = d.assign(day=pd.to_datetime(d['kick'], utc=True).dt.tz_convert(mr.ET).dt.strftime('%Y-%m-%d'))
    who, log = {}, {}
    for (t, day), x in players.groupby(['team', 'date']):
        who[(t, str(day)[:10])] = set(x['player'])
    for t, day in sorted(who, key=lambda k: k[1]):
        log.setdefault(t, []).append((day, who[(t, day)]))
    worth = lambda s: sum(v.get(p, 0.0) for p in s)

    def strength(t, day):                              # a game with no player rows: the team's last known status
        seen = [s for dd, s in log.get(t, []) if dd <= day]
        return worth(seen[-1]) if seen else np.nan
    sh = np.array([strength(t, day) for t, day in zip(d['home'], d['day'])])
    sa = np.array([strength(t, day) for t, day in zip(d['away'], d['day'])])
    age = (now - pd.to_datetime(d['kick'], utc=True)).dt.total_seconds().to_numpy() / 86400
    w = 0.5 ** (age / mr.HALF_LIFE)
    a = pd.DataFrame({'t': [*d['home'], *d['away']], 's': [*sh, *sa], 'w': [*w, *w]}).dropna()
    avg = ((a['s'] * a['w']).groupby(a['t']).sum() / a['w'].groupby(a['t']).sum()).to_dict()
    x = np.nan_to_num(sh - d['home'].map(avg).to_numpy(float)) - np.nan_to_num(sa - d['away'].map(avg).to_numpy(float))
    rating, hfa = mr.fit('nba', d, now, K * x)
    dev = {t: worth(tonight(t, roster, log[t][-1][1], status)) - avg[t] for t in avg if t in log and roster.get(t)}

    def line(home, away, neutral=False):
        if home not in rating or away not in rating or home not in dev or away not in dev:
            return None
        return rating[home] - rating[away] + (0.0 if neutral else hfa) + K * (dev[home] - dev[away])
    line.dev = dev
    return line


def live(d, players, names):
    """The shadow line for today's build, or None (no data yet, feed down). Never raises. names: {team: full name}."""
    try:
        prior, roster = pf.nba_prior(box_value), pf.nba_rosters()
        feed = pf.nba_injuries(names)
        if prior is None or not roster or not feed or players is None or 'dreb' not in players or players['dreb'].isna().mean() > 0.02:
            print('  NBA shadow: waiting for ' + ', '.join(n for n, ok in (
                ('past seasons', prior is not None), ('rosters', bool(roster)), ('injuries', bool(feed)),
                ('full player stats', players is not None and 'dreb' in players and players['dreb'].isna().mean() <= 0.02)) if not ok))
            return None
        status = {i['athlete']['displayName']: i['status'] for t in feed for i in t['injuries']}
        line = build(d, players, prior, roster, status, pd.Timestamp.now(tz='UTC'))
        x = K * np.array(list(line.dev.values()))
        kinds = pd.Series([s.lower() for s in status.values()]).value_counts().to_dict()
        print(f'  NBA shadow: {len(line.dev)} teams, availability moves them {np.abs(x).mean():.1f} points on average '
              f'(largest {np.abs(x).max():.1f}); listed: {kinds}')
        return line
    except Exception as e:
        print(f'  ! NBA shadow skipped: {type(e).__name__} {e}')
        return None
