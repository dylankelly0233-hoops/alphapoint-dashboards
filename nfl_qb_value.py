"""
nfl_qb_value.py — AlphaPoint Sports: how much a quarterback switch is worth, by who the two quarterbacks are (Dylan,
2026-12-21: "only implement if we are confident it is correct ... not in the rating but as part of the explanation").

nfl_qb_value_test.py (pre-registered, passed 2026-12-21): when a backup makes his first start, the market's line moves by
about INTERCEPT + SLOPE x (backup's EPA per play - regular's), and that predicted the move better than one flat size in
2012-18 and 2019-26 (446 first starts; miss 2.97 -> 2.85 and 3.39 -> 3.08 points; gain 95% range +0.10 to +0.35).
EPA per play = (passing + rushing EPA) / (attempts + sacks + carries) over his last 20 games with 5+ plays, shrunk toward
-0.05 with the weight of 300 plays, exactly as tested. Data: nflverse weekly player stats (CC BY 4.0).

Explanation only: never in our line (nfl_model.QB_IN_LINE stays False). Falls back to the flat size when either
quarterback can't be found.
"""
import pandas as pd

NV = 'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{}.parquet'
INTERCEPT, SLOPE = -2.47, 16.5          # all-data fit in reports/nfl_qb_value_test.json (per 1.0 EPA per play)
N_GAMES, MIN_PLAYS, PRIOR, K = 20, 5, -0.05, 300.0
SMALLEST = -0.5                          # beyond this the switch is not a downgrade the test covered
_EFF = {}


def efficiency(season):
    """{player_id: EPA per play entering his next game}, from the last three seasons of weekly stats."""
    if season in _EFF:
        return _EFF[season]
    parts = []
    for yr in (season - 2, season - 1, season):
        try:
            parts.append(pd.read_parquet(NV.format(yr), columns=['player_id', 'season', 'week', 'attempts', 'sacks_suffered',
                                                                 'carries', 'passing_epa', 'rushing_epa']))
        except Exception as e:
            print(f'  ! QB values: {yr} stats not loaded ({str(e)[:60]})')
    out = {}
    if parts:
        q = pd.concat(parts).fillna(0)
        q['plays'] = q.attempts + q.sacks_suffered + q.carries
        q['epa'] = q.passing_epa + q.rushing_epa
        q = q[q.plays >= MIN_PLAYS].sort_values(['season', 'week'])
        for pid, x in q.groupby('player_id'):
            x = x.tail(N_GAMES)
            out[pid] = (float(x.epa.sum()) + PRIOR * K) / (float(x.plays.sum()) + K)
    _EFF[season] = out
    return out


def value(season, backup_id, regular_id):
    """Points the switch is worth to the market (negative = the team is weaker), or None when either QB is unknown."""
    e = efficiency(season)
    if not backup_id or not regular_id or backup_id == regular_id or regular_id not in e:
        return None
    b = e.get(backup_id, PRIOR)          # no plays yet: rated like a below-average backup, as in the test
    v = INTERCEPT + SLOPE * (b - e[regular_id])
    # the test was on backups taking over, so a switch to a clearly better quarterback (often the usual starter coming back
    # after a fill-in, MIA 2026-12-21) is outside it: no number rather than an untested one
    return round(v, 1) if v <= SMALLEST else None
