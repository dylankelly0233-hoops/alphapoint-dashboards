# Research Assistant hourly catch-up (runbook for the Claude cloud routine)

Dylan, 2026-11-22: "for a real website we need to not have a day lag at any given point". The scheduled runs research
everything at fixed times; between them, new lines get posted and lines move, so new gap games and swings appear with
no note. Since 2026-12-01 this run has no fixed schedule: after each hourly build, `ra_trigger.py` runs gap_todo and fires
this routine through its API trigger only when there is new work (pre-game checks right away, other items at least
110 minutes apart; it replaced the 2-hourly schedule, which mostly started up with nothing to do). It researches **only what is missing**, for NFL, CFB,
CBB, NBA and NHL (NBA and NHL: only the items gap_todo lists, see "NBA and NHL" in refresh_gap_research.md). The pre-game check still reaches every game: it lists games starting within 2 hours. When there is nothing to do, stop right away, without committing.
**Don't edit code, don't run the dashboard scripts, and send no email.**

All times are Eastern: `TZ=America/New_York date '+%Y-%m-%dT%H:%M:%S%:z'`.

## 1. What is missing?
```
git checkout main && git pull --rebase
git fetch origin data
mkdir -p /tmp/in && for s in nfl cfb cbb nba nhl; do git show origin/data:gap_candidates_$s.json > /tmp/in/gap_candidates_$s.json; git show origin/data:injury_candidates_$s.json > /tmp/in/injury_candidates_$s.json; done
python3 gap_todo.py --dir /tmp/in
```
If it prints `NOTHING TO DO`, finish with the single line `Catch-up: nothing new` and stop.

## 2. Research only those items
For each sport with work, read `refresh_gap_research.md` (the rules, sources, verdicts and JSON format) and the
sport's current `injury_wire_{sport}.json`, then use `/tmp/in/gap_candidates_{sport}.json` for each game's details:
- **gap**: write the game's `verdict`, one-line `why`, `story` (the summary's news part, see "The summary"), `numbers`, `sources`, `reasons` (and `returning`) in the
  standard card format the runbook describes (`why` is required: it is the sentence on the card).
- **Totals, for any NFL, CFB or CBB game you touch here**: if its `total.gap_flag` is true, also write `total.why` ("Total points" in
  the runbook) from what you already found. No run starts for a total alone.
- **nowhy**: the game is researched but has no one-line `why`, so the card shows a detail sentence instead of an
  answer. Write the `why` from the existing `reasons` (plain-language rules in the runbook; re-check the news only if
  the reasons look out of date), add `numbers` and `sources` if missing, and stamp `checked`.
- **swing**: write the one sentence in `games[<gid>].swings[<team>]`.
- **stale**, NBA / NHL: those teams play today and need their game-day team news ("NBA and NHL" in the runbook).
- **injuries**, NHL: the team has its goalie news but no `injuries` text. Open an injury page (Daily Faceoff's goalie page
  doesn't list them) and write it, "None reported." when the page shows nobody out. An NHL `stale` team needs it too.
- **stale**, other sports: re-check those teams' Rating watch for news since the notes were written (scratches, returns, status
  changes); update, add or remove their items. Stamp `checked` on every listed team, adding an entry for a team that has
  none, even when there is no news: the game card reads it.
- **outdated**: a Rating watch item written for an earlier game (an open status from before the team's last game, or the
  wrong opponent). The card hides it. Find the player's status now (did he play last game?), then rewrite the item for the
  game coming up with the new source and `date`, or delete it. Never just re-stamp it. One look per team; delete it if you find nothing.
- **audit** (fact-check flags from `note_audit.py`, which GitHub Actions runs twice a day against the nflverse / CFBD / CBBD results): the
  sentence at `where` in `gap_notes_{sport}.json` has a score, record, named result or games-missed count that
  couldn't be confirmed. Check it against `reports/scores_{sport}.csv` or the player's game log on the team's site (see "Verify every result"
  in refresh_gap_research.md). Wrong: fix the sentence or remove the number. Out-of-date count: re-count it. Correct
  but the checker can't see it (a conference or "since" record, a goalie's record): add the exact number, e.g. `"7-0"`,
  to that entry's `"verified_numbers"` list so it isn't flagged again. Stamp `checked` either way.
- **final** (the pre-game check, first priority when a game starts soon): for each listed game, check the latest
  official status for both teams (the NFL inactives, the NBA official injury report, the conference availability
  report, the NHL team's confirmed starting goalie and lineup, the Premier League confirmed XI an hour before kickoff,
  a coach's pre-game note). Confirm every Rating watch item and reason on the card is still true: update a
  player's status if it changed, remove what no longer applies, add a late scratch or a surprise return. Re-read the
  verdict: change it if the news changed. Then stamp `checked` on the game entry and both team entries, even when
  nothing changed.

**Coaching changes:** before you write about a team, look in `coaching_changes.json` and follow "Coaching changes" in
refresh_gap_research.md (NBA and NHL depend on this run to keep their part of the list current).

**Stories:** after any change to a game or team entry, re-read that game's `story` and update it so it still matches.

Every entry you touch gets `"checked": "<now>"` (see refresh_gap_research.md): that stamp is the "Last verified" time
the card shows.

Work biggest gap first. Follow the research notes in `refresh_cloud.md`: open the official report or the
publisher's page itself and cite its own URL, never a news.google.com link.

**Edit, don't rewrite**: load the current `gap_notes_{sport}.json`, change only the entries above, keep every other
game and team exactly as it is, and set `generated` to now.

**Before you push, run `python3 note_check.py --since 3`** and fix what it lists until it says `ALL CLEAR` ("Before you push" in
refresh_gap_research.md). When news changed, write the game's `update` line too.

**Then run `python3 gap_todo.py --dir /tmp/in` again.** Finish anything it still lists, once; what you can't
settle after that goes in the report.

## 3. Push
```
git add gap_notes_*.json coaching_changes.json
git commit -m "Research Assistant catch-up (cloud)"
git pull --rebase && git push origin main
```
If the pull hits a conflict (a scheduled run pushed the same file meanwhile): `git rebase --abort`,
`git reset --hard origin/main`, redo step 2's edits on the fresh files (your research is still in this conversation),
and push again. If the push to `main` is refused, report the exact error and stop.

## 4. Report
One or two lines: per sport, gaps researched (verdict counts), swings explained, teams re-checked, pre-game checks
done (and what changed); or
`Catch-up: nothing new`.
