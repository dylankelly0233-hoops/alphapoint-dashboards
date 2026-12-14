# Model check-in and strategy search (2026-12-13)

Research only. Nothing here changes a model, a card or a strategy. Anything marked "proposal" waits for Dylan's OK.

## Short version

- **No tuning needed in any sport.** Every card line still trails the closing line by a little (as expected), and
  none of the gaps is big or growing. No home/away lean is outside normal noise.
- **No shadow model has earned a switch yet.** CBB v2 is not better than the live CBB model. The NBA availability
  shadow is closer to the close on its first 37 games, but that is far too few, and its results can't be graded here.
- **No new strategy passed.** (Details below.)

How to read "miss": the average number of points (NHL: goals) between a line and the final margin. Lower is better.
"Gap" = our miss minus the closing line's miss; + means the close was better. "±" is one standard error.

## 1. Model health, this season (logged card lines vs results and the close)

| Sport | Games | Our miss | Close miss | Gap | Home lean | Past seasons (walk-forward tests) |
|---|---|---|---|---|---|---|
| NFL | 85 | 9.60 | 9.19 | +0.41 ± 0.25 | +0.4 ± 1.3 | results-only backtest +0.59 (2020-26) |
| CFB | 214 | 11.68 | 11.53 | +0.15 ± 0.23 | -0.9 ± 1.0 | v2 model +0.4 to +1.2 (2017-26) |
| CBB | 1,395 | 9.69 | 9.40 | +0.29 ± 0.08 | +0.2 ± 0.3 | results-only backtest +0.51 (2026-27) |
| NBA | 136 (to Nov 23) | 11.31 | 10.91 | +0.39 ± 0.24 | n/a | results-only backtest +0.64 |
| NHL | 104 (to Nov 23) | 2.105 | 2.094 | +0.01 ± 0.02 | -0.67 ± 0.23 (market -0.62) | results-only backtest +0.03 |

What it says, sport by sport:

- **NFL.** 0.4 points behind the close, inside normal range and better than the long backtest. When we started
  1+ point off the market, the line moved our way 27 of 42 times (64%). The new AlphaPoint model and the card line
  are about equal on the 43 games both were logged (9.88 vs 9.93). No change.
- **CFB.** The best of the five: only 0.15 behind the close. Since our own model went live (Nov 24) it is 0.16
  behind on 80 games, versus 0.4 to 1.2 behind in the past-season tests. The card beat SP+ alone by 0.48 ± 0.25 on
  the 129 games before the switch. Market moved toward us 56% of the time (77 of 137). No change.
  CFB v3 is not logged live yet, so it can't be compared this season (its offseason test passed: 12.96 vs 13.10 on
  the holdout years). It stays planned for the 2027 preseason, as before.
- **CBB.** 0.29 behind the close, and improving as the season goes (first half of games 0.40 behind, second half
  0.17). The market moved toward our number 57% of the time (401 of 699). No change.
  **CBB v2 shadow:** on the 1,066 games both were logged, v2 missed by 9.56 vs 9.50 for the live model, so v2 is
  0.07 ± 0.08 *worse*. Its 2+ point disagreements beat the close 51.4% (289 of 562), live model 51.6%. **Keep v2
  as a shadow; no case to switch.**
- **NBA.** The old blend (to Nov 23) was 0.39 behind the close; the Dec 6 snapshot of all 207 games said 0.26 ±
  0.19. The card has used the market rating since Dec 7. Game results after Nov 23 come from the licensed feed,
  which is only on the cloud build, so the new lines can't be graded on this machine.
  **Availability shadow ("Market + players"):** on the first 37 games, it sat closer to the close than the card
  line (RMSE 2.32 vs 2.72 points). That matches the Dec 6 research (2.77 vs 3.07), but 37 games is far too few.
  **Proposal for Dylan:** keep logging and look again at about 300 games (around mid-January). Switch the
  card only if the shadow is still closer to the close and its miss vs results is no worse.
- **NHL.** Practically equal to the close (0.01 goals behind). Home teams scored 0.67 goals below our line, but
  also 0.62 below the market's, so that's a season-wide home slump, not a model problem. No change.

Not checked here: NBA/NHL results after Nov 23 (feed is cloud-only). The cloud build's daily health check covers them.

### Research Assistant (ra_measure, 296 gap games)

Too few researched games to judge: 59 researched, 237 not. In the second half of the season, 75% of
"unexplained" gaps saw the market move our way (9 of 12), but that's 12 games. Nothing to change; check again
once there are 300 researched games, as already planned.

## 2. Strategy search

**Plan written before any result was seen (2026-12-13):**
1. Re-run the 164 rules fixed on Dec 6 (`new_strategies_research.py`, unchanged: same rules, halves, strict bar,
   luck bar z 2.68 for 164 tests) on all data on this machine. A rule is new only if it now reaches PASSED.
2. Forward check of the Dec 6 "close" rules on games after Nov 19 only.
3. No other new rules this round, so the luck bar stays honest.

**Result: nothing new passed, nothing new is close.** The ideas this season's data could test have already been
tested, and the history files only run to about Nov 20-24 (CBB box scores to Nov 30), so the re-run added very
little: 11 NFL rules gained 1 to 6 games each, and no verdict changed. NBA/NHL/CBB/CFB rows are unchanged.

| Rule | Bets | Hit rate | Low end | z (bar 2.68) | Status |
|---|---|---|---|---|---|
| CBB B1: back the worse last-5 net 3P% team (vs opener) | 1,197 | 54.1% | 51.2% | 2.80 | Passed on Dec 6 already; not new |
| CFB C1: margins below what success rates imply (opener) | 577 | 55.5% | 51.4% | 2.62 | Close: just under the luck bar |
| NBA N15: over when both teams cold from three | 294 | 56.8% | 51.1% | 2.33 | Close: under 300 bets, under the luck bar |
| NFL F5: home underdogs of 7+ (close) | 398 | 55.8% | 50.9% | 2.31 | Close: low end under 51% |
| CFB A5: revenge for last season's 21+ loss (opener) | 592 | 54.7% | 50.7% | 2.30 | Close: low end under 51% |
| CBB A2: fade an 8+ game win streak (close) | 1,032 | 53.1% | 50.1% | 1.99 | Close: low end under 51% |

Forward check: almost no fresh games for these rules yet. The only one with any is NFL F5: 3 of 4 home underdogs of
7+ covered the close since Nov 20 (our logs). That tells us nothing at 4 games.

The other 158 rules failed. Full table: `research_log_new_strategies.csv` (unchanged; this run matched it).

**Nothing to approve for Best spots or the Strategies tab.** Next useful re-check: after the CFB bowls and NFL
week 18 (early January), when the history files have been refreshed. CFB C1 is the one to watch; it needs a z of
2.68 and is at 2.62.
