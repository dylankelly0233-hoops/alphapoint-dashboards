# NBA + NHL: what it takes to match NFL / CFB / CBB (2026-12-06)

Step 2 of the launch plan. Both pages still build every hour but publish "Coming soon" (`build_site.ACTIVE`), so I
checked fresh private builds (Sunday 10:30 AM ET: NBA 13 games over 3 days, NHL 20 games), not the live site.

## The main blocker: our own models (and data we may use for them)
The launch rule (Dylan, Nov 2026) is that a public page, and later a paid one, runs on **our own models**, not a
blend of public ratings. NFL, CFB and CBB already do. NBA and NHL do not:

| Page | Card line today | Our own piece, alone, vs the market (live logs since early Nov) |
|---|---|---|
| NBA | Sagarin + TeamRankings + our net rating | Net rating 3.43 pts RMSE vs TeamRankings 2.87 and Sagarin 2.88 (216 games). **Far behind.** The availability-layer model (11/29 research, `nba_report.md`) ties them (2.97 vs 2.93 on the holdout) but isn't built. |
| NHL | Sagarin + our xG model | xG model 0.301 goals vs Sagarin 0.291 (201 games). **Close**, but it runs on MoneyPuck data (non-commercial). |

The data under both models also has to be data we may use. NBA: ESPN box scores, odds and injuries (personal
non-commercial use only). NHL: ESPN odds, goalies and injuries, MoneyPuck xG, and the NHL API (all restricted).
The memory note says "NHL/NBA wait for the paid feed". balldontlie (terms checked 11/29) allows commercial use.
NBA player stats and injuries need ALL-STAR ($9.99/mo). NHL box scores need ALL-STAR, and injuries and projected
goalies need GOAT ($39.99/mo). NHL expected goals would have to be our own, built from shot data the feed carries
(not checked yet). Both pages use Google News RSS for the Injury Wire, the same gray area as the live sports.

So the path is: own model, proven by the strict bar (pre-registered, both halves, beats the source it replaces)
→ built on a licensed feed → page goes live. The card and page work below is the smaller part.

## Inventory vs the shared pieces
| Piece | NBA | NHL |
|---|---|---|
| Pop-up cards with Full details | **Fixed today** (`f61b989`) | **Fixed today** (`276794f`): front shows RA, line, goalies |
| "How to read a card" walkthrough | Yes (shared header) | Yes, but the wording is about points ("by how many points", "3+ points is highlighted"). NHL is win %. Needs per-sport text. |
| Research Assistant block (verdict · why · numbers · sources · details) | Code is wired (`gr.card_row`, `gr.blurb`). Notes are **stale since 11/29**: research was cut to NFL/CFB/CBB. Cards say "Not researched yet" (1 big gap today); Full details show "Checked Sun Nov 29 (7 days ago)" | Same: 2 big gaps today read "Not researched yet". Notes are from 11/29. |
| `gap_candidates_*` / `gap_notes_*` | Written every build / last 11/29 | Same |
| `recent_games` facts in the research file | **Missing**: `gap_research` has NFL/CBB/CFB `*_RECENT` only | **Missing** |
| "Not posted yet" for no line | **Fixed today** (was "—"; 4 of 13 games today) | **Fixed today** (was "—"; 14 of 20) |
| Finals show the pre-game line (`extras.pregame_line`) | **Fixed today** | **Fixed today** (logged goal margin → win %) |
| Edge "Even" | Yes (`theme.edge_text`) | **Fixed today** (said "None") |
| Possessives (`theme.possessive`) | No "'s" bugs found in card text | The preview uses "the Devils' usual". OK. |
| Pinnacle sharp row | No (`odds_api.SPORT_KEYS` lacks NBA) | No. It would need the `h2h` market, not spreads. |
| `site_check.py` | **Added today** (`1c8a73e`): checks `nba_dashboard.html`, logged as `nba-preview`, not in RESULT | Same (`nhl-preview`) |
| Injury Wire | Yes (ESPN injury report + minutes rule) | Yes (ESPN injuries) |
| `model_health.txt` lines | Yes (`model_performance.SPORTS` has nba/nhl) | Yes (in goals) |
| Card text / orientation | No nan/None/undefined. Favorites match the market on all 9 priced games. Line-move "toward/away" is correct. | No broken text. Favorites match on all 6 priced games. |

