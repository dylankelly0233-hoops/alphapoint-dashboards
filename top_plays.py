"""
top_plays.py
AlphaPoint Sports: Dylan's PRIVATE daily Top Plays (asked 2026-12-11; private, Dylan's call whether it ever shows anywhere
else). It combines what each build already makes: our ratings, the strategies that
passed our tests (Best spots) and the Research Assistant notes. It adds no new Claude runs and no new odds fetches.

These rules were written and committed BEFORE any result of them was looked at (Dylan has no hard rules of his own, so
Claude set them). Change them only with Dylan, and say so in CLAUDE.md with the date: the log keeps the old plays.

WHAT CAN BE A PLAY
  Strategy pick   a game on Best spots (build_site.best_spots: the strict proven bar, criteria.json, the kill switch, no
                  held, lopsided or mixed-signal games, teasers only while criteria_ok). Each reason on the row
                  (Fair Line Value price, proven system, teaser leg) is a candidate on that side.
                  Teaser legs: two legs on the same day make ONE play (a 2-team 6-point teaser at -110); a lone leg is
                  not a bet, so it is not a play.
  News pick       NBA or NHL only, no strategy needed. Big confirmed news the line hasn't moved for:
                  NBA  one player's change worth NEWS_NBA_PTS (2.0)+ points by our player values (the research file's
                       what_changed 'out' / 'back' pts). A player back after missing games counts at BACK_DISCOUNT
                       (0.7) of his value (rust, minutes limits).
                  NHL  a goalie change (the confirmed starter is the team's backup, gr.goalie_role) or a skater worth
                       NEWS_NHL_PCT (2.0)+ points of win chance (nhl_dashboard.skater_effects 'new' / 'back').
                  Confirmed: the Research Assistant's note for that game has basis 'official' or 'team' and names the
                       player (NHL goalie: the team note says goalie_status 'confirmed').
                  Not moved: Pinnacle's line has moved toward the news side by less than half the news value since we
                       first saw it (gap_candidates 'pinnacle'; NHL: in win chance from our line history), and the
                       market is not already more than half the news value past our line toward that side.
                  Side: the team the news helps (the other team when a player is out).

THE RESEARCH ASSISTANT (it can knock a strategy pick out, never create one)
  A strategy candidate is removed, and logged as removed with the reason, when the game's note:
    R1  has verdict 'explained' (the news explains the gap; such games are usually already held off Best spots);
    R2  names a key player whose status is still unclear: the research file lists a questionable / doubtful /
        game-time player worth KEY_PTS (2.0)+ points ('maybe' / 'if_out'), or an NHL starter not confirmed within
        2 hours of the start;
    R3  rests on weak sources: verdict 'partly' with basis 'reported' or 'unclear'.
  A news pick needs a note (it supplies the facts and the one-line why: the note's 'why', else its first reason).
  Waiting for the note: a candidate is listed only once its game has a Research Assistant check in the last 12 hours,
  or once the game is within 3 hours of its start (games the Research Assistant never covers list then).

RANKING (one number per candidate: expected profit per $1 at -110, using an adjusted win chance p)
  Strategy pick   p = midpoint of the strategy's backtest rate and its 95% low end (proof strength: a small or
                  shaky record counts for less), then, in percentage points:
                  + price  opener-tested strategies: -1.5 per point the line has already moved away from the side since
                           the opener (+1.5 per point better, at most +3); Fair Line Value instead uses its own cover
                           chance at the current line (p = its cover chance, shrunk halfway to the proof midpoint);
                           closing-line strategies: 0.
                  + ratings  +0.5 per point our line is on the pick's side of the market (minus if it leans the other
                           way), at most 3 either way; NBA and NHL at most 1 (their gaps have not predicted results).
                           Totals use our total vs the market total.
                  + move   closing-line strategies only: +0.5 per point Pinnacle (else our line history) moved toward
                           the side since first seen, at most 2 either way.
                  + agree  +1 for each extra proven reason on the same side of the same game.
                  Teaser play: each leg p = midpoint of the teaser record and its low end; profit = p1 x p2 x 1.909 - 1.
  News pick       p = 52.38% + half of the unpriced news value (points not yet moved, NBA 3.0 pp per point; NHL the
                  win-chance points directly), plus the ratings term above. Half, because news picks are untested.
  Profit = p x 1.909 - 1 (NHL moneylines: p x payout at the current price - 1).
  A candidate needs profit > 0. Take the best first; one play per game; ties go to the earlier start.

THE DAY'S LIST
  1-3 plays per ET day, games starting that ET day; "nothing today" is allowed. No other cap or filter.
  Each build adds the best qualifying candidates until the day has 3 plays. A play is LOCKED the build it is first
  listed (its line, price and reasons as of then) and never changes or leaves the list after that, even if a later
  build would rank it lower; later builds can only add plays while the day has fewer than 3.

LOG AND GRADES (append-only)
  top_plays.log: one encrypted line per record (AES-256 via openssl, key = the TOP_PLAYS_KEY secret), because the repo
  is public. Records are only ever appended: 'play' (locked), 'removed' (a Research Assistant knock-out, with what it
  would have been) and 'grade'. Git history shows nothing was edited.
  Grades, kept apart for strategy picks, news picks and removed picks:
    result  win / loss / push at the listed line (teaser: both legs +6; NHL: moneyline at the listed price, in units);
    CLV     whether the closing line (last market line we logged before the start) moved toward the play.

PRIVATE
  Never on the public site, spots files, Best spots, the data branch or the build log (counts only). The only reader
  is the login-gated Cloudflare copy's /top-plays page, served only to the testers named in the TOP_PLAYS_VIEWERS
  Cloudflare variable.

BACKTEST (pre-registered with these rules): the strategy-pick ranking on past seasons, using the pick-level research
caches that exist: CBB Brick Bounce-Back (net 3P% gap 7+, graded at the close, 2022-27; our line = the walk-forward
CBB v2 line, cbbm_v2_preds.csv) and CFB Opener Snipe (|v2 - opener| >= 3, weeks 5+, graded at the opener,
cfbm_v2_preds.csv). Components that can't be rebuilt historically (line at listing time, Research Assistant, move) are
left out. Per day, the top 3 by the ranking vs the rest. The ranking "adds value" only if the top 3 beat the rest by
2+ points with one-sided z >= 1.645; otherwise Dylan is told it only orders picks whose edge is the strategy's own.
Known going in (CLAUDE.md): Brick picks did better when CBB v2 agreed (54.8% vs 51.7%).
"""
