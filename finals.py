"""
finals.py: final scores for the pages of finished games (game_pages.py; Dylan, 2026-12-22). Each dashboard hands over the
finished games it already has; no extra calls. finals_{sport}.json: {game id: [away, home, away points, home points]}. Teams are
written as on the cards (data-team), so a neutral-site game listed the other way round still gets the right score.
The score only: nothing here says how our number did (model performance is private).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _path(sport):
    return os.path.join(HERE, f'finals_{sport}.json')


def load(sport):
    try:
        with open(_path(sport), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(sport, games):
    """games: [(game id, away, home, away points, home points)]. A problem here never stops a dashboard."""
    try:
        new = {str(i): [a, h, int(x), int(y)] for i, a, h, x, y in games if x == x and y == y and x is not None and y is not None}
        if new:
            with open(_path(sport), 'w', encoding='utf-8') as f:
                json.dump({**load(sport), **new}, f)
    except Exception as e:
        print(f'  ! final scores {sport}: {type(e).__name__}: {e}')


def score(sport_scores, gid, away, home):
    """(away points, home points) for a page showing away and home; None when unknown or the teams don't match."""
    a, h, x, y = sport_scores.get(gid) or (None, None, 0, 0)
    return (x, y) if (a, h) == (away, home) else (y, x) if (a, h) == (home, away) else None
