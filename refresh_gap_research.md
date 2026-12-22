# Research Assistant (runbook for scheduled Claude runs)

Two jobs, both shown on every game card under **Research Assistant** with the time you researched:
1. **Rating watch** for every team on the slate: news from this week **or earlier weeks** that could make our rating of a team too high or too low right now, even when our line agrees with the market.
2. **Why the market differs**, for every game where our line is far from the market (`gap_flag` true).

Used by every NFL run (daily 10 AM; Mon/Wed/Thu/Fri 5 PM; Sunday 11:45 AM), every CFB run (daily 9 AM; Thu/Fri/Sat 6 PM), the basketball runs (11 AM and 4 PM daily: NBA and CBB) and the 11 AM NHL and EPL steps, after the Injury Wire step, with sport = `nfl`, `cfb`, `nba`, `cbb`, `nhl` or `epl`. Each run starts from the previous notes and re-checks them, because statuses change. Don't edit code.

**Input:** `DIR\gap_candidates_{sport}.json`, written by the dashboard script you just ran.
- `watch_teams`: the teams to cover in the Rating watch.
- `games`: each game has our line (`ours_text`, `ours`) and the market's (`market_text`, `market`), both as home margins (positive = home favored), the `gap` (ours − market), `gap_flag` (true = far enough from the market to research why), `we_like`, the opener, each rating source's line (`sources`), weather, the curated Injury Wire items for both teams (`injury_wire`), and each team's recent `history` against the market: `higher` / `lower` = in how many of its last `n` games our line was 1+ point higher / lower on that team than the market, `avg` = the average gap, `swing` = how far today's gap moved from that team's previous game.
- `market_trend` (NFL, CFB, CBB; Dylan, 2026-12-21), per team: `last3` = how many points higher the market's closing lines
  rated the team than our line did, averaged over its last 3 games (negative = lower), and `prev3` = the same for the 3
  games before. When `last3` points the same way as tonight's gap, the market already saw the team this way: the gap is
  not this week's news, so look for what happened before those games (an injury, a quarterback change, a coaching change).
  When `last3` moved a lot from `prev3`, find what changed between them. The card writes the numbers; you explain why.
- `rest` (Dylan, 2026-12-21), per team: NFL `days` since its last game (our NFL line **already counts rest**, so rest never
  explains an NFL gap); CBB `rest` = days off and `third_in_5`; CFB `last` (date of its last game) and `days`. Our college
  lines do **not** count rest or layoffs. Mention it in the `story` only when it is part of the explanation (a bowl team off
  four weeks against one that played its conference title game; a third game in five days). The card already writes the facts.
- The previous `DIR\gap_notes_{sport}.json` (if any): keep what is still true, update what changed, drop what no longer matters.

**Output:** `DIR\gap_notes_{sport}.json`, replacing the file. `generated` is the current time with the Eastern offset.

**`checked` stamps (Dylan, 2026-11-22: "an absolute must").** Every game entry and every team entry you look at gets
`"checked": "<now, ISO with offset>"`, **even when you found nothing new and changed nothing**: it means "verified as
of this time". The card shows the latest stamp as "Last verified Sun 6:40 PM ET". A team you checked and found nothing
for still gets an entry: `{"watch": [], "checked": "..."}`. Never copy an old stamp forward on something you did not
re-check.

```json
{"sport": "nfl", "generated": "2026-11-20T10:15:00-05:00",
 "teams": {
   "<team key, as in home / away>": {"checked": "2026-11-20T10:15:00-05:00", "watch": [
      {"direction": "too_low", "since": "2026-11-02",
       "text": "QB Caleb Williams missed Weeks 7-9 (Bears went 0-3) and returned in Week 10; our ratings still carry those three games.",
       "source": "ESPN", "url": "https://...", "date": "2026-11-12"}]}},
 "games": {
   "<gid>": {"checked": "2026-11-20T10:15:00-05:00", "verdict": "explained",
             "why": "One line, under ~140 characters: why the market is where it is.",
             "story": "Two to four sentences: the news, who it helps, what to watch (see 'The summary').",
             "basis": "official", "update": {"text": "Andrew Van Ginkel is out for Thursday.", "at": "2026-11-20T10:15:00-05:00"},
             "total": {"why": "One or two sentences: what our total can't know about this game (see 'Total points')."},
             "numbers": {"injury_pts": {"<team name>": 1.5}, "gap_left": 1.0},
             "sources": [{"source": "NFL.com", "url": "https://...", "date": "2026-11-19"}],
             "reasons": [{"text": "...", "source": "ESPN", "url": "https://...", "date": "2026-11-19"}],
             "returning": [{"team": "...", "player": "...", "text": "...", "url": "..."}],
             "swings": {"<team key>": "One sentence: what changed since its last game, with the source."}}}}
```

**The summary (Dylan, 2026-12-08: a short written summary instead of lists).** A card's Full details is now one summary of
about 5-7 sentences. The build writes every sentence with a number in it, live: our line, the market, the gap, injury
points, what they leave open, the backup-quarterback note, the line move. You write the news part, `games[<gid>].story`:
- **Two to four short sentences, 70 words at most**, that read as one paragraph: the news that matters most and which team
  it helps or hurts; the next most important thing, usually on the other team; last, what to watch before the game, if
  anything. Plain-language rules below apply.
