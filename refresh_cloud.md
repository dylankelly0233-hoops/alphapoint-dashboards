# Cloud refresh: Injury Wire + Research Assistant (runbook for Claude cloud routines)

Moved to the cloud on 2026-11-21 so the runs don't depend on Dylan's laptop being on. The website is built by GitHub
Actions every hour, and each build publishes the inputs these runs need (`injury_candidates_{sport}.json`,
`gap_candidates_{sport}.json` and `BUILT_AT.txt`) on the repo's `data` branch. This run reads those files, does the two
jobs a script can't do (curating the Injury Wire and the Research Assistant), and pushes the results to `main`, which
starts a new build. **Don't edit code, and don't run the dashboard scripts** (they need API keys and caches this
machine doesn't have).

**Laptop runs and cloud runs both exist (Dylan, 2026-11-21).** The laptop runs the same jobs about 30 minutes before
each cloud run, with full web access, but only when the laptop is on. Always run when you fire; never skip. Check the
`generated` times of `injury_wire_{sport}.json` and `gap_notes_{sport}.json` on `main`:
- **Updated within the last 90 minutes** (the laptop just ran): do a **re-check**. Keep its work. Search for news since
  that time (late scratches, status changes, line moves), and fill every gap it left: flagged games without a verdict,
  `swings_to_explain` entries without a sentence, and watch teams in flagged games with no Rating watch check. Update
  `generated` only if you changed something.
- **Older** (the laptop was off): do the **full** run below.

**Your network is open** (Dylan switched the cloud environment to Full access on 2026-11-23). Research the way a
careful reporter would:
- **Open the source itself** with WebFetch: the official report first (NFL team injury reports, the NBA official
  injury report, conference availability reports, team announcements), then the team site or a named beat writer,
  then national outlets (ESPN, CBS, Yahoo, Rotowire, On3, 247Sports, SI, The Athletic summaries). Read the page and
  cite its own URL and date.
- Search in `extended` mode when a standard search comes back thin, with specific queries: player name + team +
  opponent + "status" or "availability report", and the date. Search the exact headline title from the candidates
  file to find the article itself.
- **Never cite a news.google.com link**: open it or search the headline to reach the publisher's page, and cite that.
- If a site still refuses (a paywall, a bot check), don't try to get around it: use another source, or say only what
  the search result's summary states.
- Cover every flagged game, every swing and every watch team, as the runbooks require.

**Published sports only (Dylan, 2026-11-29, to cut Claude usage):** NFL, CFB and CBB. NBA and NHL gaps are handled by the catch-up run only
(refresh_catchup.md) and EPL shows "coming soon", so don't research them in a scheduled run, even if an older prompt says `cbb+nba`: treat that as `cbb`.

Your prompt names the **sport** (`nfl`, `cfb` or `cbb`) and the **mode**:
- `daily`: the morning run.
- `evening`: the extra run after injury / availability reports. New injury news is the priority. Re-research every
  gap in the candidates file, not just new ones: a verdict can change once a player is ruled out or cleared.
- `late`: the 4 PM basketball check. Start from the existing wire and notes and focus on what changed today.

**DIR** below means the repository root (your working directory). All times are Eastern: get the current time with
`TZ=America/New_York date '+%Y-%m-%dT%H:%M:%S%:z'`.

## 1. Sync and get the inputs
```
git checkout main && git pull --rebase
git fetch origin data
cat <(git show origin/data:BUILT_AT.txt)
for f in injury_candidates_SPORT.json gap_candidates_SPORT.json; do git show origin/data:$f > $f; done
```
These files are git-ignored on `main`; never commit them. If `BUILT_AT` is
more than 3 hours old, carry on but add the warning `  ! inputs are N hours old` to the report.

## 2. Injury Wire
Follow `refresh_injury_curation.md` for each sport, writing `injury_wire_{sport}.json`.
- In `late` mode follow the step 3 differences in `refresh_cbb_late.md` (start from the existing wire if its `week`
  matches, up to 8 extra searches for teams playing today).

## 2b. Bowl opt-out sweep (CFB only, Dec 7 to the title game; Dylan, 2026-12-21)
Bowl gaps are mostly opt-outs and transfers, and they are announced weeks early, so one sweep covers every bowl team at once
instead of a search per team. In `daily` mode, run it when `bowl_opt_outs.json` is missing or its `checked` is more than 3
days old:
- Open one or two current opt-out trackers (search "bowl opt-out tracker <season>", the date in the query; CBS Sports,
  On3, 247Sports or ESPN articles; skip paywalled pages and anything from another season). If a tracker covers transfers
  too, use it; otherwise one more page for transfer portal entries of starters on bowl teams. About 2-4 page reads in all.
- Keep players on teams in `gap_candidates_cfb.json` (bowl and playoff games, any date). Team keys are the school names
  exactly as in that file's `home` / `away`.
- Write `bowl_opt_outs.json`, replacing the file:
  `{"season": 2026, "checked": "<now, ISO with offset>", "sources": [{"source": "...", "url": "..."}],
    "teams": {"Texas": [{"player": "Full Name", "pos": "QB", "why": "draft|portal|injury|other", "starter": true,
                         "source": "CBS Sports", "url": "https://...", "date": "YYYY-MM-DD"}]}}`
  `starter` = a key player: he started most of the team's games, or the tracker leads with him (its headline absences for the
  game); when unsure, `false`. The write-up names key players first. `why` "other" = ruled out, ineligible or left the team.
  Leave out long-term injuries (the ratings already reflect games he missed), "watch" / "TBD" / "active for bowl" entries, and coaches
  (coaching_changes.json covers them). Only players a source says are opting out, have entered the portal or won't play in the bowl: no rumors, no
  "considering". Keep every player from the previous file unless a source says he will play after all.