Site check on the rebuilt pages: NBA and NHL both have no FAILs. Warnings are 1 (NBA) and 2 (NHL) big gaps not
researched.

## Not covered
- **Live and final card states.** Today's games hadn't started at 10:30 AM, and neither page keeps yesterday's
  finals, so the pre-game-line fix on finals is checked in code only.
- **Mobile at 375 px.** The browser pane can't script a local file. The cards use the same shared theme code the
  12/6 audit checked on mobile. Check once a page is live.
- **Player facts against outside news.** No web searches. Some goalie names look surprising for the 2026-27
  rosters (e.g. Hellebuyck shown as the Devils' starter, Levi/Jarry for the Oilers). They come straight from ESPN's
  probable-goalie feed, so they're probably trades, but worth a look.

## Decisions for Dylan, ranked by what a user would notice
1. **Own models (blocks go-live).**
   - **NBA:** OK to build the availability-layer model as a shadow source, then swap it in once it passes. That
     drops Sagarin and TeamRankings.
   - **NHL:** drop Sagarin once the xG model passes the same live check (it is ~0.01 goals behind), and plan an own
     xG model on licensed shot data in place of MoneyPuck.
   - **Feed:** which one to build on (balldontlie tiers above, or MySportsFeeds). Until then, the pages stay
     "Coming soon".
2. **Research Assistant for NBA/NHL (usage).** The cards show "Not researched yet" and 7-day-old "Checked" stamps
   until research runs again. Turning it back on means restoring the three places named in the 11/29 usage cut
   (`gap_todo` / `gap_health` SPORTS, and `refresh_cloud.md` treating cbb+nba as cbb) plus the catch-up. That adds
   cloud usage on every NBA/NHL game day. Options:
   - research on, at the same thresholds as now (NBA 3 pts, NHL 0.3 goals)
   - research only national-TV / Featured games
   - hide the RA block on NBA/NHL until there's budget
3. (Merged into #1.) Note that no NBA opener strategy passed in the 11/29 research, so NBA would launch with no
   Best spots entries.
4. **Odds API budget for the Pinnacle row.** December so far: 56 of 500 credits by 12/6 (~9 a day, ~280 a month
   for NFL/CFB/CBB).
   - Proposal: NBA and NHL get one **pre-game fetch per game day** each (no morning fetch), 2 credits each
     (NBA spreads+totals, NHL h2h+totals). About 4 credits a day, ~120 a month, ~400 of 500 total.
   - CFB stops mid-January, which frees ~90.
   - Alternative: the $30 plan (20k credits), which would also allow the morning fetch.
   - Needs: SPORT_KEYS / SEASON_MONTHS (NBA and NHL Oct–Jun), a PRE_FROM_HOUR of 19 for both (evening slates),
     and an NHL moneyline version of `sharp_row`.
5. **Walkthrough wording on NHL** (small). Steps 1–3 talk about points and the 3-pt highlight. NHL needs "win
   probability" and its 5-point highlight. This means giving the tour text per sport.
6. **`recent_games` for NBA/NHL research** (small build). Add `nba_recent` / `nhl_recent` like `cbb_recent` (who
   played lately vs who is out), so research notes can say who was missing in the games the ratings came from.
   Only worth it if #2 is "on".

## What going live would take once the decisions are made
Move both to `build_site.ACTIVE` and `BEST_SPORTS` (only if they pass the strict proven bar). Move them from
`site_check.PREVIEW` to `PAGES`. Restore research coverage (#2). Then rerun the 12/6 audit steps on the live pages:
desktop, mobile, and card states upcoming, no line, live and final.
