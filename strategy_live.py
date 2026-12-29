"""
strategy_live.py
AlphaPoint Sports -- each strategy's live record: how it has done on real games since we began tracking it
(Dylan, 2026-12-10: the Strategies tab on every league page, "always updated with latest records").

Graded every hourly build from the same rows as the Sunday email (weekly_review.spots_rows / tracking_rows), against the
line the strategy was listed at (or, for a tracking-only one, the first line we saw, or the last line when that is how it
was tested). A game counts once per strategy. Strategies restarted on a new model count from their restart (KILL_RESET).

Run: python strategy_live.py     prints every record
"""
import pandas as pd

import systems as sy

FEW = 30          # under this many games: say it is too few to judge


def collect(scored):
    """DataFrame of graded games: sport, key, gid, day, won (1 / 0), moved (1 / 0: did the line move its way). One row per
    strategy and game; a Best spots listing is kept over a tracking entry for the same game."""
    import weekly_review as wr
    out = []
    for r in wr.spots_rows(scored) or []:
        key = r['key'] if r['reason'] == 'system' else r['reason']
        if r['key'] in sy.KILL_RESET and str(r['listed']) < sy.KILL_RESET[r['key']]:
            continue
        out.append({'sport': r['sport'], 'key': key, 'gid': r['gid'], 'kind': r['kind'] if key == 'priced' else '', 'day': r['day'],
                    'won': r['won'], 'moved': r['clv'], 'line': 'listed'})
    for r in wr.tracking_rows(scored):
        key = 'cfb_los' if r['key'] == 'los' else r['key']
        want = ('last line', 'last total') if sy.bench(key) == 'close' else ('first seen',)
        if r['bench'] in want:
            out.append({'sport': r['sport'], 'key': key, 'gid': r['gid'], 'kind': '', 'day': r['day'], 'won': r['won'], 'moved': None,
                        'line': 'close' if sy.bench(key) == 'close' else 'first'})
    df = pd.DataFrame(out, columns=['sport', 'key', 'gid', 'kind', 'day', 'won', 'moved', 'line'])
    return df.drop_duplicates(['sport', 'key', 'gid', 'kind'])


LINES = {'listed': 'the line when we listed the game', 'first': 'the first line we saw', 'close': 'the last line before the game'}


def graded(y):
    """' Graded at the line when we listed the game.' (Dylan, 2026-12-28 audit: say which line a live record is judged on)."""
    n = y['line'].value_counts()
    return f' Graded at {" or ".join(LINES[k] for k in n.index)}.' if len(n) else ''


def text(df, key, sport=None):
    """'Live, since Nov 16: 98 wins and 100 losses (49%). It takes 52.4% to break even at -110.'"""
    if df is None:
        return ''
    x = df[(df['key'] == key) & ((df['sport'] == sport) if sport else True)]
    col = 'moved' if key == 'watch' else 'won'
    y = x.dropna(subset=[col])
    n, w = len(y), int(y[col].astype(float).sum()) if len(y) else 0
    if not n:
        return 'no finished games yet. Results show here as games finish.'
    d = pd.to_datetime(y['day'], utc=True).min().tz_convert('America/New_York')
    since = f'since {d:%b} {d.day}'
    pct = f' ({100 * w / n:.0f}%)' if n >= 10 else ''
    few = ' That is too few games to judge.' if n < FEW else ''
    if key == 'watch':
        return f'{since}, the line moved toward our number in {w} of the {n} games where it moved{pct}.{few}'
    if key == 'teaser':
        return f'{since}, {w} of {n} teaser legs won{pct}. It takes 72.4% per leg to break even at \u2212110.{few}{graded(y)}'
    return (f'{since}, {w} win{"" if w == 1 else "s"} and {n - w} loss{"" if n - w == 1 else "es"}{pct}. '
            f'It takes 52.4% to break even at \u2212110.{few}{graded(y)}')


def load():
    """Every sport's graded games, or None when grading failed (the pages then leave the live line out)."""
    try:
        import model_performance as mp
        return collect({s: mp.scored(s) for s in ('nfl', 'cfb', 'cbb', 'nba')})
    except Exception as e:
        print(f'  ! strategy live records: {e}')
        return None


if __name__ == '__main__':
    d = load()
    for (s, k), _ in d.groupby(['sport', 'key']):
        print(s, k, '|', text(d, k, s))
