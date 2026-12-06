"""
pro_facts.py
AlphaPoint Sports: what changed lately, for the NBA and NHL Research Assistant (Dylan, 2026-12-06: as robust as NFL, CFB
and CBB). Their line comes from each team's recent closing lines, so a gap asks one question: what changed since? Scripts
answer what our feeds can answer, so the research run searches only for the rest. Never changes our line.

facts[team] (all optional):
  out / back    NBA: [{'player', 'status', 'pts', 'missed'}]. out = missing tonight but in recent games; back = the
                reverse. pts = points the lineup change is worth, counting only the share of recent games (weighted like
                the rating) that had him the other way: a player out for a month is ~0, one hurt last night is his full value.
  maybe         NBA: questionable / day-to-day players who played the last game, pts = what it costs if they sit
  goalies       NHL: the two most-used, with goals_vs_usual (+ = better than the team's usual mix)
  played_yesterday   NHL only: not in that line (the NBA line already counts back-to-backs)
  market_lately how far the closing lines of the team's last 3 games sat from our rating of it (+ = market higher on it)
  recent_games  last 3 results; NBA also who was missing. Written to the research file for flagged games only.
Player values: nba_shadow.py's, with this season alone until its past seasons are loaded.
"""
import numpy as np
import pandas as pd

import market_rating as mr

MIN_PTS = 0.4                                # smaller lineup changes are noise
LATELY = {'nba': 1.0, 'nhl': 0.1}            # worth mentioning from here
GONE = ('out', 'doubtful', 'susp')


def _et_day(s):
    return pd.to_datetime(s, utc=True).dt.tz_convert(mr.ET).dt.strftime('%Y-%m-%d')


def market_lately(sport, line, n=3, days=10):
    d, out = line.games, {}
    d = d[pd.to_datetime(d['kick'], utc=True) > pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=days)].reset_index(drop=True)
    if d.empty:
        return out
    exp = (d['home'].map(line.rating) - d['away'].map(line.rating) + np.where(d['neutral'].astype(bool), 0, line.hfa)).to_numpy(float)
    res = d['line'].to_numpy(float) - exp - (mr.b2b_adj(d) if sport == 'nba' else 0)
    long = pd.concat([pd.DataFrame({'t': d['home'], 'k': pd.to_datetime(d['kick'], utc=True), 'r': res}),
                      pd.DataFrame({'t': d['away'], 'k': pd.to_datetime(d['kick'], utc=True), 'r': -res})]).sort_values('k')
    for t, x in long.groupby('t'):
        x = x.tail(n)
        if len(x) == n and abs(x['r'].mean()) >= LATELY[sport]:
            out[t] = round(float(x['r'].mean()), 1 if sport == 'nba' else 2)
    return out


def lineup_changes(players, v, roster, status, k, now, usual):
    """{team: {'out', 'back', 'maybe'}}. players: one row per player per game; v: {player: value}; k: points per unit;
    usual: minutes a game. A bench player who sat the last game and isn't listed is probably out of the rotation, not back."""
    res = {}
    for t, x in players.groupby('team'):
        if not roster.get(t):
            continue
        dates = sorted(x['date'].astype(str).str[:10].unique())
        w = {d: 0.5 ** ((now - pd.Timestamp(d)).days / mr.HALF_LIFE) for d in dates}
        tot, played = sum(w.values()), {p: set(y['date'].astype(str).str[:10]) for p, y in x.groupby('player')}
        r = {'out': [], 'back': [], 'maybe': []}
        for p in set(played) | (set(roster[t]) & set(v)):
            worth = k * v.get(p, 0.0)
            if worth < MIN_PTS:
                continue
            days, st = played.get(p, set()), str(status.get(p, '')).strip()
            share, low, on = sum(w[d] for d in days) / tot, st.lower(), p in roster[t]
            missed = sum(1 for d in dates if not days or d > max(days))
            unsure = bool(st) and 'probable' not in low and 'available' not in low
            row = lambda pts, s: {'player': p, 'status': s, 'pts': round(pts, 1), 'missed': missed}
            if not on or any(g in low for g in GONE):
                if worth * share >= MIN_PTS:
                    r['out'].append(row(worth * share, low if on else 'no longer on the team'))
            elif unsure and missed:                    # questionable and sat last game: nothing counted until he is cleared
                continue
            else:
                if worth * (1 - share) >= MIN_PTS and (not missed or 'probable' in low or 'available' in low or usual.get(p, 0) >= 24):
                    r['back'].append(row(worth * (1 - share), low or ('new to the team' if not days else 'off the injury list' if missed else 'played the last game')))
                if unsure and worth * share >= MIN_PTS:
                    r['maybe'].append(row(worth * share, low))
        res[t] = {a: sorted(b, key=lambda i: -i['pts'])[:5] for a, b in r.items() if b}
    return res


WHO = {}               # NBA: {team: whos_out() rows} for this build's cards (kept out of the research file: usage)
ROTATION_MPG = 20      # rotation player, as on the Injury Wire