- **No lines, gap sizes, point values or "still unexplained"**: the build adds them around your text. Don't repeat it.
- **Write it like a beat writer, not an injury report (Dylan, 2026-12-21: "like normal write-ups from professional sports
  journalists: clear, concise, easy to consume").** The reader wants to know why our number and the market's differ.
  - **Order:** first sentence = the one thing that matters most for this game (usually a quarterback or the biggest absence),
    stated as news with its effect. Then the next thing, usually on the other team. Last, what to watch, only if something is
    still undecided. Rank by impact, not by team or by report order.
  - **Group the small stuff.** Name at most four players in the whole story. Starters worth little on their own go in one
    phrase: "Houston is also without two guards and a pass rusher" or "Tampa Bay is missing three starters, led by safety
    Antoine Winfield Jr." Leave out backups and depth players.
  - **Say who it helps once per team,** in the sentence with the biggest news, not after every clause. Never "which hurts X"
    twice in one story.
  - **Active, specific verbs:** "starts", "returns", "is out", "was limited all week". Vary how sentences open; don't start
    two in a row with the same team name.
  - **No filler or hedging chains:** no "it is worth noting", "the thing to watch", "a backup-level change", "check his
    status before kickoff" (the card already says when it was checked). One "likely" at most.
  - Not (an injury list): "Saints quarterback Tyler Shough (shoulder) is inactive, so Spencer Rattler starts, which hurts New
    Orleans. Buccaneers safety Antoine Winfield Jr., running back Bucky Irving and tackle Justin Skule are inactive, which hurts
    Tampa Bay. Saints receivers Bryce Lance and Barion Brown and linebacker Pete Werner are also inactive."
  - Write: "Spencer Rattler starts again for New Orleans with Tyler Shough out (shoulder), and the Saints are also without
    two receivers and a starting linebacker. Tampa Bay is shorthanded too, missing safety Antoine Winfield Jr., running back
    Bucky Irving and a starting tackle."
- **`why` must match the verdict.** `partly`: end with "Part of the difference is still unexplained." `unexplained`: say
  what you checked found nothing ("We found no news that explains the difference."), never "Part of ...". `explained`: no
  "unexplained" at all. And the `why` must explain: "Packers tight end Tucker Kraft is out, but Green Bay is still a big
  favorite" says nothing about the gap.
- Good: "Patriots quarterback Drake Maye is out with a broken leg, so backup Tommy DeVito starts again. That hurts New
  England. Vikings pass rusher Andrew Van Ginkel hurt his shoulder Sunday, and his status for Thursday is the thing to watch."
- **Plain sentences (Dylan, 2026-12-11).** One player per clause, each with his status now: "X is out for the season (knee); Y is out with a foot injury", never "X is out, after Y (foot)". Say who is out *now*, not the order they got hurt, and don't pack stats, dates and statuses into one sentence.
- **Write one for every game with a verdict, and for every NFL, CFB and CBB game where either team has a rating-watch
  item, even when our line agrees with the market** (Dylan: readers still need the news there). Create the game entry if it
  has none; it can hold only `story` and `checked`. No extra searches: write it from what you already found. NBA and NHL:
  gap games only (the build uses `tonight` for the rest).
- **Whenever you change a game's `why` or `reasons`, or a `watch` / `tonight` item of a team in it, re-read its `story` and
  update it**, catch-up and pre-game checks included. The card shows the story in place of those items.
- **`basis`, required with every `story`: how sure is its main news?** (Dylan, 2026-12-08) `official` (an official injury or
  availability report you opened), `team` (the team or coach said so), `reported` (a reporter or outlet says so),
  `unclear` (not decided yet, or sources disagree). Pick the lowest that fits. The card shows it in words. Match it in the
  story too: "is out" only for official / team; "is expected to miss, according to ..." for reported.
- **`update`, only when something changed since the last note**: one sentence under 20 words, plus `at` = when you wrote it. The
  card leads with it ("New today: ..."). A player ruled out, cleared, back at practice, a coach's decision. Not a re-check with
  no change, and not news that was already in the note. Leave an older `update` alone; the site drops it when it is old.
- **Quarterbacks (NFL):** use `qb.straight_starts` and `starts_in_last_8` from the candidates. Never count starts or write "out since Week N"
  from memory or an article: the checker compares them with the game records. Coming on in relief is not a start.
- **Two facts in one summary must make sense together.** When you re-check a `watch` item, rewrite it for the game coming up:
  never leave "his status for Florida" on a card for Georgia, or a trail of "still no update as of Dec. 5".
- `swings`, `reasons` and `watch` are still written as before; `sources` are listed under the summary.

**Standard card format (Dylan, 2026-11-30; the block itself was replaced by the summary above, the fields stay).** Each researched game shows one tight block: verdict · one-line `why` ·
the numbers · sources · last verified, with `reasons` folded under "Details". Fill it like this:
- `why`: one plain line a bettor reads in five seconds. **Required on every game entry with a verdict** (it is the
  sentence on the card's front; without it the card falls back to a detail sentence). Replaces `summary`.
  When part of the gap is unexplained, end with "Part of the difference is still unexplained." (no number: it goes out of
  date when the line moves).
  **Never restate a line or the gap's size** (Dylan, 2026-12-06): no "The market has the Bills −8.5; our line has
  −4", no "covers the 2.7-pt gap", no line moves ("rose from −4.5 to −6.5"). The card shows our line, the market and
  the edge right above the `why`, live, while the note's numbers go stale and then contradict them. Say what explains
  the gap: "Backup quarterback Tommy DeVito starts for the injured Drake Maye, and two other starters are out. Part of the
  difference is still unexplained." The build strips line-quoting clauses anyway.
  **Our line never includes the backup-QB adjustment** (since 2026-11-30 it is shown only as a proposed adjustment).
  The build says so on the card, with the size (about 2.5 points in general, more or less case by case), so just name who
  starts and why. Never write "our line counts [backup]" or that our rating already reflects him. Only when the regular is
  coming BACK may you say "our rating fell after [result] in [backup]'s start" (Dylan, 2026-11-30, LAC @ TB).
- `numbers.injury_pts`: points each team is weaker by from the absences you counted (from `injury_pts` / the
  `[worth ≈X]` values / `player_values`; omit a team at 0). `numbers.gap_left`: your estimate of the points of our
  gap still unexplained after everything you found (0 when fully explained). Omit a number you can't size.
- The Pinnacle move is drawn on the card by the build from live data, so don't put it in `numbers`; explain it in `why`.
- **The build pre-fills the numbers** (2026-11-30): candidates carry `injury_pts` (CBB: out/doubtful player values;
  NFL: a backup QB at our proposed QB adjustment, plus non-QB starters newly out/doubtful/IR on this week's official report at the measured position values),
  `injured_counted` (who is in them) and `gap_after_injuries`, and the card already shows "injuries ≈X · gap after
  injuries ≈Y" before you write anything. Don't recompute them: judge them. Write `numbers.injury_pts` only to correct
  the build (a player it missed, or a star worth more than his position's floor), and always write `gap_left` (your
  read after everything, which replaces the build's "gap after injuries").
- `sources`: the 1-3 best links (most official first), each with `source`, `url`, `date`.
- `reasons`: the detail sentences, as before (at most 3).

**Plain, accurate language (Dylan, 2026-11-30).** Write `why`, `reasons`, `swings` and rating-watch text for a reader
who is new to the site and knows nothing about how our model works. Every sentence must be true and make intuitive
sense on its own.
- **Say what moved, by how much, and why, then tie it to the gap.** Candidates carry `rating_change` per team (our
  rating `from` → `to` between two dates, in points; only when it moved 0.5+). Use it:
  "Our Chargers rating fell 2.3 pts after the 35-10 loss in Uiagalelei's first start. If Herbert starts, that one game
  likely makes us too low on the Chargers, which could explain part of the 3.5-pt difference."
- **Describe our model only with facts the candidates give you** (`qb.in_our_line`, `rating_change`, `injury_pts`,
  `history`). Never guess at what our line "counts", "assumes" or "includes". Our ratings come from past results; news
  changes our line only after games are played.
- **Spoon-feed it (Dylan, 2026-12-07: "something that anyone can easily decipher").** Picture a friend who watches a few
  games a year. After one read they should know what happened and which team it helps.
  - Short sentences, about 20 words at most. Lead with the news, then say what it means: "Star quarterback Lamar Jackson
    is out, so the Ravens are weaker than usual." Every `why`, swing and rating-watch item says which team is helped or hurt.
  - **Always say a player's team (Dylan, 2026-12-13: a reader may not know who plays where).** Every player gets his team,
    position and full name the first time: "Pistons center Paul Reed", "Ravens quarterback Lamar Jackson", never a bare
    "Reed is out". Later in the same note, keep the team whenever players from both teams appear ("the Pistons' Reed").
  - Full name and spelled-out position the first time: "left tackle Charles Cross", not "LT Cross". "QB" is fine;
    "injured reserve", not "IR"; "points", not "pts"; "about", not "~" or "≈".
  - Say what a status means when it matters: "questionable (may or may not play)".
  - Leave out what doesn't change the reader's picture: long lists of backups, practice-by-practice history, report names.
    Name at most three players in a `why`.
  - Not: "Simmons (Texas) is reported cleared; Baker, Frazier and Bobo are still game-time calls and Goosby is out."
    Write: "Texas gets its best pass rusher, Colin Simmons, back, which helps the Longhorns. Both teams have starters who
    may not play."
- **Plain words, no shorthand.** Team names, not abbreviations ("Buccaneers −6.5", not "TB -6.5"). "Our line" and
  "the market's line", not "ours" / "mkt". No betting jargon (steam, sharp money, fade, priced in, juice): say what
  happened ("the line moved from Buccaneers −4.5 to −6.5"). Say "still unexplained", never "left".
- **One idea per sentence, one hedge at most** ("likely", not "may possibly perhaps"). Points to one decimal at most.
- **Don't overclaim.** Say "could explain part of" unless the numbers show it covers the whole gap.

**Who played vs who plays now (NFL, Dylan, 2026-11-30; research only, our line is not changed).** Our ratings come from
results, so a game played without a starter moves the rating as if the team were whole. Candidates carry
`recent_games` per team: `games` (last 3, newest first: result, opponent, `qb` who started, `missing` = regular
starters who didn't play, `rating_change` = how far that game moved our rating, when known) and `missing_now` (each
missing player once, with `pos` and `status_now` from this week's report). For every game you research and every watch team, check:
- Did a recent result come with a different lineup than this week's (a backup QB, two linemen out, a star back now)?
  Then that result is a poor guide to this week's team: say so, and say which way it pushes our rating.
- **Lead with the explanation, then the number** (Dylan: the explanation is more powerful and easier to understand).
  Good: "The Chargers lost 35-10 to New England with Uiagalelei at QB while Herbert was out; that loss dropped our
  rating 2.2 pts. If Herbert is back, we are likely too low on the Chargers."
  Not: "Rating change −2.2 in Week 12 (QB DJ Uiagalelei)."
- `status_now` is the official report as of the build; check the latest news before saying who plays. A starter "not on
  this week's injury report" may also have been released or traded: verify before calling him healthy.
- **College basketball** (same idea, 2026-11-30): `recent_games` has the same shape: `missing` = players averaging
  20+ minutes who didn't play; `missing_now` gives each one's `mpg`, `value` (points per game the team loses without
  him, an estimate) and `status_now` from the Injury Wire. Many teams play 2-3 times a
  week, so one game without a starter moves the rating less, but several in a row add up: say how many games he
  missed. "Not on the Injury Wire" means we have no news, not that he is healthy: check before saying he plays.
  Example: "Syracuse beat UAlbany without Garwey Dual (24 minutes a game); if he is back, Syracuse is a bit stronger
  than its recent results."
- **College football** (2026-11-30): same shape, but college football has no snap counts, so `missing` comes from stat
  lines: the team's main QB, main runner, top 2 receivers and top 3 tacklers, with `role`; `qb` is who threw the most
  passes. No stat line usually means he didn't play, but a receiver can play without a catch: verify before saying he
  was out. Offensive linemen aren't covered. Bowl season: opt-outs, transfers and coaching changes matter most, so
  check them for every team even when nothing is missing. Start from `opt_outs` (the bowl opt-out sweep, per team: player,
  position, why, starter, source); the card already lists them, so the `story` says what they mean (who replaces the
  quarterback, a whole unit thinned out), not the list again. A bowl with `market` null has no line yet: check both teams
  for the Rating watch, but write no game entry.

## 1. Rating watch (every team in `watch_teams`)
Our ratings (our own models) are built from **past results**. Since 2026-11-24 only NFL and college basketball are published, and they no longer use TeamRankings, nfelo, Sagarin, Torvik, SP+ or Haslametrics: never name those sources in a note. They go wrong when the team that played those games is not the team taking the field now. For each team, look back over this week and the previous 4-6 weeks (whole season for long absences) and list anything that makes the past results a poor guide to the team today:
- **A key player missed games and is back** (ratings built through his absence: `too_low`). Say how many games he missed and when he returned.
  **Who's back is a required check for every team, not an afterthought** (Dylan, 2026-11-22: nearly all items were
  `too_high`; returns are where ratings are most wrong). For each team ask: who missed games this season and is now
  active, probable or practicing fully? Who returns from suspension? Use the Injury Wire's RETURNING items, the official
  report's status changes (out → questionable → active) and box scores (a starter's minutes back to normal).
- **A key player is newly out or limited** for this game or recently (`too_high`). QB first, then other key starters, clusters (several linemen, several guards).
- **Played well or badly with a player who is now gone** (trade, season-ending injury, suspension).
- **Coaching or system change**: a firing, interim coach, coordinator change, a new starting QB (`unclear` unless the direction is obvious). Coaches: see "Coaching changes" below, a required check.
- **Results that flatter or hurt the rating**: a run of games against backups, garbage-time blowouts, a stretch played without its starting goalie / point guard / QB.
- For basketball: a star resting on back-to-backs, minutes restrictions, a rotation change.

Each item: `direction` = `too_low` (our rating likely understates the team now), `too_high` (overstates it), or `unclear`; `since` = when it started; one sentence of plain text naming the player or event, the games affected and the dates; and a source link and date. At most 3 items per team, the ones that move a rating most. Leave a team out entirely if nothing meaningful turned up. Don't repeat routine questionable tags with no effect.

Rough sizes (point spread) for judging what is meaningful: NFL starting QB 4-7 pts for a top QB, 2-4 for an average one; CFB starting QB 3-7; an NBA star 3-6; a CBB leading scorer 2-4; other single starters 0.5-1.5 (NFL: use the measured values below); several starters in one unit 2-3; interim coach 0-2.

**NHL and EPL are in goals** (`unit` = `goals`; `ours` / `market` / `gap` are expected goal margins, positive = home; `ours_text` / `market_text` are win probabilities, and EPL's include the draw). Rough sizes: NHL starting goalie vs backup 0.2-0.4 goals (our line assumes each team's usual mix of goalies); an NHL top-line forward or No. 1 defenseman 0.1-0.2; EPL first-choice striker or keeper 0.15-0.3; another single starter 0.05-0.15; a new manager 0-0.2. NHL sources: the team's own injury and lineup announcements, the coach's morning-skate quotes, Daily Faceoff starting goalies. EPL sources: the manager's pre-match press conference (usually two days before), the club's official team news, the Premier League's injury page; the confirmed XI comes an hour before kickoff. EPL schedule spots to check: a European midweek game, an international break, a cup game, three games in a week.

## NBA and NHL (2026-12-06): every team on game day, then the big gaps
Our NBA and NHL lines come from the market itself: the closing lines of each team's recent games plus final scores,
newer games counting more. So `ours` is where the line would be **if nothing had changed**, and a gap asks one
question: **what changed since these teams' last few games?** Keep usage low:
- **Team news, every team `gap_todo.py` lists as `stale`** (Dylan, 2026-12-06: news on all games, like NFL). Work
  league by league, not team by team: one or two pages cover a whole slate. NHL: NHL.com's projected lineups / status
  report for the day, then Daily Faceoff's starting goalies. NBA: the official injury report, plus `what_changed` and
  `injury_wire` in the candidates. Search for a single team only when those pages raise a question (about 6-10 page
  reads for both leagues together). Write in `teams[<key>]`:
  `"checked": "<now>", "tonight": {"gid": "<gid>", "text": "...", "new": "...", "source": "...", "url": "...", "date": "..."}, "watch": [...]`
  - Never copy a `what_changed` status into a note ("played the last game"). `back` there means he is playing now but missed
    some earlier games our line is based on; he may have returned a while ago, so don't call him "back tonight". The build says it.
  - `tonight` is **required for every team**, one or two short sentences: key players out or questionable, who is back,
    and for NHL the expected goalie and whether he is confirmed. Nothing to report: "No new absences on the injury report."
    Replace the previous game's `tonight`.
  - **Keys are the team codes** in the candidates' `home` / `away` (`CLE`, `WPG`), never the team names. Run `date` for
    every `checked` stamp; never guess a time.
  - NHL: also `"goalie": "Jordan Binnington", "goalie_status": "confirmed"` (or `expected`). The build works out whether
    he is the usual starter, so don't call a goalie a backup yourself. It also writes who starts, the usual starter
    and the backup in plain words on every card, so a `story` only adds why (hurt, resting).
    A goalie out for weeks is not news and does not explain a gap, even a star: the starter is whoever leads `goalies` in games.
  - NHL: also `"injuries": "Connor Bedard (since Nov 12) and Ryan Greene are out; Bowen Byram is day-to-day. Frank Nazar is back."`:
    the injuries from `text` alone, no goalie news unless he is hurt (it is the card's Injury check row). The build sizes each
    skater from this text, so use full names, put out / day-to-day / back in separate clauses, and add `(since Nov 12)`,
    the date he got hurt or last played, whenever the page shows it (no extra search for it). Nobody out: "None reported." Leave it out if you
    found no injury page for the team.
  - NHL injuries need their own page: the goalie page doesn't list them. Every game gets them, late games included.
  - The reader sees `text`: write about the team, never about your search ("not confirmed", "the page I read"). If one
    page has nothing on a team, open another, or use `injury_wire`. A team playing yesterday doesn't tell you which
    goalie played: don't say so.
  - `new` (optional, under ~110 characters, on the front of the card): what is changing in this game that our line could
    be missing. The build already adds NBA absences, returns and questionable players, NHL goalie changes and games
    on back-to-back nights, so leave those out. Use it for: **NHL** key skaters newly out or **newly back** (check both
    equally), only when a source shows he missed 3 games or fewer (newly out) or is back within the last 3 games;
    **NBA** a first game back after missing the whole season; either league: a trade or a new coach. No date or game
    count in the source = not `new`. Facts only: no side, no advice.
  - `watch`: only a real reason our rating is off now (a new absence, a return, a trade, a coaching change), at most 2
    per team. Most teams have none. Drop items that the team's last few games already reflect (about 2 weeks).
- **Then the gaps it lists** (verdict, `why`, numbers, sources). No swings.
- Pre-game check (`final`): update `tonight`, `watch` and the verdict for what changed since; one look per league.
- **Start from `what_changed`** (per team, from our data feeds, so don't search for what it already says):
  - NBA `out` / `back`: players missing tonight who were in the recent games, or the reverse, with `pts` = how far that
    should move the line and `missed` = straight games missed. A player out for weeks is already in the recent lines,
    so he has no `pts`. `maybe` = questionable players and what it costs if they sit. `gap_after_injuries` already
    counts `out` and `back`.
  - NHL `goalies`: the two most-used, `goals_vs_usual` (+ = better than the team's usual mix).
    `played_yesterday`: the No. 2 goalie is more likely, and a tired team is not in our line.
  - `market_lately`: how far the lines of the team's last 3 games sat from our rating of it (+ = the market was higher).
    When it points the same way as tonight's gap, the market has changed its mind about the team: say so.
  - `recent_games`: the last 3 results (NBA: regulars `missing`). `opened` and `pinnacle` (NBA): how the line moved.
- **For a gap, search only for what is missing**, about 1-3 searches or page reads a game, and stop once the gap is covered.
  NBA: confirm tonight's official injury report; a star back after missing the whole season (our feeds can't size him);
  a trade. NHL: confirmed or expected starting goalies first, then new injuries and returns (we have no NHL injury
  feed). If `what_changed` covers the gap, one look at the official report or goalie news is enough.
- NBA back-to-backs are already in our line. NHL ones are not.
- Scores: quote only results listed in `recent_games`. No records or streaks. A games-missed count only from `missed`.
  The hourly build fact-checks these notes against the score feeds and flags what doesn't match.
- `gap_left` must fit the verdict: `unexplained` means nearly all of the gap is left; if rest or news covers part, it is `partly`.
- NHL sizes are in goals: `gap_left` in goals, and `explained` needs 0.1 or less left.
- Every note still needs a source link. Cite the page you opened, never our data feeds.
- Never call the gap an edge or suggest a side. If you find nothing, the verdict is `unexplained` and `why` says the
  news doesn't show a reason.

## Coaching changes (required, every sport; Dylan, 2026-12-17: "coaching changes are important in any game")
The 2026-12-17 49ers @ Chargers note left out that the Chargers had fired their offensive coordinator ten days earlier.
`coaching_changes.json` is the shared list, so a change found once is never missed again.
- **Keep the list current.** If your sport's `checked` there is empty or more than 2 days old, do one search for changes in
  the last 5 weeks (season and month in the query; one page read if needed), add what is missing, and stamp `checked`.
  Also add any change you come across while researching a game. Count: head coach or interim; in football also the
  offensive or defensive coordinator and who calls the plays. Not position coaches, not rumors, not next year's hires
  unless the coach has already left the team.
- Each row: `team` (the key used in `gap_notes_{sport}.json`), `date` it happened, `role`, `out`, `in`, `text` (one plain
  sentence: who left, who runs it now), `source` and `url`. Check which team made the move: the coach's old team is often in the headline too.
- **Say it on every game that team plays for 5 weeks**: a `watch` item (team, what changed, the date, how many games under
  the new coach), and a short sentence in the game's `story`, even when the gap is small or other news is bigger. `why`
  names it only when it helps explain the difference.
- `direction` is `unclear` unless the games since show it. Give results since the change only from `reports/scores_{sport}.csv`.
  Never claim points for a coaching change, and one good or bad game doesn't prove it worked.
- `note_check.py` lists a game that leaves it out.

## Total points (NFL, CFB, CBB; Dylan, 2026-12-18)
Every card shows our total next to the market's. Your job is the same as for the spread: **know what our number is made of,
find what has changed or is different for this game, and say which way it pushes the scoring.**

**What our total is.** Candidates carry `total_model` once per file (`built_on`, `not_in_it`, `half_life_days`, and for the NFL
`measured_points_vs_our_total`) and `total` per game: `ours`, `market`, `gap` (ours − market), `gap_flag`, `opened`, `average`
(an average game), and per team `scores_vs_average`, `allows_vs_average` (+ = allows more), `pace` (plays or possessions a
game, season and last 3) and `last_games` (last 3 finals with the points scored and allowed). Read these first. Our total
is past scoring only (NFL and CFB also use efficiency and pace since 2026-12-21), so it is wrong when tonight's game will not be played like the games it was built on.

**What the card already says (Dylan, 2026-12-21), so don't repeat it:** for a flagged total the build writes, from the data,
what our total leans on (a team whose scoring or allowing is far from average), how both teams' last three games actually
scored against our number and the market's, and recent pace changes pointing the market's way (the CBB total sees pace only
through past scores, so a recent change is barely in it). Your `total.why` adds what data
can't see: who is playing, the weather beyond wind, a new play-caller, what the game means. When the data already explains
it and you find no news, write `total.why` = "No news changes the picture." rather than restating the numbers.

**When:** every game with `total.gap_flag` true that you are already researching or re-checking. **NFL and CFB: also every
flagged total kicking off in the next 3 days, even when the spread is not flagged** (one search at most, often none: the
injury and weather facts you already have usually answer it). CBB: games you are already researching only. Also any game where you find big
scoring news (a starting quarterback out, 15+ mph wind, a new play-caller), flag or not. Create the game entry if it has none; it
can hold only `total` and `checked`. **Keep usage low: write it from what you already found for this game**, plus at most one
extra search when the list below leaves an obvious hole. Never start a run just for totals.

**Go down this list and ask "was this true in the games our total was built on?"**
1. **Who sets the pace or the scoring.** Football: the quarterback, the top runner or receiver, offensive linemen, the
   pass rush, the secondary. Basketball: the point guard and the lead scorer, the main rim protector, foul trouble or a short
   bench. An offensive player out lowers scoring; a defensive player out raises it; a **return** does the reverse. Check
   `last_games`: did he play in them? If he has been out for weeks, our total already has it, so it explains nothing.
2. **Weather** (`weather` and `roof`; outdoor football only). Wind matters most, then heavy rain or snow. Indoors, skip it.
3. **Coaching.** A new head coach, offensive or defensive coordinator, or play-caller (`coaching_changes.json`): say who runs it now and
   what the games since looked like in pace and points, only from `last_games` and `pace`. Too few games = say it is unclear.
4. **Pace.** `last3` well off `season` (4+ plays or possessions), or one fast and one slow team. Our total sees pace only
   through past scores, so a recent change is barely in it.
5. **How the recent scores happened.** Overtime, several defensive or return touchdowns, or one blowout in `last_games`
   can inflate our number. Only say it when a source shows it.
6. **What the game is.** Bowl opt-outs, a team resting starters, a neutral or unusual site, a rematch.

**Write `total.why`**: one or two plain sentences, 45 words at most, that name the change and its direction. All the language
rules above apply. Include its link in the game's `sources`.
- Good: "The Bears' top two receivers are out, and our total is built mostly on games they played. That points to less
  scoring than we project."
- Good: "The Bears' new play-caller has run the offense for only one game, so our total still reflects the old offense. It is
  too early to say which way that pushes scoring."
- Nothing found: "We found no news that explains why the market expects less scoring." That is a useful answer. Don't stretch.
- **No totals, gap sizes or point values**: the build writes both numbers, and adds the wind and backup-quarterback sizes we measured.
  An interim head coach had no measurable effect on NFL totals, so never claim one.
- Never a side: not "the under", "lean over" or "value". Say "more scoring" or "less scoring than we project".
- Check the direction against the gap: news that means less scoring explains a market total **below** ours, not above it. If it
  points the other way, say that plainly: "That makes the difference harder to explain."

## 2. Why the market differs (every game with `gap_flag` true)
Check for both teams: who is out; **who is coming back** (especially when a team's `swing` is 4+ or its `history` shows we've been lower on it lately; list returns in `returning`); coaching changes; schedule spots (short week, long travel, a bye, three road games in a row, back-to-backs); weather (`weather`: wind 15+ mph, heavy rain or snow, outdoors); motivation (rivalry, playoff or bowl spot, eliminated team, lookahead); line movement from the opener and what likely moved it.

**Pinnacle line moves (Dylan, 2026-11-30): explain them, don't re-search for them.** Games Pinnacle has priced carry
`pinnacle`: `first` (`spread_home`, `total`, `seen` time) and `now` (`spread_home`, `total`, `as_of`), spreads as the
home team's number (negative = home favored); `spread_move` (+ = toward the home team), `toward_us` (true = Pinnacle
moved toward our line), `gap_vs_pinnacle_now` (our home margin minus Pinnacle's), `total_move`, and `changes`: each
change with `between` = the two fetch times it happened between. Use these as the line-move facts instead of searching
Action Network / Covers. Your job is the cause: match the move's window to the injury report or news times you find,
e.g. "Pinnacle moved 1.5 toward us between Wed 10 AM and Thu 6 PM, after Smith was ruled out on Thursday's report."
A move toward us with no news found is worth saying too. No `pinnacle` key = no sharp line yet; fall back to `opened`.

**What would move this line (Dylan, 2026-11-30).** Games with questionable key players carry `if_out`: each player,
`team`, `pts` (how far the line should move if he sits: NFL = the measured market move for a starter at his position,
only from this week's official report; CBB = our player value) and `line_if_out` (our line if he sits, home margin).
The card shows these. In the pre-game check, confirm who played and say which way it went ("Sarr is active: the
2.2-point risk is gone"); if a questionable player is ruled out, count him like any absence.

Then pick a verdict:
- **explained**: what you found plausibly covers most of the gap (about two thirds or more), and it pushes the market's way,
  **and** `gap_left` is 1 pt or less (NFL, CFB, CBB, NBA). More than 1 pt left is **partly**: the build shows any
  'explained' note with `gap_left` over 1 as 'Partly explained' anyway (Dylan, 2026-12-06 audit).
  **Check the numbers before 'explained' (Dylan, 2026-12-13).** `injury_pts` / `injured_counted` are absences our line
  does NOT count yet; `gap_after_injuries` is the gap once it does. If `gap_after_injuries` is as big as the gap or
  bigger (counting them widens or flips the difference), those absences do not explain it: never 'explained' for them,
  and say which way they point. 2026-12-13 Pistons @ Pacers was called 'explained' by Detroit's absences on a 0.3-point
  gap that counting them would have made about 2 points the other way.
- **partly**: it covers some of the gap, or it's real but small.
- **unexplained**: nothing found that justifies the market's number. A valid, useful answer; don't stretch.

**Swings (required, every game, flagged or not).** `swings_to_explain` lists every team whose gap against the market moved by `swing_min`+ points since its previous game (e.g. last game we were 3 pts higher on it than the market, now 4 pts lower = a 7-pt swing). For **each one**, write one sentence in `games[<gid>].swings[<team key>]` saying what changed: usually a player returning or going out (our ratings don't see it, the market does), sometimes a big result that moved the market, a coaching change, or a line move. Name the player or event and the date. Create the game entry if the game isn't flagged (it can hold only `swings`). If you find nothing: "Nothing found: the market moved on <team> without a clear reason." The game card shows this right under the swing; an unexplained swing shows "Not researched yet", so don't skip any.

**Injuries in points (Dylan, 2026-11-30).** When an Injury Wire item ends with `[worth ≈X pts/game; Y counted tonight]`,
that is our player-value estimate (CBB: points over a replacement-level player per game; the part already in his team's
past results is discounted). Games with such items also carry `injury_pts` (points each team is weaker by tonight) and
`gap_after_injuries` (the gap once our line counts those absences). Use them: say how much of the gap the absences
account for and how much is left, e.g. "Purdue without Smith (≈3 pts) explains most of the 4-point gap; about 1 point
is left." Count a gap as `explained` only when the injuries (or other reasons) account for most of it. Use the numbers
as given; don't invent values for players without one, and size those with the rough guide above instead.
**NFL** (no per-player values): the candidates file's `player_values` gives the measured line move per newly missing
starter by position (QB 1.2, RB 0.4, WR 0.4, TE 0.4, OL 0.3, DL 0.3, LB 0.2, CB 0.2, S 0.3; from 2,450 games of
open-to-close moves). A starter = plays most snaps most weeks. Add them up for clusters (three OL out ≈ 0.9) and say so:
"Cincinnati's two starting corners and a safety out (≈0.7) explain part of the 2-point gap." These are the typical
market reaction, a floor: a star at his position (a top WR or edge rusher) can be worth more. **Quarterbacks (Dylan, 2026-11-30): our line is rated with each team's
regular QB; a backup is NOT in `ours`.** `qb` gives, per team, the `starter`, the `regular`, whether a `backup` starts,
and our `proposed_adjustment` for it (not in our line). Since 2026-12-21 it is sized for these two quarterbacks when we
can (nfl_qb_value.py: the line move the market usually makes for a switch like this, from how each has played; it passed
a pre-registered test against the flat −2.5). The card writes the number; never restate or recompute it. The build counts a backup in
`injury_pts` like any other absence (`injured_counted` starts with "QB ..."). So check `qb` first: when a backup starts
and the market prices him, the adjustment is part of the explanation. When the regular is questionable (e.g. Purdy
after an ankle sprain), our line is the with-regular number, and `if_out` gives the backup case.

Write `why` as one plain sentence a bettor can read in five seconds. If a team's `history` shows we've been higher or lower on it for 4+ straight games, say whether you found a reason or not.

## Before you push: the checker (Dylan, 2026-12-08)
Before you write "debut" or "has not played this season", look him up in the `roster` in `injury_candidates_<sport>.json` and
on the Injury Wire: minutes a game there means he has played.

Run `python3 note_check.py --since 3`. It reads every note you stamped in the last 3 hours. Fix what it lists and run it again
until it says `ALL CLEAR`. BLOCK = wrong, and the site hides it anyway; FIX = unclear to a reader. Fix the sentence, never the
checker, and never re-stamp an entry to get past it. If one is a false alarm, reword the sentence; still stuck after two tries,
push and name it in your report.

## Where to look first (2026-12-08: searches kept returning last season's stories)
Open these pages directly before you search. Check the date and the week on the page.
- **NFL**: `https://www.nfl.com/injuries/` (all teams, this week) and each team's `/team/injury-report` page (`https://www.patriots.com/team/injury-report`).
- **CFB**: `https://www.secsports.com/fbreports` for the SEC; the other conferences' availability pages from a search. Bowls: team sites and beat writers.
- **CBB**: `https://www.cbssports.com/college-basketball/injuries/` (every team on one page), then the conference availability report or the team's site.
- **NBA**: `https://official.nba.com/nba-injury-report-2026-27-season/` links the latest official report.
When you do search, put the season and the date in the query ("December 8 2026"), and drop any result from another season.

## Rules
**Verify every result before you write it** (2026-11-23: a note written from search snippets claimed a Nevada loss
that never happened). Any game result, score, record or "missed N games" count in a note must be checked against
`reports/scores_{sport}.csv` on `main` (NFL, CFB, CBB: this season's finals from nflverse, CollegeFootballData and
CollegeBasketballData, columns `game_id,date,home,away,home_pts,away_pts`, dates in UTC, refreshed by the fact-check run
twice a day). **Don't call ESPN's API** (`site.api.espn.com`): its terms ban automated use (2026-11-29). For a game too
recent for the file, or a player's games missed, read the team's official site or a publisher's box score or recap
page and cite it. If you can't confirm it, leave the number out. When re-checking an old entry, verify its
results the same way and fix or remove anything that doesn't match. A nightly fact-check (`note_audit.py`) re-checks
every score, record, named result and games-missed count; a number you confirmed that it can't see (a conference or
"since" record) goes in the entry's `"verified_numbers"` list, e.g. `["7-0"]`.

**Sources, best first (Dylan, 2026-11-22: "we should be finding actual injury reports if/when possible"):**
1. The official report itself: the NFL team injury report (team site or NFL.com), the NBA official injury report
   (official.nba.com / NBA injury report PDF), conference availability reports in college football (SEC, ACC, Big Ten,
   Big 12 publish them the night before), NHL team announcements, a coach's own quote at a press conference.
2. The team's own site or a named beat writer quoting the team.
3. National outlets (ESPN, CBS, Yahoo, Rotowire, On3, 247Sports, SI).
Link the most official source you found, and say which report it is in the text when you can ("on Friday's SEC
availability report"). Never cite a news.google.com redirect: use the publisher's own URL from the search result.

Use web search and fetch (ESPN, team sites, beat writers, CBS / Rotowire injury pages; line moves come from `pinnacle`, with Action Network or Covers only when it's missing). Use only what you actually find; every item needs a source link and date. Don't invent players, injuries or reports; if a page is unclear, leave it out. Keep each sentence under about 200 characters, at most 3 reasons per game. If there are more than 25 flagged games, do the 25 with the biggest |gap| first and note how many were skipped; if there are more than 60 watch teams, cover the teams in flagged games first, then the teams playing soonest.

Then add `gap_notes_{sport}.json` to the commit in the runbook's push step, and add one line to the report: `Research Assistant: W teams with rating-watch items; N gap games (E explained, P partly, U unexplained)`.
