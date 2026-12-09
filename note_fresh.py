"""
note_fresh.py — AlphaPoint Sports: is a Research Assistant note current enough to show? (Dylan, 2026-12-07: notes on
look-ahead games must never be stale; if the note isn't ready, don't show it.)

NFL, CFB and CBB. For a given game, a note counts only when it was checked
  1. after the team's previous game ended (for the game's own note: after both teams' previous games). While that game
     is still to be played, the note for the next one isn't ready, and
  2. no earlier than WINDOW hours before kickoff, and
  3. within the last MAX_AGE hours (football: daily runs re-stamp every note, so this only bites when runs were missed).
NBA and NHL notes are tied to one game already (gap_research._tonight). Used by gap_research.py (what cards show) and
gap_todo.py (what still needs research). Standard library only: gap_todo runs in the cloud routines.
"""
import csv
import os
import re
from datetime import datetime, timedelta, timezone

SPORTS = ('nfl', 'cfb', 'cbb')
LENGTH = {'nfl': 3.5, 'cfb': 4, 'cbb': 2.5}        # hours from kickoff until the game is over
WINDOW = {'nfl': 24 * 8, 'cfb': 24 * 7, 'cbb': 40}
MAX_AGE = {'nfl': 72, 'cfb': 72, 'cbb': 40}
HERE = os.path.dirname(os.path.abspath(__file__))
_GAMES = {}


def stamp(s):
    try:
        t = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _games(sport):
    """({game id: (kickoff, home, away)}, {team: [kickoffs]}) from the projections log: every game we put a card up for."""
    if sport not in _GAMES:
        games, teams = {}, {}
        try:
            with open(os.path.join(HERE, f'projections_{sport}.csv'), encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f):
                    k = stamp(r.get('kickoff'))
                    if k:
                        games[str(r['game_id'])] = (k, r['home'], r['away'])
                        teams.setdefault(r['home'], []).append(k)
                        teams.setdefault(r['away'], []).append(k)
        except OSError as e:
            print(f'  ! note_fresh: {e}')
        _GAMES[sport] = games, teams
    return _GAMES[sport]


def ready_at(sport, gid, team=None):
    """When research for this game can start: the team's (default: both teams') previous game is over. None = unknown game."""
    games, teams = _games(sport)
    if str(gid) not in games:
        return None
    kick, home, away = games[str(gid)]
    before = [k for t in ((team,) if team else (home, away)) for k in teams.get(t, []) if k < kick]
    first = kick - timedelta(hours=WINDOW[sport])
    return max([first] + [k + timedelta(hours=LENGTH[sport]) for k in before])


def fresh(sport, gid, checked, team=None, now=None):
    """May a note checked at this time be shown on this game?"""
    if sport not in SPORTS:
        return True
    c, ready = stamp(checked), ready_at(sport, gid, team)
    now = now or datetime.now(timezone.utc)
    return bool(c and ready and c >= ready and now - c <= timedelta(hours=MAX_AGE[sport]))


# A run can re-stamp `checked` and leave old text: 'his status for Florida is up in the air' on Duke's Georgia card
# (Dylan, 2026-12-08). So each Rating watch item is also checked on its own words.
OPEN_STATUS = re.compile(r'\b(?:status|questionable|doubtful|uncertain|day-to-day|game-time|up in the air|if he sits|aims to|no (?:report|update)'
                         r'|cleared for|expected (?:\w+ )?back|(?:may|could|might) (?:return|play|miss))\b', re.I)
FOR_GAME = re.compile(r"\b(?:status|cleared|questionable|doubtful|probable|available|out|ready) (?:for|vs\.?|against) (?:the )?([A-Z][\w.'&-]*(?: [A-Z][\w.'&-]*)*)")


def outdated(sport, gid, team, item):
    """
    Was this Rating watch item written for an earlier game? Yes when a player's status was still open and the source is
    from before the team's last game (it has played since, so the question is answered), or when it names a status
    for a game against another team (college: our team keys are school names).
    """
    games, teams = _games(sport) if sport in SPORTS else ({}, {})
    if str(gid) not in games:
        return False
    kick, home, away = games[str(gid)]
    text, src = str(item.get('text') or ''), stamp(str(item.get('date') or '')[:10])
    before = [k for k in teams.get(team, []) if k < kick]
    if src and before and OPEN_STATUS.search(text) and src.date() < (max(before) - timedelta(hours=5)).date():      # ET day
        return True
    return any(m in teams and m not in (home, away) for m in (x.rstrip('.') for x in FOR_GAME.findall(text)))