def whos_out(feed, abbr, players, v, k, usual, changes):
    """
    {team: [{'player', 'status', 'missed', 'team_games', 'never', 'pts'}]}: every listed player who plays 20+ minutes or
    whose value is MIN_PTS+ points (so a star who hasn't played yet this season counts), biggest first. missed = straight
    team games missed. pts = the part of the absence our line doesn't include yet (lineup_changes), else None.
    """
    out = {}
    dates = {t: sorted(x['date'].astype(str).str[:10].unique()) for t, x in players.groupby('team')}
    last = players.assign(d=players['date'].astype(str).str[:10]).groupby('player')['d'].max()
    for tm in feed:
        t = abbr.get(tm.get('displayName'))
        if t not in dates:
            continue
        new = {x['player']: x['pts'] for a in ('out', 'maybe') for x in (changes.get(t) or {}).get(a, [])}
        rows = []
        for i in tm['injuries']:
            p, st = i['athlete']['displayName'], str(i.get('status') or '').strip().lower()
            worth, mpg = k * v.get(p, 0.0), float(usual.get(p, 0) or 0)
            if not st or 'available' in st or st == 'active' or (mpg < ROTATION_MPG and worth < MIN_PTS):
                continue
            rows.append({'player': p, 'status': st, 'never': p not in last.index, 'team_games': len(dates[t]),
                         'missed': sum(1 for d in dates[t] if p not in last.index or d > last[p]), 'pts': new.get(p),
                         'sort': (not any(g in st for g in GONE), -worth, -mpg)})
        if rows:
            out[t] = sorted(rows, key=lambda r: r['sort'])
    return out


def _recent(team, done, names, n=3):
    """done: date, home, away, home_s, away_s, end."""
    g = done[(done['home'] == team) | (done['away'] == team)].sort_values('date').tail(n)
    out = []
    for r in g[::-1].itertuples():
        h = r.home == team
        us, them = (r.home_s, r.away_s) if h else (r.away_s, r.home_s)
        out.append({'date': str(r.date)[:10], 'opponent': names.get(r.away if h else r.home), 'where': 'home' if h else 'away',
                    'result': f"{'W' if us > them else 'L'} {int(us)}-{int(them)}" + ('' if r.end in ('', 'REG') else f' ({r.end})')})
    return out


def nba(line, players, done, full, short):
    """{team: facts}. full / short: {team: name}. Never raises."""
    facts = {t: {} for t in short}
    try:
        for t, x in market_lately('nba', line).items():
            facts[t]['market_lately'] = x
        dn = done.rename(columns={'home_pts': 'home_s', 'away_pts': 'away_s'}).assign(end='')
        for t in facts:
            facts[t]['recent_games'] = _recent(t, dn, short)
        import nba_shadow as ns
        import pro_feeds as pf
        roster, feed, prior = pf.nba_rosters(), pf.nba_injuries(full), pf.nba_prior_saved()
        if not roster or not feed or players is None or players.empty or 'dreb' not in players:
            print('  NBA lineup facts: waiting for rosters, injuries or player stats')
            return facts
        v = ns.values(players, prior)
        status = {i['athlete']['displayName']: i['status'] for t in feed for i in t['injuries']}
        now = pd.Timestamp.now(tz=mr.ET).normalize().tz_localize(None)
        usual = players.sort_values('date').groupby('player').tail(10).groupby('player')['minutes'].mean()
        ch = lineup_changes(players, v, roster, status, ns.K, now, usual)
        WHO.clear()
        WHO.update(whos_out(feed, {n: t for t, n in full.items()}, players, v, ns.K, usual, ch))
        for t, c in ch.items():
            facts[t].update(c)
            x = players[players['team'] == t]
            regs = [p for p in roster[t] if usual.get(p, 0) >= 24 and p in set(x['player'])]
            for g in facts[t]['recent_games']:
                on = set(x.loc[x['date'].astype(str).str[:10] == g['date'], 'player'])
                miss = [p for p in regs if p not in on]
                if on and miss:
                    g['missing'] = sorted(miss)
        print(f"  NBA lineup facts: {len(ch)} teams, {sum(len(c.get('out', [])) for c in ch.values())} new absences, "
              f"{sum(len(c.get('back', [])) for c in ch.values())} returns, {sum(len(c.get('maybe', [])) for c in ch.values())} questionable")
    except Exception as e:
        print(f'  ! NBA lineup facts incomplete: {type(e).__name__} {e}')
    return facts


def nhl(line, res, goalies, baseline, short, day):
    """{team: facts}. day: the date (Eastern) tonight's facts are for. Never raises."""
    facts = {t: {} for t in short}
    try:
        for t, x in market_lately('nhl', line).items():
            facts[t]['market_lately'] = x
        dn = res.rename(columns={'home_goals': 'home_s', 'away_goals': 'away_s'})
        prev = str(pd.Timestamp(day).date() - pd.Timedelta(days=1))
        d = line.games.assign(day=_et_day(line.games['kick']))
        late = set(d.loc[d['day'] == prev, 'home']) | set(d.loc[d['day'] == prev, 'away'])
        r = res[res['date'].astype(str).str[:10] == prev]
        late |= set(r['home']) | set(r['away'])
        for t in facts:
            facts[t]['recent_games'] = _recent(t, dn, short)
            if t in late:
                facts[t]['played_yesterday'] = True
            g = goalies[goalies['abbr'] == t].sort_values('starts', ascending=False).head(2)
            facts[t]['goalies'] = [{'name': x.name_, 'games': int(x.starts), 'goals_vs_usual': round(float(x.value - baseline.get(t, 0.0)), 2)}
                                   for x in g.rename(columns={'name': 'name_'}).itertuples()]
        print(f"  NHL facts: {len(late)} teams played yesterday, {sum('market_lately' in f for f in facts.values())} the market has moved on lately")
    except Exception as e:
        print(f'  ! NHL facts incomplete: {type(e).__name__} {e}')
    return facts
