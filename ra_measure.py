"""
ra_measure.py: AlphaPoint Sports, does the Research Assistant add value? (Dylan, 2026-11-30: "measure first")
PRIVATE research: prints only, writes research_cache/ra_measure.txt (never on the site; see weekly_review.ra_scorecard).

Questions fixed before the first run (2026-11-30), on finished NFL / CFB / CBB games whose first logged gap between
our line and the market was at least gap_research.GAP_MIN points, grouped by the last verdict logged before kickoff
(explained / partly / unexplained / not researched):
  Q1 Line movement: did the market move toward our number between our first and last look (no move = excluded)?
     If 'unexplained' gaps see the market come to us more often than 'explained' ones, the verdict tells a bettor
     which disagreements the market hasn't priced yet.
  Q2 Closing line: did the side our last line preferred cover the closing number (pushes excluded)?
  Q3 Gap closed: the average share of the first gap that the market closed by kickoff.
Bar for calling anything real: the strict-proven rules (300+ games, both halves of the data agree, 95% low end above
the comparison group). Until then results are descriptive only.
Run: python ra_measure.py
"""
import json
import math
import os
import subprocess

import numpy as np
import pandas as pd

import gap_research as gr

SPORTS = ('nfl', 'cfb', 'cbb')
PRO = ('nba', 'nhl')               # added 2026-12-08, kept apart from the pooled answer: the notes do a different job there
BAR = 300                          # researched games needed
ORDER = ('unexplained', 'partly', 'explained', 'not researched')


def _results(sport):
    """{game id: home margin} from the data branch (the hourly build's graded results)."""
    try:
        txt = subprocess.run(['git', 'show', f'origin/data:results_{sport}.csv'], capture_output=True, text=True,
                             check=True).stdout
        from io import StringIO
        r = pd.read_csv(StringIO(txt))
        return dict(zip(r.game_id.astype(str), r.result))
    except Exception:
        return {}


def _ci(k, n):
    """95% Wilson interval for k of n."""
    if n == 0:
        return float('nan'), float('nan')
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def rows(sport):
    p = pd.read_csv(f'projections_{sport}.csv')
    res = _results(sport)
    pro = sport in PRO            # line movement only (Q1, Q3): no results file on the data branch
    now = pd.Timestamp.now(tz='UTC')
    k = pd.to_datetime(p['kickoff'], utc=True, errors='coerce')
    if pro:                       # since the market-based line and its notes went live
        p = p[(k < now) & (k >= pd.Timestamp('2026-12-07', tz='America/New_York'))]
    out = []
    for g in p.itertuples():
        gid = str(g.game_id)
        if (not pro and gid not in res) or any(pd.isna(x) for x in (g.ours_first, g.ours_last, g.market_first, g.market_last)):
            continue
        gap0 = g.ours_first - g.market_first
        if abs(gap0) < gr.GAP_MIN.get(sport, 3):
            continue
        try:
            v = (json.loads(g.context) or {}).get('gap_verdict') if isinstance(g.context, str) else None
        except ValueError:
            v = None
        move = g.market_last - g.market_first
        gap1 = g.ours_last - g.market_last
        m = 0 if pro else res[gid] - g.market_last
        out.append({'sport': sport, 'kick': g.kickoff, 'v': v or 'not researched',
                    'toward': np.nan if move == 0 else float(np.sign(move) == np.sign(gap0)),
                    'covered': np.nan if m == 0 or gap1 == 0 else float(np.sign(m) == np.sign(gap1)),
                    'closed': move / gap0})
    return out


def summary(df, label):
    lines = [f'{label}: {len(df)} gap games']
    for v in ORDER:
        x = df[df.v == v]
        if x.empty:
            continue
        t, c = x.toward.dropna(), x.covered.dropna()
        tl, th = _ci(t.sum(), len(t))
        cl, ch = _ci(c.sum(), len(c))
        lines.append(f'  {v:15s} n={len(x):4d} | Q1 moved toward us {t.mean():.0%} of {len(t)} ({tl:.0%}-{th:.0%})'
                     f' | Q2 covered close {c.mean():.0%} of {len(c)} ({cl:.0%}-{ch:.0%})'
                     f' | Q3 gap closed {x.closed.mean():+.0%}')
    return lines


def pace(df):
    """'53 of 300 researched games, about 20 a week: there around March 4'."""
    n = int((df.v != 'not researched').sum())
    k = pd.to_datetime(df.kick, utc=True)
    wk = int(((df.v != 'not researched') & (k >= pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=14))).sum()) / 2
    eta = f'{pd.Timestamp.now() + pd.Timedelta(weeks=(BAR - n) / wk):%B %d}' if wk and n < BAR else ''
    return f'{n} of {BAR} researched games' + (f', about {wk:.0f} a week: there around {eta}' if eta else '')


def pro_lines():
    out = []
    for s in PRO:
        x = pd.DataFrame(rows(s))
        if len(x):
            out += [l.replace('covered close nan% of 0 (nan%-nan%)', 'not graded') for l in summary(x, s.upper() + ' (line movement only)')]
    return out


def main():
    subprocess.run(['git', 'fetch', '-q', 'origin', 'data'], check=False)
    df = pd.DataFrame([r for s in SPORTS for r in rows(s)])
    out = []
    if df.empty:
        out.append('No finished gap games yet.')
    else:
        researched = df[df.v != 'not researched']
        out.append(f'Research Assistant measurement (private), {pd.Timestamp.now():%Y-%m-%d}. '
                   f'Researched gap games: {len(researched)}; the bar is 300+.')
        out.append(pace(df))
        out += summary(df, 'All sports')
        for s in SPORTS:
            x = df[df.sport == s]
            if len(x):
                out += summary(x, s.upper())
        out += pro_lines()
        # first half vs second half by kickoff (the both-halves check, once samples allow)
        df = df.sort_values('kick')
        h = len(df) // 2
        out += summary(df.iloc[:h], 'First half (by date)') + summary(df.iloc[h:], 'Second half (by date)')
    os.makedirs('research_cache', exist_ok=True)
    open('research_cache/ra_measure.txt', 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
