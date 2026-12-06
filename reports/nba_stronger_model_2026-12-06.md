# A stronger NBA line: does player availability help? (2026-12-06)

**Short answer: yes.** Adding who is in and out to the current line puts it closer to the closing line in both test
seasons. It was also slightly better at predicting results, but by too little to be sure. It is still not an edge on the
market. The new line is logged privately; the cards have not changed.

**Recommendation:** keep it as a logged shadow for now, then decide on the card line. The one thing the test could not
check is how well the live injury list stands in for "who actually played".

## Results

1,021 games with a closing line: 917 in 2025-26 and 104 in 2026-27 (through Nov 23). Lower is better.

| Line | Distance from close (RMSE) | Average miss vs results | 2025-26: close / miss | 2026-27: close / miss | Passes? |
|---|---|---|---|---|---|
| Live line today | 3.07 | 11.42 | 3.13 / 11.533 | 2.48 / 10.458 | |
| **1. Live line + availability** | **2.77** | **11.38** | 2.81 / 11.489 | 2.34 / 10.453 | **Yes** |
| 2. Independent model + availability | 3.33 | 11.51 | 3.35 / 11.556 | 3.14 / 11.057 | No |
| 3. Blend of 1 and 2 | 2.77 | 11.38 | same as 1 | same as 1 | Same as 1 |
| Closing line itself | 0 | 11.08 | 0 / 11.142 | 0 / 10.490 | |

- The blend was free to use the independent model, and the earlier seasons gave it zero weight. So 3 is the same line as 1.
- The gain against the close is solid in 2025-26 (95% range: 0.22 to 0.43 points closer). In 2026-27 it points the same
  way, but 104 games is too few to be sure (0.32 closer to 0.07 further away).
- The gain against results is small: 0.04 points a game, give or take 0.09. In 2026-27 it was 0.005, effectively a tie.

## How much does hindsight flatter it?

There are no past injury reports, so past availability comes from box scores. The same model was scored three ways:

| What the model knows about tonight | Distance from close | Average miss |
|---|---|---|
| Everyone who actually played (hindsight) | 2.43 | 11.27 |
| **Returns and ongoing absences; new absences ignored (used for the pass rule)** | **2.77** | **11.38** |
| Nothing new: copies each team's last game | 2.98 | 11.43 |

About half of the full-hindsight gain (0.34 of 0.64 points) comes from absences that were new that night. Live, the
injury list catches many of those, so the real figure probably lands between 2.43 and 2.77. With no fresh injury news
the model fails the rule, so it depends on the feed. The middle version still uses some hindsight: it knows which
returning players did play.

## Do its gaps with the market win bets? No

Twelve checks (3 lines, gaps of 2+ and 3+, against the opener and the close). None passed the strict bar.

| Gap (line 1) | Record | Win rate | 95% low end |
|---|---|---|---|
| 2+ vs opener | 190-182 | 51.1% | 46.0% |
| 3+ vs opener | 103-92 | 52.8% | 45.8% |
| 2+ vs close | 183-206 | 47.0% | 42.1% |
| 3+ vs close | 106-107 | 49.8% | 43.1% |

The independent model did no better (45.8% to 51.0%). A gap stays something to explain.

## How it works

- A player's value = usual minutes x box-score value per minute above a bench player, from earlier games only. Players
  under 12 minutes a game are ignored.
- Who was missing is taken out of each past line before teams are rated, then tonight's absences are put back in. A
  returning star counts as much as a new injury.
- One new setting was tuned: how many points each unit of player value is worth (0.41, give or take 0.11), using 2024-25
  results only. Anything from 0.2 to 0.4 would also have passed.

## Rule, fixed before the test

A candidate replaces the live line only if, in both 2025-26 and 2026-27, it is closer to the close and its average miss
is no higher, with new absences ignored.

Caveats:
- These two seasons had already been used in the Nov 29 availability research, so they are not completely fresh.
- Past lines and box scores are ESPN-derived research files and are not on any page. The player-value weights were
  learned from them too (2024-25 box scores). Refit them on balldontlie data before this becomes the card line.
- 78 of 5,440 team-games had no player rows; those teams' last known lineup was carried forward.

## Live shadow

`nba_shadow.py` logs "Market + players (shadow)" beside the card line in `projections_nba.csv`. It uses balldontlie only
(player stats, injuries, current rosters). The weekly email compares the two lines once games are graded. Research
code: `nba_stronger_research.py`.

Status at the first build (Dec 6, 3:58 PM ET): player stats, injuries and rosters all loaded, and the NBA page passed the
site check. No shadow line is logged yet: it first loads two past seasons of player stats, one month per build (1 of 14
done). Check the build log for "NBA shadow: 30 teams" once that finishes.
