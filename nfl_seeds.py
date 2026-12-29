"""
nfl_seeds.py: the NFL playoff seeds from the games played so far, with the league's own tiebreakers (operations.nfl.com).

    seeds(games, divisions) -> {'AFC': [seven teams, best first], 'NFC': [...]}

games: finished regular-season games (home, away, hs, as). divisions: {'AFC East': [teams], ...}. Used by nfl_playoffs.py.
Division ties: head-to-head, division, common games, conference, strength of victory, strength of schedule, then points.
Wild card ties: one team per division first, a head-to-head sweep, conference, common games (at least four), and the same end.
Test: `python nfl_seeds_test.py` compares it with every real bracket since 2002.
"""
import random
from collections import defaultdict


class Table:
    def __init__(self, games, divisions):
        self.div = {t: d for d, ts in divisions.items() for t in ts}
        self.conf = {t: d.split()[0] for t, d in self.div.items()}
        self.log = defaultdict(list)                       # team -> [(opponent, 1 / 0.5 / 0, points for, points against)]
        for h, a, hs, as_ in games:
            r = 1.0 if hs > as_ else 0.5 if hs == as_ else 0.0
            self.log[h].append((a, r, hs, as_))
            self.log[a].append((h, 1 - r, as_, hs))
        self.pf = {t: sum(x[2] for x in self.log[t]) for t in self.div}
        self.pa = {t: sum(x[3] for x in self.log[t]) for t in self.div}

    def pct(self, t, opps=None):
        g = [r for o, r, *_ in self.log[t] if opps is None or o in opps]
        return sum(g) / len(g) if g else 0.0

    def record(self, t):
        r = [x[1] for x in self.log[t]]
        w, l, d = r.count(1.0), r.count(0.0), r.count(0.5)
        return f'{w}-{l}-{d}' if d else f'{w}-{l}'

    def common(self, teams, least=1):
        """Each team's record against the opponents all of them have played; None if any has fewer than `least` such games."""
        opp = set.intersection(*({o for o, *_ in self.log[t]} for t in teams)) - set(teams)
        if any(sum(o in opp for o, *_ in self.log[t]) < least for t in teams):
            return None
        return {t: self.pct(t, opp) for t in teams}

    def sov(self, t, won=True):
        """Opponents' combined record: teams beaten (strength of victory) or all of them (strength of schedule)."""
        o = [x for x, r, *_ in self.log[t] if r == 1.0 or not won]
        g = [r for x in o for _, r, *_ in self.log[x]]
        return sum(g) / len(g) if g else 0.0

    def points_rank(self, t, group):
        return -(1 + sum(self.pf[x] > self.pf[t] for x in group) + 1 + sum(self.pa[x] < self.pa[t] for x in group))

    def last_steps(self, teams):
        same = [t for t in self.div if self.conf[t] == self.conf[teams[0]]]
        yield {t: self.sov(t) for t in teams}
        yield {t: self.sov(t, won=False) for t in teams}
        yield {t: self.points_rank(t, same) for t in teams}
        yield {t: self.points_rank(t, list(self.div)) for t in teams}
        c = self.common(teams)
        if c:
            yield {t: sum(x[2] - x[3] for x in self.log[t] if all(any(o == x[0] for o, *_ in self.log[u]) for u in teams)) for t in teams}
        yield {t: self.pf[t] - self.pa[t] for t in teams}
        yield {t: -ord(t[0]) * 1000 - sum(map(ord, t)) for t in teams}      # a coin toss in the rules: any fixed order will do

    def division_steps(self, teams):
        yield {t: self.pct(t, set(teams) - {t}) for t in teams}
        yield {t: self.pct(t, {x for x in self.div if self.div[x] == self.div[t]}) for t in teams}
        yield self.common(teams)
        yield {t: self.pct(t, {x for x in self.div if self.conf[x] == self.conf[t]}) for t in teams}
        yield from self.last_steps(teams)

    def wild_steps(self, teams):
        if len(teams) == 2:
            yield {t: self.pct(t, set(teams) - {t}) for t in teams}
        else:                                               # only a sweep counts: beat all the others, or lost to all of them
            sweep = {}
            for t in teams:
                res = {u: [r for o, r, *_ in self.log[t] if o == u] for u in teams if u != t}
                every = all(res.values())
                sweep[t] = 1 if every and all(set(r) == {1.0} for r in res.values()) else -1 if every and all(set(r) == {0.0} for r in res.values()) else 0
            yield sweep
        yield {t: self.pct(t, {x for x in self.div if self.conf[x] == self.conf[t]}) for t in teams}
        yield self.common(teams, 4)
        yield from self.last_steps(teams)

    def best(self, teams, steps):
        """The first of the tied teams. When a step leaves fewer of them, the two that are left start again from the top."""
        while len(teams) > 1:
            for vals in steps(teams):
                if vals is None:
                    continue
                top = max(vals.values())
                left = [t for t in teams if abs(vals[t] - top) < 1e-9]
                if len(left) < len(teams):
                    teams = left
                    break
        return teams[0]

    def order(self, teams, steps, one_per_division=False):
        """All of `teams`, best first: record, then the tiebreakers. Wild card ties compare only the best of each division."""
        left, out = list(teams), []
        while left:
            top = max(self.pct(t) for t in left)
            tied = [t for t in left if abs(self.pct(t) - top) < 1e-9]
            if one_per_division:
                by = defaultdict(list)
                for t in tied:
                    by[self.div[t]].append(t)
                tied = [self.best(ts, self.division_steps) for ts in by.values()]
            out.append(self.best(tied, steps))
            left.remove(out[-1])
        return out


def standings(games, divisions):
    """{'AFC': (table, division winners in order, everyone else in order)}"""
    t = Table(games, divisions)
    out = {}
    for conf in ('AFC', 'NFC'):
        ds = [ts for d, ts in divisions.items() if d.split()[0] == conf]
        winners = [t.order(ts, t.division_steps)[0] for ts in ds]
        rest = [x for ts in ds for x in ts if x not in winners]
        out[conf] = (t.order(winners, t.wild_steps, True), t.order(rest, t.wild_steps, True))
    return t, out


def alive(games, left, divisions, tries=300, n=7):
    """
    Teams outside the seeds that can still get in: each one wins all its games while the rest of the season is played out at
    random, `tries` times, and it counts if it is ever a seed. left: [(home, away), ...]. A very unlikely path can be missed,
    so a team not returned is 'not shown', never 'eliminated'.
    """
    games, left, rng = list(games), list(left), random.Random(7)
    t, now = standings(games, divisions)
    more = defaultdict(int)
    for h, a in left:
        more[h] += 1
        more[a] += 1
    pct = lambda x, won: (sum(r for _, r, *_ in t.log[x]) + (more[x] if won else 0)) / max(1, len(t.log[x]) + more[x])
    out = {}
    for c, (w, r) in now.items():
        out[c] = []
        for x in (w + r)[n:]:
            bar = [pct(y, False) for y in (w + r)[:n]]                        # the fewest wins any seed can end with
            if pct(x, True) < min(bar):
                continue
            for _ in range(tries):
                rest = []
                for h, a in left:
                    home = h == x or (a != x and rng.random() < .5)
                    lo = rng.randint(0, 27)
                    rest.append((h, a, lo + rng.randint(1, 20), lo) if home else (h, a, lo, lo + rng.randint(1, 20)))
                if x in seeds(games + rest, divisions, n)[c]:
                    out[c].append(x)
                    break
    return out


def seeds(games, divisions, n=7):
    _, s = standings(games, divisions)
    return {c: (w + r)[:n] for c, (w, r) in s.items()}