- In any mode, add an opt-out you come across while researching a game (with its source), and update `checked` only after a
  full sweep.
The site shows these on the bowl cards and in the Research Assistant's summary, and the candidates file carries them as
`opt_outs`, so the notes need not repeat the list: say what the absences mean for the game.

## 3. Research Assistant
Follow `refresh_gap_research.md` for each sport, writing `gap_notes_{sport}.json`. Read the Injury Wire you just
wrote: it is newer than the `injury_wire` items inside the candidates file. Coaching changes are a required check: read and
update `coaching_changes.json` ("Coaching changes" in that runbook). Games whose `total.gap_flag` is true also need
`total.why` ("Total points" in that runbook): read `total_model` first, so you know what our total is and isn't built on.

## 4. Check, then push
Run `python3 note_check.py --since 3` and fix what it lists until it says `ALL CLEAR` (see refresh_gap_research.md).
```
git add injury_wire_SPORT.json gap_notes_SPORT.json coaching_changes.json reports/last_refresh_SPORT.md
git add bowl_opt_outs.json 2>/dev/null   # CFB, when the sweep ran
git commit -m "SPORT MODE refresh (cloud)"
git pull --rebase && git push origin main
```
(Use the session's own git author.) If nothing changed, that's
fine. If the pull hits a conflict, `git rebase --abort` and report it. If the push to `main` is refused, report the
exact error and stop: don't push anywhere else.

## 5. Report
Write `reports/last_refresh_{sport}.md` (create the folder if needed; the root-level
`last_refresh_*.md` files are the laptop's and are git-ignored) (do it before step 4 so it is in the same commit). Line 1
`Date: YYYY-MM-DD HH:MM` (Eastern), line 2 `Status: pushed` or `Status: failed — <reason>`, then up to 5 lines: the
week, the inputs' build time, the number of Injury Wire items and the top 1–2 movers, the Research Assistant line from
its runbook, whether this was a full run or a re-check of the laptop's run, and any warnings. The cloud daily digest
(12:20 PM, `refresh_digest_cloud.md`) reads it. In `late` mode, keep the morning report's lines and add what changed. In a re-check, keep the laptop report's facts and add what you changed.

Finish every run with the same lines as your final message.
