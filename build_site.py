"""
build_site.py
AlphaPoint Sports — build the public website (GitHub Pages)
Dylan Kelly

Runs the three dashboards and assembles site/:
  site/index.html  — landing page linking the dashboards
  site/cfb.html, site/nfl.html, site/cbb.html

Each dashboard runs in its own process (they change directory and set globals), and a failure in one
doesn't stop the others; its page simply keeps the last good copy.
GitHub Actions runs this on a schedule (.github/workflows/build.yml); it also works locally.
"""

import html as html_lib
import json
import re
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta

import pandas as pd
import requests

import dashboard_theme as theme
import marquee
import systems as sy
import perf_page

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, 'site')
# The site's address (sitemap, robots, 404, share images). Since 2026-12-13 the Cloudflare copy is the site; the old
# GitHub Pages address only forwards there (pages_redirect.py). Own domain since 2026-12-14 (Dylan); the workers.dev
# address forwards to it (CANONICAL_HOST in private_site/wrangler.jsonc).
LIVE_SITE = 'https://alphapointsports.com/'
LAST_SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'site_last')   # last good build (build.yml)
DASHBOARDS = [
    # (page, script, local output, short name, full name, coverage)
    ('cfb.html', 'cfb_p4_dashboard.py', 'cfb_p4_dashboard.html', 'CFB', 'College Football', 'All FBS teams'),
    ('nfl.html', 'nfl_dashboard.py', 'nfl_dashboard.html', 'NFL', 'Pro Football', 'All 32 teams'),
    ('cbb.html', 'cbb_dashboard.py', 'cbb_dashboard.html', 'CBB', 'College Basketball', 'All Division I'),
    ('nba.html', 'nba_dashboard.py', 'nba_dashboard.html', 'NBA', 'Pro Basketball', 'All 30 teams'),
    ('nhl.html', 'nhl_dashboard.py', 'nhl_dashboard.html', 'NHL', 'Pro Hockey', 'All 32 teams'),
    ('epl.html', 'epl_dashboard.py', 'epl_dashboard.html', 'EPL', 'Premier League', 'All 20 clubs'),
    ('mlb.html', 'mlb_dashboard.py', 'mlb_dashboard.html', 'MLB', 'Pro Baseball', 'All 30 teams'),
    ('golf.html', 'golf_dashboard.py', 'golf_dashboard.html', 'GOLF', 'Golf', 'PGA Tour & majors'),
]
# Launch lineup (Dylan, 2026-11-24): only sports built entirely on data we may republish are published. The others
# still build privately (their logs keep feeding research) but the site shows a "coming soon" page in their place.
ACTIVE = {'nfl.html', 'cfb.html', 'cbb.html', 'nba.html', 'nhl.html'}     # NBA + NHL back 2026-12-06 (Dylan), on licensed feeds

LANDING_CSS = """
.featday { font: 600 13.5px/1.2 var(--body); color: var(--muted); margin: 14px 0 8px; }
.featgrid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.ftext p { margin: 6px 0 0; font-size: 14px; line-height: 1.5; } .ftext .fx-bottom { border-left: 3px solid var(--accent);
           padding-left: 10px; } .flinks { display: flex; gap: 16px; font-size: 13px; font-weight: 600; margin-top: 4px; }
.flinks a { color: var(--accent); text-decoration: none; } h3.fmatch { margin: 0; }
.fnums { display: flex; gap: 8px; flex-wrap: wrap; } .fnums span { background: rgba(100, 116, 139, .1); border-radius: 3px;
         padding: 5px 9px; font-weight: 700; font-size: 13.5px; } .fnums em { display: block; font: 600 12.5px/1.2 var(--body); color: var(--muted); font-style: normal; }
.fknow { margin: 4px 0 0; padding-left: 18px; font-size: 13px; line-height: 1.45; color: var(--ink); } .fknow li { margin: 3px 0; }
.featcard { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; text-decoration: none; color: var(--ink);
            border-top: 3px solid var(--accent); }
.featcard:hover, .featcard:focus-visible { box-shadow: 0 8px 20px rgba(10, 20, 40, .12); outline: none; }
.fmeta { font-size: 12px; color: var(--muted); } .fsport { font: 600 12.5px/1.2 var(--body);
         background: var(--ink); color: var(--bg, #fff); border-radius: 3px; padding: 3px 5px; margin-right: 6px; }
.fmatch { font: 700 17px/1.2 var(--display); } .fmatch span { color: var(--muted); font-weight: 500; }
.flines { font-size: 13px; color: var(--muted); } .flines b { color: var(--ink); }
.fwhy { display: flex; flex-wrap: wrap; gap: 5px; }
.fchip { font-size: 11.5px; padding: 3px 7px; border-radius: 3px; background: rgba(100, 116, 139, .14); }
.fchip.marquee { background: rgba(37, 99, 235, .14); } .fchip.proven { background: rgba(15, 118, 110, .16); }
.fchip.story { background: rgba(180, 83, 9, .14); } .fchip.tv { background: rgba(100, 116, 139, .14); }
.fgo { font-size: 12.5px; color: var(--accent); font-weight: 600; margin-top: auto; }
.spotsbtn { display: flex; justify-content: space-between; gap: 12px; margin: 0 0 16px; padding: 13px 16px; border-radius: 3px; background: var(--accent);
            color: #fff; font-weight: 700; text-decoration: none; } .spotsbtn:hover { filter: brightness(1.08); }
@media (max-width: 760px) { .featgrid { grid-template-columns: 1fr; } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 0 0 18px; }
.tile { display: flex; flex-direction: column; gap: 4px; padding: 14px 16px 12px; text-decoration: none; color: var(--ink);
        border-top: 4px solid var(--accent); transition: transform .15s ease, box-shadow .15s ease; }
.tile:hover, .tile:focus-visible { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(10, 20, 40, .12); outline: none; }
.tile .abbr { font: 800 clamp(30px, 5vw, 42px)/.9 var(--display); }
.tile .name { font: 700 15px/1.1 var(--display); }
.tile .cov { color: var(--muted); font-size: 13px; }
.tile .go { margin-top: 6px; font: 600 13.5px/1.2 var(--body); color: var(--accent); }
.tile.soon { border-top-color: var(--line); } .tile.soon .abbr { color: var(--muted); }
.tile .warn { color: var(--neg); font-size: 12px; }
@media (max-width: 560px) { .tiles { gap: 8px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
                            .tile:last-child:nth-child(odd) { grid-column: span 2; } .tile { padding: 11px 10px 10px; } .tile .name { font-size: 12.5px; }
                            .tile .cov { display: none; } }
.mk-s { display: none; }
@media (max-width: 560px) { .subtitle { display: none; } .tiles { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
                            .tile { padding: 9px 6px 8px; align-items: center; text-align: center; }
                            .tile .abbr { font-size: 20px; } .tile .name, .tile .go, .tile .cov { display: none; }
                            .tile.soon .cov { display: block; font-size: 0; line-height: 1; } .tile.soon .cov::after { content: 'Soon'; font-size: 12px; }
                            .tile:last-child:nth-child(odd) { grid-column: auto; }
                            .mk-l { display: none; } .mk-s { display: inline; }
                            .smatch { font-size: 14.5px; } .spotlist .sline { font-size: 12px; } }
.updated { margin-top: 16px; }
.info { display: grid; gap: 16px; }
.info section { padding: 18px 20px 6px; }
.info section > p { margin: 0 0 12px; line-height: 1.55; max-width: 760px; }
.info h3 { font: 700 20px/1.15 var(--display); margin: 0 0 10px; }
.info dl { margin: 0; display: grid; grid-template-columns: minmax(120px, 160px) 1fr; gap: 8px 16px; }
.info dt { font: 600 14px/1.4 var(--body); color: var(--muted); }
.info dd { margin: 0 0 8px; max-width: 75ch; }
@media (max-width: 560px) { .info dl { grid-template-columns: 1fr; } .info dd { margin-bottom: 12px; } }
@media (prefers-reduced-motion: reduce) { .tile { transition: none; } .tile:hover { transform: none; } }
.spots { padding: 16px 18px 8px; margin-bottom: 18px; }
.spots-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 16px; margin-bottom: 6px; }
.spots-head h2 { margin: 0; font: 700 22px/1.1 var(--display); }
.spotlist { list-style: none; margin: 0; padding: 0; }
.spotlist a { display: grid; grid-template-columns: 84px 44px minmax(0, 1fr) auto; align-items: center; gap: 4px 12px;
              padding: 10px 6px; border-top: 1px solid var(--line); color: var(--ink); text-decoration: none; border-radius: 3px; }
.spotlist li:first-child a { border-top: 0; }
.spotlist a:hover, .spotlist a:focus-visible { background: var(--surface-2); outline: none; }
.spotday { margin: 14px 0 2px; padding: 6px 6px 4px; font: 700 15px/1.2 var(--display); border-bottom: 2px solid var(--line); }
.spotday span { font: 500 12px/1 var(--body, inherit); text-transform: none; color: var(--muted); margin-left: 6px; }
.spotnone { margin: 10px 6px 0; }
.spotsec { margin-top: 16px; } .spotsec:first-of-type { margin-top: 6px; }
.spothead { margin: 0; font: 700 18px/1.2 var(--display); }
.spothint { margin: 2px 0 4px; font-size: 13px; }
/* Best spots: every reason = when-to-bet badge + pick + what it is based on + its record */
.sr { display: block; margin: 3px 0 5px; }
.tm { display: inline-block; font: 600 12.5px/1.2 var(--body); padding: 3px 6px;
      border-radius: 3px; color: #fff; margin-right: 6px; vertical-align: 1px; }
.tm.early { background: #b45309; } .tm.kick { background: #92400e; } .tm.late { background: #a16207; }   /* amber family: timing */
.tm.range { background: #9a3412; } .tm.timing { background: #64748b; }
.syslist li { margin-bottom: 6px; }
.stratsh { margin: 8px 0 0; font: 700 22px/1.1 var(--display); }
.stratgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
.strat { scroll-margin-top: 12px; } .strat p { margin: 0 0 10px; }
.stratmeta { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--muted); }
.spotlist .sabout { font-weight: 500; color: var(--muted); }
@media (max-width: 560px) { .stratgrid { grid-template-columns: 1fr; } }
.sfilters { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 4px; }
.schip { border: 1px solid var(--line); background: transparent; color: var(--ink); border-radius: 3px; padding: 6px 11px;
         font: 600 12.5px/1 var(--body); cursor: pointer; }
.schip[aria-pressed="true"] { background: var(--ink); color: var(--surface); border-color: var(--ink); }
.schip:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.sgroup { margin-top: 8px; } .sgroup[hidden], .spotlist li[hidden] { display: none; }
.sgroup > summary { list-style: none; cursor: pointer; display: flex; justify-content: space-between; align-items: baseline; }
.sgroup > summary::-webkit-details-marker, .spot > summary::-webkit-details-marker { display: none; }
.sgroup > summary::after { content: '▾'; color: var(--muted); font-size: 13px; margin-left: 8px; }
.sgroup:not([open]) > summary::after { content: '▸'; }
.sgroup > summary > span { margin-left: auto; }
.swatch { margin-top: 18px; } .swatch > summary { color: var(--muted); }
.spot > summary { list-style: none; cursor: pointer; display: grid; grid-template-columns: 84px 44px minmax(0, 1fr) auto;
                  align-items: center; gap: 2px 12px; padding: 9px 6px; border-top: 1px solid var(--line); border-radius: 3px; }
.spotlist li:first-child .spot > summary { border-top: 0; }
.spot > summary:hover, .spot > summary:focus-visible { background: var(--surface-2); outline: none; }
.spot[open] > summary { background: var(--surface-2); }
.spot .sedge { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; }
.spot .sedge .tm { margin: 0; }
.sdetail { padding: 6px 8px 10px 140px; background: var(--surface-2); border-radius: 0 0 3px 3px; font-size: 13.5px; }
.spotlist .sopen { display: block; padding: 0; border: 0; margin-top: 6px; font-weight: 600; color: var(--accent); text-decoration: none; }
.spotlist .sopen:hover { background: none; text-decoration: underline; }
.stime { display: none; }
.sopenline { display: block; font-size: 12.5px; margin-top: 2px; } .sopenline .gone { color: #b45309; font-weight: 600; }
.sopenline .better { color: var(--pos); font-weight: 600; }
@media (max-width: 560px) { .spot > summary { grid-template-columns: 36px minmax(0, 1fr) auto; gap: 2px 10px; }
                            .spot .sday { display: none; } .stime { display: inline; } .sdetail { padding-left: 8px; }
                            .spot .slogo .logo { width: 28px; height: 28px; }
                            .sfilters { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-right: -18px; padding-right: 18px; }
                            .schip { flex: none; min-height: 36px; padding: 0 13px; }
                            /* the strategy badge goes under the pick, so the pick gets the full width */
                            .spot > summary { grid-template-columns: 36px minmax(0, 1fr); }
                            .spot .sedge { grid-column: 2; flex-direction: row; flex-wrap: wrap; align-items: center; gap: 6px; text-align: left; }
                            .spotday { padding-block: 10px 8px; } .spots { padding-inline: 14px; } } .spotsguide dl.plain dt .tm { margin: 0; }
.whys { display: flex; flex-wrap: wrap; gap: 4px; margin: 2px 0 3px; }
.why { font: 600 12.5px/1.2 var(--body); padding: 3px 6px; border-radius: 3px;
       background: var(--surface-2); color: var(--muted); border: 1px solid var(--line); }
/* Priced value: win chance shaded green by how far it clears what −110 needs */
.sedge .pv { display: inline-block; font-weight: 700; font-size: 15px; color: var(--pos); padding: 2px 6px; border-radius: 3px; }
.spotsguide p, .spotsguide li, .spotsguide dd { max-width: 75ch; line-height: 1.5; }
.spotsguide ul, .spotsguide ol { margin: 4px 0 12px; padding-left: 20px; }
.spotsguide dl.plain { display: block; margin: 0 0 8px; } .spotsguide dl.plain dt { font-weight: 700; margin-top: 8px; }
.spotsguide dl.plain dd { margin: 2px 0 0; }
.sproof { display: block; font-size: 12px; color: var(--muted); margin-top: 2px; }
.spotsport { margin: 10px 0 0; padding: 4px 6px 2px; font: 600 13.5px/1.2 var(--body);
             color: var(--muted); }
.spotsport span { font-weight: 500; margin-left: 4px; }
.sday { font: 600 14px/1.2 var(--body); color: var(--muted); }
.ssport { font: 600 12.5px/1.2 var(--body); text-align: center; padding: 4px 0; border-radius: 3px;
          background: var(--mast-2); color: var(--mast-ink); }
.slogo { position: relative; justify-self: center; display: inline-flex; }
.slogo .logo { width: 34px; height: 34px; background-size: contain; background-repeat: no-repeat; background-position: center; }
.sball { position: absolute; right: -6px; bottom: -4px; font-size: 13px; line-height: 1; }
.smain { min-width: 0; }
.smatch { display: block; font-weight: 600; }
.sline { display: block; font-size: 13px; color: var(--muted); }
.stags { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; }
.stags .gtag { cursor: inherit; }
.sedge { text-align: right; }
@media (max-width: 560px) { .spotlist a { grid-template-columns: 44px minmax(0, 1fr) auto; }
                            .sday { grid-column: 1 / -1; } }
.guide { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 18px; align-items: start; }
.guide-intro { grid-column: 1 / -1; padding: 18px 20px; }
.guide-intro h2 { margin: 0 0 6px; font: 700 24px/1.1 var(--display); }
.guide-intro p { margin: 0; max-width: 80ch; color: var(--muted); }
.basics { grid-column: 1 / -1; padding: 6px 0 10px; } .basics h2 { margin: 0 0 4px; font: 700 24px/1.1 var(--display); } .basics > p { margin: 0; max-width: 80ch; color: var(--muted); }
.basics dl { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr)); gap: 0 36px; margin: 14px 0 12px; }
.basics dl div { padding: 11px 0; border-top: 1px solid var(--line); } .basics dt { font: 700 17px/1.25 var(--display); } .basics dt span { margin-left: 7px; color: var(--accent); }
.basics dd { margin: 3px 0 0; font-size: 15px; line-height: 1.5; }
.steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; counter-reset: step; }
.steps li { position: relative; padding: 14px 16px 12px 58px; counter-increment: step; }
.steps li::before { content: counter(step); position: absolute; left: 16px; top: 14px; width: 28px; height: 28px; border-radius: 50%;
                    display: grid; place-items: center; background: var(--accent); color: var(--accent-ink); font: 700 15px/1 var(--display); }
.steps h3 { margin: 2px 0 4px; font: 700 18px/1.2 var(--display); }
.steps p { margin: 0; font-size: 14.5px; line-height: 1.5; }
.steps .where { display: block; margin-top: 6px; font-size: 12.5px; color: var(--muted); }
.example { position: sticky; top: 12px; display: grid; gap: 10px; }
.example .k { display: block; font: 600 12.5px/1.2 var(--body); color: var(--muted); }
.example .label { font: 600 14px/1.2 var(--body); color: var(--muted); }
.example .read { padding: 12px 14px; font-size: 14px; line-height: 1.5; }
.example .read p { margin: 0 0 6px; } .example .read p:last-child { margin: 0; }
@media (max-width: 860px) { .guide { grid-template-columns: 1fr; } .example { position: static; } }
"""

# The basics for someone who has never read a betting line (Dylan, 2026-12-28 audit). One word for each idea on the whole site:
# 'gap' = our line against the market. 'Edge' is kept for the tested strategies only.
BASICS = [
    ('Spread', 'Bills −3', "The Bills are expected to win by 3. Bills −3 wins if they win by 4 or more. The other team at +3 wins if it "
     "wins the game or loses by 1 or 2. If the Bills win by exactly 3, bets are refunded. A half point, like −3.5, rules out a tie."),
    ('Total', 'O/U 47.5', "The points both teams score added together. The over wins at 48 or more, the under at 47 or fewer. O/U is short for over/under."),
    ('Odds', '−110', "The price of a bet. At −110 you risk $110 to win $100, so you have to win about 52.4% of the time just to break "
     "even. A plus price, like +150, means you risk $100 to win $150."),
    ('Win chance', '60%', "Used for hockey, where most bets are simply on who wins. The number in parentheses is the same chance written as odds: 60% is −150."),
    ('Market', '', "The line at the sportsbooks right now."),
    ('Gap', 'Bills 1.5', "How far our line is from the market. If we have Bills −4.5 and the market has Bills −3, the gap is 1.5 points toward "
     "the Bills. It is a reason to look closer, not a bet: on its own, a gap has been close to a coin flip."),
    ('Opener and close', '', "The opener is the first line posted for a game. The close is the last one before it starts, and usually the most accurate."),
    ('Lucky and Unlucky', '', "Lucky is a warning, not a compliment: the team has won more games than its play supports. An Unlucky team is better than its record looks."),
]

GUIDE_STEPS = [
    ('Start with the gap',
     "Open a sport's Games tab. The gap is how far our line is from the market, shown as the side our number likes. A big one "
     "is highlighted. Treat it as a reason to look closer, not a bet.",
     'Games tab · Gap'),
    ('Read the Research Assistant',
     "It looks for the reason our number and the market disagree: injuries, a quarterback change, recent form. If the news "
     "explains the difference, our number is probably missing something. Each card says when the notes arrive, or that none are coming.",
     'Game card · Research Assistant'),
    ('Read the line movement',
     "If the market has moved toward our number since it opened, others see it too. If it moved away, the market likely "
     "knows something: injury news, weather, sharp money.",
     'Game card · Line row'),
    ("Look for what the numbers can't see",
     "Ratings react slowly to news and don't see styles. Open the Matchup panel (does one team's strength hit the "
     "other's weakness?), check the Injury Wire (a missing quarterback or star can explain the whole gap), "
     "the weather on outdoor football games (wind of 15+ mph hurts passing and scoring), and any situational tags.",
     'Matchup panel · Injury Wire · Weather row · tags'),
    ('Check for luck',
     "Value Metrics compare each team's record with what its play supports. An Unlucky team has won fewer games than its play "
     "supports; a Lucky team has won more. The line largely prices luck in already, but it tells you how good a team "
     "really has been so far. Click a team name for its rating trend and results against the spread.",
     'Value Metrics · Luck · team pages'),
    ("Decide what you still don't know",
     "If the gap still has no explanation after these checks, it is worth your own deeper read and shopping for the best number. If "
     "news or weather explains it, move on. Nothing here is a pick: it is research for your own handicapping.",
     'Your call'),
]


def basics(lead):
    """The New to betting? section: on How to use, and on its own page for searches."""
    return (f'<section class="basics" id="basics"><h2>New to betting?</h2><p>{lead}</p><dl>'
            + ''.join(f'<div><dt>{theme.esc(t)}{f"<span>{theme.esc(ex_)}</span>" if ex_ else ""}</dt><dd>{theme.esc(d)}</dd></div>' for t, ex_, d in BASICS)
            + '</dl><p>Most people who bet lose money over time. Never bet more than you can afford to lose.</p></section>')


def guide():
    """The "How to use" tab: a step-by-step research routine next to an annotated example game card."""
    import extras as ex
    import weather as wx
    steps = ''.join(f'<li class="card"><h3>{theme.esc(t)}</h3><p>{theme.esc(body)}</p><span class="where">Where: {theme.esc(w)}</span></li>'
                    for t, body, w in GUIDE_STEPS)
    team = lambda name, rating, sig='': {'name': name, 'short': name.split()[-1], 'logo': None, 'rating': rating, 'sd': 4.0, 'signal': sig, 'color': ''}
    rows = (ex.line_move(3.5, 3.0, 4.5, 'Bills', 'Ravens', 'Opened')
            + wx.weather_row({'temp': 38, 'wind': 18, 'gust': 29, 'wet': 30}))
    card = theme.game_card('Sun 11/08 · 1:00 PM ET', '', team('Baltimore Ravens', 0.6),
                           team('Buffalo Bills', 2.9, theme.signal_pill(-1.2, 0.75, 1.5)), 'Bills −4.5', 'Bills −3',
                           edge=theme.edge_text(4.5, 3.0, 'Bills', 'Ravens'), move=rows, popup=True, facts=rows)
    read = ("<p><b>Gap:</b> we have Bills −4.5 against a market of −3, a 1.5-point gap toward Buffalo.</p>"
            "<p><b>Line:</b> the market has moved from −3.5 to −3, away from our number. Ask what it knows before "
            "trusting the gap.</p>"
            "<p><b>Outside the numbers:</b> 18 mph wind with gusts near 30 is a passing and scoring concern; check the "
            "Injury Wire too.</p>"
            "<p><b>Luck:</b> Buffalo is tagged Unlucky, with fewer wins than its play supports.</p>"
            "<p><b>Verdict:</b> mixed. A real lean, but the line move and the wind are open questions to run down first.</p>")
    return ('<div class="guide">'
            + basics('The eight things you need to read any game on this site.') +
            '<section class="card guide-intro"><h2>How to use AlphaPoint</h2>'
            '<p>A research routine for any game, about five minutes. Tap any <b>?</b> on the dashboards for a quick '
            'definition. On any sport page, <b>How to read a game</b> next to the tabs replays a 30-second walkthrough of one real game.</p></section>'
            f'<ol class="steps">{steps}</ol>'
            f'<div class="example"><span class="label">Example game (made-up numbers)</span>{card}'
            f'<section class="card read">{read}</section></div></div>')

LEAGUE_NAMES = {'NFL': 'NFL', 'NBA': 'NBA', 'NHL': 'NHL', 'EPL': 'Premier League', 'CFB': 'College football', 'CBB': 'College basketball'}


def league_mark(sport):
    """The league badge for a Best spots row: its short name in a ringed circle (no league logos: trademarks)."""
    cls = theme.team_badge('league_' + sport.lower(), sport, '27323d', '8b98a5')
    name = LEAGUE_NAMES.get(sport, sport)
    return (f'<span class="slogo" title="{theme.esc(name)}" role="img" aria-label="{theme.esc(name)}">'
            f'<span class="logo md img tb {cls}"></span></span>')


PROVEN_MIN_GAMES, BREAKEVEN = 100, 110 / 210


def proven_markets():
    """
    {(sport, 'Spread'|'Total')} that passed the end-to-end test (priced_value_test.json, refreshed monthly): the rule's
    picks, replayed out of sample at the opening line, won more than −110 needs over PROVEN_MIN_GAMES+ decided games,
    with the whole 95% range above 50%. Only these show in Priced value.
    """
    try:
        res = json.load(open(os.path.join(HERE, 'priced_value_test.json'), encoding='utf-8'))['results']
    except (OSError, ValueError, KeyError):
        return set()
    ok = set()
    for name, r in res.items():
        o = (r or {}).get('open') or {}
        if (o.get('decided') or 0) >= PROVEN_MIN_GAMES and (o.get('win_rate') or 0) > BREAKEVEN and (o.get('lo') or 0) > 0.5:
            sport, kind = name.split()
            # cbb_p4 = games with a Power 4 or Big East team: exactly the games the CBB page (and Best spots) shows
            ok.add((sport.replace('_p4', ''), 'Spread' if kind == 'spreads' else 'Total'))
    return ok


SLICE_NAMES, slice_label = sy.SLICE_NAMES, sy.slice_label      # shared with the game cards (systems.flv_items)


def proven_list(sport=None):
    """Every proven slice in segment_test.json (or one sport's), in words."""
    try:
        mk = json.load(open(os.path.join(HERE, 'segment_test.json'), encoding='utf-8'))['markets']
    except (OSError, ValueError, KeyError):
        return 'none yet'
    names = [slice_label(m.split('_')[0], m.split('_')[1], sl) for m, segs in mk.items()
             for sl, r in segs.items() if r.get('passed') and not r.get('off_best_spots') and m.split('_')[0] in ((sport,) if sport else BEST_SPORTS)
             and strict_proof(r.get('all') or {}, f'{m}|{sl}')]
    return ', '.join(names) or 'none yet'


BEST_SPORTS = ('nfl', 'cfb', 'cbb')   # the published sports only (2026-11-24; was nfl, cfb, cbb, nba)


def _day_sport_groups(rows, row_html):
    """Rows grouped by day, then sport (NFL, CFB, NBA, CBB), each in start-time order."""
    today = datetime.now().astimezone().date()
    order = ['NFL', 'CFB', 'NBA', 'CBB']
    groups = {}
    for s in sorted(rows, key=lambda s: s['sort']):
        groups.setdefault(s['dt'].date(), {}).setdefault(s['sport'], []).append(row_html(s))

    def label(d):
        nice = d.strftime('%a %b %d').replace(' 0', ' ')
        return f'Today · {nice}' if d == today else f'Tomorrow · {nice}' if (d - today).days == 1 else nice
    out = ''
    for d, sports in groups.items():
        n = sum(len(v) for v in sports.values())
        out += f'<h3 class="spotday">{theme.esc(label(d))} <span>{n} spot{"" if n == 1 else "s"}</span></h3>'
        for sp in sorted(sports, key=lambda x: order.index(x) if x in order else 99):
            out += (f'<h4 class="spotsport">{theme.esc(sp)} <span>{len(sports[sp])}</span></h4>'
                    f'<ol class="spotlist">{"".join(sports[sp])}</ol>')
    return out


def _labels(s):
    """Situational tags (teaser leg, bounce-back) as small labels. BUY/SELL signals are left off Best spots (Dylan,
    2026-11-16): replayed over past seasons they were a coin flip against the line, so they'd contradict the page."""
    tags = ''.join(f'<span class="gtag {"bounce" if t.startswith("Bounce") else "teaser max" if "★" in t else "teaser"}">'
                   f'{theme.esc(t)}</span>' for t, _ in s['tags'])
    return f'<span class="stags">{tags}</span>' if tags else ''


def _row(s, detail, right):
    when = 'Time TBD' if s.get('tbd') else s['dt'].strftime('%I:%M %p').lstrip('0') + ' ET'
    return (f'<li><a href="{theme.esc(s["page"])}"><span class="sday">{theme.esc(when)}</span>{league_mark(s["sport"])}'
            f'<span class="smain"><span class="smatch">{theme.esc(s["away"])} @ {theme.esc(s["home"])}</span>'
            f'<span class="sline">{detail}</span>{_labels(s)}</span><span class="sedge">{right}</span></a></li>')


SPOTS_LOG = 'best_spots_log.csv'     # every Best spots pick, first time listed (graded in the Sunday review)


def log_spots(rows):
    """Append each pick the first time it shows on Best spots: why, side, line at listing, win chance, proof."""
    import pandas as pd
    cols = ['listed', 'sport', 'gid', 'kick', 'reason', 'detail', 'kind', 'side', 'line', 'p', 'need']
    path = os.path.join(HERE, SPOTS_LOG)
    try:
        old = pd.read_csv(path, dtype={'gid': str})
    except (OSError, ValueError):
        old = pd.DataFrame(columns=cols)
    seen = set(zip(old['gid'].astype(str), old['reason'], old['detail']))
    now = datetime.now().astimezone().isoformat(timespec='minutes')
    new = []
    for s in rows:
        gid = s.get('gid') or s['page'].split('~g-')[-1] if '~g-' in s.get('page', '') else s.get('gid')
        if not gid:
            continue
        base = {'listed': now, 'sport': s['sport'].lower(), 'gid': str(gid), 'kick': s['kick']}
        for x in s.get('priced') or []:
            need = (110 / 210) * (1 - x.get('push', 0))
            new.append({**base, 'reason': 'priced', 'detail': x['proof']['slice'] + ' ' + x['kind'].lower(),
                        'kind': x['kind'].lower(), 'side': x.get('side'), 'line': x.get('line'), 'p': x['p'], 'need': round(need, 4)})
        for x in s.get('systems') or []:
            new.append({**base, 'reason': 'system', 'detail': x['key'], 'kind': x.get('kind'), 'side': x.get('side'),
                        'line': x.get('line'), 'p': None, 'need': None})
        if s.get('teaser'):
            team = s['teaser'][1]
            side = 'home' if team == s['home'] else 'away'
            new.append({**base, 'reason': 'teaser', 'detail': 'NFL teaser leg', 'kind': 'teaser', 'side': side,
                        'line': s.get('market_num'), 'p': None, 'need': None})
        if s.get('watch'):
            new.append({**base, 'reason': 'watch', 'detail': s['watch']['label'] + ' pts', 'kind': 'spread',
                        'side': s['watch']['toward'], 'line': s.get('market_num'), 'p': None, 'need': None})
    new = [r for r in new if (r['gid'], r['reason'], r['detail']) not in seen]
    if new:
        pd.concat([old, pd.DataFrame(new, columns=cols)], ignore_index=True).to_csv(path, index=False)


TIMING = {    # which line an edge was tested against: (css class, label, plain-English meaning). Research wording,
              # not betting instructions (Dylan, 2026-11-23 skeptic audit: 'Bet early' read like a pick service)
    'early': ('early', 'Opener edge', 'Tested against the opening line; in past seasons it was mostly gone by game time. The '
                                      'further the current line is from the opener shown, the less of it is left.'),
    'kick': ('kick', 'Holds to the close', 'Held up against the closing line too, not just the opener.'),
    'late': ('late', 'Game-day', 'Depends on game-day conditions (the wind forecast) and was tested at the closing line, so '
                                 'it means the most once the forecast is settled.'),
    'range': ('range', 'Line range', 'The rule is about the line itself (+1.5 to +3): it applies while the line is in that '
                                     'range and drops out if it moves past it.'),
    'timing': ('timing', 'Timing only', 'Not a value call: in past seasons the line usually moved toward our number, so if '
                                        'you like this side, earlier has been better.'),
}
SYSTEM_BASIS = {   # what each Best spots system is built on
    'cfb_v2_open': 'AlphaPoint CFB model (v2)', 'cbb_v2_open': 'AlphaPoint CBB model (v2)',
    'cbb_3p_fade': 'Stat: 3-point shooting (luck regresses)', 'nfl_wind_under': 'Situation: wind forecast',
    'nfl_bye_edge': 'Situation: rest (bye week)', 'nfl_div_under': 'Situation: division game',
    'nfl_high_total_under': 'Situation: very high total',
}
STRATEGY_SHORT = sy.NAMES   # chips, rows and the Strategies page all use the same names (systems.py)
_SYS = None


def system_timing(key):
    """Opener edge unless the system held up at the close (then holds to the close); wind needs the game-day forecast."""
    global _SYS
    if _SYS is None:
        try:
            _SYS = {k: r for rs in json.load(open(os.path.join(HERE, 'system_test.json'), encoding='utf-8'))
                    .get('systems', {}).values() for k, r in rs.items()}
        except (OSError, ValueError):
            _SYS = {}
    if key == 'nfl_wind_under':
        return 'late'
    r = _SYS.get(key) or {}
    return 'kick' if r.get('bench') == 'close' or r.get('holds_to_close') else 'early'


def _badge(t):
    cls, label, tip = TIMING[t]
    return f'<span class="tm {cls}" title="{theme.esc(tip)}">{label}</span>'


OPEN_SOURCE = {'cfbd': 'the real opening line (CollegeFootballData)'}


def first_seen_times():
    """{gid: when our hourly log first saw a spread} from line_history_{sport}.csv, for 'first seen' openers."""
    out = {}
    for sp in BEST_SPORTS:
        try:
            h = pd.read_csv(os.path.join(HERE, f'line_history_{sp}.csv'), dtype={'game_id': str}).dropna(subset=['market'])
        except (OSError, ValueError):
            continue
        for gid, ts in h.sort_values('ts').groupby('game_id')['ts'].first().items():
            out[gid] = ts
    return out


def opener_html(s, kind, side, now, seen):
    """
    'Opener Duke −12 → now −13.5 · 1.5 pts already gone' for a Bet-early pick, plus where the opener came from.
    side: home / away / over / under; now: the current line (home margin for spreads, the total for totals).
    Returns (short line for the one-line row, sentence for the details), or ('', '') when no opener is known.
    """
    if now is None or now != now:
        return '', ''
    if kind.lower() == 'spread':
        o = s.get('open_num')
        if o is None:
            return '', ''
        team = s['home'] if side == 'home' else s['away']
        own = (lambda m: m) if side == 'home' else (lambda m: -m)
        o_txt, n_txt = sy._side(team, own(o)), sy._side(team, own(now)).split()[-1]
        gone = (now - o) if side == 'home' else (o - now)          # + = the line moved toward this side (worse price)
        src = s.get('open_src')
        when = seen.get(str(s.get('gid')))
        where = OPEN_SOURCE.get(src) or ('the first line our hourly check saw'
                                         + (f', {pd.Timestamp(when).tz_convert("America/New_York").strftime("%a %b %d %I:%M %p").replace(" 0", " ")} ET'
                                            if when else ''))
    else:
        o = s.get('open_total')
        if o is None:
            return '', ''
        o_txt, n_txt = f'{side.title()} {o:g}', f'{now:g}'
        gone = (o - now) if side == 'under' else (now - o)
        where = 'the first total our hourly check saw'
    gone = round(gone * 2) / 2
    pts = lambda v: f'{v:g} pt{"" if v == 1 else "s"}'
    move = ('same as the opener' if gone == 0 else f'{pts(gone)} already gone' if gone > 0
            else f'{pts(-gone)} better than the opener')
    cls = 'gone' if gone > 0 else 'better' if gone < 0 else ''
    short = f'<span class="sopenline">Opener {theme.esc(o_txt)} → now {theme.esc(n_txt)} · <span class="{cls}">{move}</span></span>'
    long_ = (f'<span class="sproof">Opener: <b>{theme.esc(o_txt)}</b>, {theme.esc(where)}. Now {theme.esc(n_txt)}: '
             f'{move}. This edge was measured against the opener, so the closer you can get to it, the more is left.</span>')
    return short, long_


def _reason(timing, main, basis, record, tip=''):
    return (f'<span class="sr">{_badge(timing)}{main}<span class="sproof"'
            + (f' title="{theme.esc(tip)}"' if tip else '') + f'>Based on: {theme.esc(basis)} · {theme.esc(record)}</span></span>')


strict_proof = sy.strict_proof                                  # shared with the game cards (systems.flv_items)


FX = {}        # game id -> its featured card's HTML, with its sport's pop-up files named on it (collect_featured)


def collect_featured(page):
    """
    Move a built league page's featured games to the home page (Dylan, 2026-12-22; a page of their own before that): keep
    each card in FX and take the tab off the league page. A page kept from the last good build has none left, so its
    games come from the last home page.
    """
    stem, path = page[:-5], os.path.join(SITE, page)
    with open(path, encoding='utf-8') as f:
        s = f.read()
    sec = re.search(r'<section class="page" id="featured">(.*?)</section>(?=<section class="page"|</div></main>)', s, re.S)
    if sec:
        html = sec.group(1)
        attr = lambda el: (re.search(rf'id="{el}"[^>]*data-src="([^"]+)"', s) or [None, ''])[1]
        games = (re.search(r'<section class="page" id="(sched|games|week)"', s) or [None, 'games'])[1]
        tag = f'data-teams="{attr("team-data")}" data-mu="{attr("mu-src")}" data-href="{page}#{games}" '
        s = s.replace(sec.group(0), '', 1)
        s = re.sub(r'<button data-page="featured" role="tab">.*?</button>', '', s, count=1)
    else:
        html, tag = '', ''
        for name in ('index.html', 'featured.html'):        # featured.html: the last build before the two were merged
            old = os.path.join(LAST_SITE, name)
            if os.path.exists(old):
                with open(old, encoding='utf-8') as f:
                    s0 = f.read()
                html += s0.split('<section class="page" id="spots">')[0] if name == 'index.html' else s0
    for part in html.split('<article class="card fx" ')[1:]:
        part = part[:part.rindex('</article>') + 10]
        if f'data-sport="{stem}"' not in part[:200 + len(tag) + 300]:
            continue
        gid = re.search(r'data-gid="([^"]+)"', part)
        if gid:
            FX[gid.group(1)] = f'<article class="card fx" {tag}{part}'
    if sec:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(s)


_BADGES = {}     # team -> its badge rules


def fx_css(cards):
    """The team badge rules these cards use, from the league pages (each league page only carries its own teams)."""
    if not _BADGES:                # read once: every game page asks (game_pages.py)
        for page in sorted(ACTIVE):
            path = os.path.join(SITE, page)
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    for m in re.finditer(r'(?:\.logo)?\.(tb-[\w-]+)(?:::before|::after)?\{[^}]*\}', f.read()):
                        _BADGES.setdefault(m.group(1), {})[m.group(0)] = 1
    return '\n'.join(r for t in sorted(set(re.findall(r'\btb-[\w-]+', cards))) for r in _BADGES.get(t, ()))


def fx_extra():
    """The team and matchup pop-up shells; each card says which sport's data they load."""
    import extras as ex
    import matchups as mu
    return ex.team_modal({}) + mu.templates({})


FX_SCRIPT = """<script>
(function () {
  const all = document.getElementById('featured'), top = document.querySelector('.hometop'), links = Array.from(document.querySelectorAll('.seeall'));
  if (!all || !top) return;
  const bs = Array.from(all.querySelectorAll('.fxfilter button')), lead = top.querySelector('.lead'), few = top.lastElementChild;
  links.forEach(a => { a.dataset.more = a.textContent; });
  const url = h => { try { history.replaceState(null, '', h || location.pathname); } catch (e) {} };
  const pick = v => {
    if (!bs.some(b => b.dataset.v === v)) v = '';
    bs.forEach(b => b.setAttribute('aria-pressed', b.dataset.v === v ? 'true' : 'false'));
    all.querySelectorAll('.fx').forEach(c => { c.hidden = !!v && c.dataset.sport !== v; });
    all.querySelectorAll('.fxgrid').forEach(g => {
      const none = !Array.from(g.querySelectorAll('.fx')).some(c => !c.hidden); g.hidden = none; g.previousElementSibling.hidden = none; g.style.display = none ? 'none' : '';
    });
    top.hidden = !!all.offsetParent && (!lead || !!v && lead.querySelector('.fx').dataset.sport !== v);
  };
  const show = (on, v) => {
    all.hidden = !on; few.hidden = on; top.classList.toggle('allopen', on); if (!on) top.hidden = false;
    links.forEach(a => { a.setAttribute('aria-expanded', on); if (a.closest('.homehead')) a.textContent = on ? 'Show less' : a.dataset.more; });
    pick(v || '');
  };
  links.forEach(a => a.addEventListener('click', e => { e.preventDefault(); const on = all.hidden; show(on); url(on ? '#featured' : '');
    if (on && !a.closest('.homehead')) { all.style.scrollMarginTop = '120px'; all.scrollIntoView(); } }));
  bs.forEach(b => b.addEventListener('click', () => { pick(b.dataset.v); url('#featured' + (b.dataset.v ? '~' + b.dataset.v : '')); }));
  const go = () => { const m = /^#featured(?:~([a-z]+))?$/.exec(location.hash); if (m) { showTab('home'); show(true, m[1]); } };
  addEventListener('load', go); addEventListener('hashchange', go);
})();
</script>"""


def all_featured(skip):
    """(how many, html) of every featured game but the lead, soonest first: what "See all" opens on the home page (Dylan, 2026-12-22)."""
    now = datetime.now().astimezone()
    tv = {}
    for sport in BEST_SPORTS:
        try:
            with open(os.path.join(HERE, f'spots_{sport}.json'), encoding='utf-8') as f:
                tv.update({str(x.get('gid')): (x.get('feat') or {}).get('tv') for x in json.load(f)})
        except (OSError, ValueError):
            continue
    rows = []
    for gid, card in FX.items():
        m = re.search(r'data-kick="([^"]+)"', card)
        if gid == skip or not m or 'class="card game gx final' in card:
            continue
        t = datetime.fromisoformat(m.group(1))
        t = t.astimezone() if t.tzinfo else t.replace(tzinfo=now.tzinfo)
        if (now - t).total_seconds() > 5 * 3600:
            continue
        if tv.get(gid) and theme.esc(tv[gid]) not in card[:card.index('<header>')]:
            card = card.replace('</span><span></span></header>', f'</span><span>{theme.esc(tv[gid])}</span></header>', 1)
        rows.append((t, gid, card, re.search(r'data-sport="([^"]+)"', card).group(1)))
    rows.sort(key=lambda r: r[0])

    def day(t):
        n = (t.date() - now.date()).days
        return 'Today' if n <= 0 else 'Tomorrow' if n == 1 else 'This week' if n < 7 else 'Later'
    groups = {}
    for r in rows:
        groups.setdefault(day(r[0]), []).append(r[2])
    have = {r[3] for r in rows}
    order = [p[:-5] for p, _ in theme.SITE_NAV if p[:-5] in have]
    chips = ''.join(f'<button type="button" data-v="{v}" aria-pressed="{"false" if v else "true"}">{lbl}</button>'
                    for v, lbl in [('', 'All')] + [(x, x.upper()) for x in order])
    cards = ''.join(f'<h3 class="fxday">{d}</h3><div class="fxgrid">{"".join(g)}</div>' for d, g in groups.items())
    body = ((f'<div class="fxfilter" role="group" aria-label="Sport">{chips}</div>' if len(order) > 1 else '') + cards if rows else
            '<p class="hint">No featured games right now. Every game is on its sport\'s page.</p>')
    body += theme.method_note(
        'The gap is how far apart our line and the market are. Featured games: prime time and showcase games in the NFL, ranked matchups and upset watches in '
        'college, and a Game of the Day in the NBA and NHL. Research, not picks.')
    return len(rows), body


TOP_ROWS = None


def best_spots():
    """
    The home page's Best spots, built only on what has held up in testing (2026-11-16):
      Priced value    every spread or total that clears -110 at our fair number (valuation.py / totals.py)
      Teaser legs     NFL underdogs that fit the teaser research (~77% of legs out of sample)
      Line-move watch our number sits in a gap size whose line has moved toward us 58%+ of the time (backtest)
    BUY/SELL signals and the bounce-back tag ride along as labels but don't put a game on the list (the tags were a coin
    flip against the line). Next 7 days, no cap. Guard-flagged games (news moves, lopsided college lines) stay off.
    """
    spots = []
    for sport in BEST_SPORTS:
        try:
            with open(os.path.join(HERE, f'spots_{sport}.json'), encoding='utf-8') as f:
                spots += json.load(f)
        except (OSError, ValueError):
            continue
    now = datetime.now().astimezone()
    # one list, by day then sport: each game shows every reason it qualifies (Dylan, 2026-11-16)
    rows = []
    for s in spots:
        s['dt'] = datetime.fromisoformat(s['kick'])
        s['sort'] = s['dt'] + timedelta(hours=23, minutes=59) if s.get('tbd') else s['dt']
        if s['sort'] <= now or s['dt'] > now + timedelta(days=7):
            continue
        if s.get('hold'):          # QB change / news explains the gap (gap_research.lean_hold): not a spot at all
            continue
        if 'lopsided' in (s.get('flags') or []):   # 20+ point college lines (Dylan, 2026-11-23: 'Winthrop +42.5')
            continue
        s['teaser'] = next(((label, team) for label, team in s['tags'] if label.startswith('Teaser')), None) \
            if sy.criteria_ok('teaser') else None
        s['systems'] = [x for x in s.get('systems') or [] if not x.get('tracking')]   # strict bar only (systems.strict)
        flagged = bool(s.get('flags'))                              # big news move / lopsided: our number isn't trusted
        s['priced'] = [] if flagged else [x for x in s.get('priced') or [] if x.get('proof') and strict_proof(
            x['proof'], f"{s['sport'].lower()}_{x['kind'].lower()}|{x['proof']['slice']}")]
        s['watch'] = None          # Early Bird Watch is a timing note, not a bet: game cards only (Dylan, 2026-11-19)
        # mixed signals (2026-11-23 audit): tested strategies on both sides of one spread -> neither is listed
        sides = {x.get('side') for x in s['systems'] if x.get('kind', 'spread') == 'spread'}
        sides |= {x.get('side') for x in s['priced'] if x.get('kind') == 'Spread'}
        if s['teaser']:
            sides.add('home' if s['teaser'][1] == s['home'] else 'away')
        if {'home', 'away'} <= sides:
            continue
        # our ratings lean the other way from what is listed: say so on the row
        lean = s.get('edge_side')
        s['lean_note'] = bool(lean and sides & {'home', 'away'} and
                              ({'home': s['home'], 'away': s['away']}[next(iter(sides & {'home', 'away'}))] != lean))
        if s['priced'] or s['teaser'] or s['systems'] or s['watch']:
            rows.append(s)

    seen = first_seen_times()

    def reasons(s):
        """Every reason this game is listed: (strategy key, timing, short pick, detail html, opener line)."""
        out = []
        for x in s['priced']:
            opener = s.get('open_spread') if x['kind'] == 'Spread' else (
                f'{x["text"].split()[0]} {s["open_total"]:g}' if s.get('open_total') else None)
            pr = x['proof']
            label = slice_label(s['sport'], x['kind'], pr['slice'])
            tip = (f'Typically beats the opener: past {label} picks won {100 * pr["rate"]:.0f}% of {pr["n"]:,} against the '
                   f'opening line' + (f', and the line moved our way by the close {100 * pr["clv"]:.0f}% of the time' if pr.get('clv') else '')
                   + ('.' if pr.get('holds_to_close') else '. The edge is usually gone by the close.'))
            t = 'kick' if pr.get('holds_to_close') else 'early'
            op = opener_html(s, x['kind'], x.get('side'), x.get('line'), seen) if t == 'early' else ('', '')
            out.append(('priced', t, x['text'], _reason(
                t, f'{x["kind"]} <b>{theme.esc(x["text"])}</b> covers {100 * x["p"]:.1f}%, needs '
                   f'{100 * (110 / 210) * (1 - x.get("push", 0)):.1f}% at −110'
                   + (f' (push {100 * x["push"]:.0f}%)' if x.get('push', 0) >= 0.03 else '')
                   + (f' · opened {theme.esc(opener)}' if opener else '') + f' · {sy.NAMES["priced"]}',
                f'our ratings, priced ({label})', f'{100 * pr["rate"]:.0f}% of {pr["n"]:,} vs the opener', tip) + op[1], op[0]))
        for x in s['systems']:
            k = x.get('key') or 'system'
            t = system_timing(k)
            pick = re.sub(r' \(opened [^)]*\)', '', x['pick'])
            op = opener_html(s, x.get('kind', 'spread'), x.get('side'), x.get('line'), seen) if t == 'early' else ('', '')
            out.append((k, t, pick, _reason(t, f'<b>{theme.esc(pick)}</b> · {theme.esc(sy.NAMES.get(k, x["label"]))}',
                                            SYSTEM_BASIS.get(k, 'Situation'), x['record']) + op[1], op[0]))
        if s['teaser']:
            leg = s['teaser'][0].replace('Teaser ', '').replace('★ ', '')
            out.append(('teaser', 'range', f'{s["teaser"][1]} teaser leg',
                        _reason('range', f'<b>{theme.esc(leg)}</b> · {sy.NAMES["teaser"]}',
                                "NFL teaser rules (our 2015-25 study)",
                                'about 77% of legs won; needs −110 or better on the two-team teaser'), ''))
        if s['watch']:
            w = s['watch']
            side = s['home'] if w['toward'] == 'home' else s['away']
            out.append(('watch', 'timing', f'Watch {side}', _reason(
                'timing', f'Ours {theme.esc(s["ours"])} vs market {theme.esc(s["market"])}: watch '
                          f'<b>{theme.esc(side)}</b> · {sy.NAMES["watch"]}',
                'our ratings vs the market', f'gaps of {w["label"]} pts moved toward our number '
                f'{100 * w["rate"]:.0f}% of {w["n"]:,}'), ''))
        return out

    def row_html(s, rs):
        """One line per game (pick, matchup, strategy, when-to-bet badge); tap for the reasons and the game card."""
        when = 'Time TBD' if s.get('tbd') else s['dt'].strftime('%I:%M %p').lstrip('0') + ' ET'
        keys = list(dict.fromkeys(k for k, *_ in rs))
        src = ' · '.join(STRATEGY_SHORT.get(k, 'System') for k in keys)
        right = ''
        if s['priced']:
            best = max(s['priced'], key=lambda x: x['ev'])
            need = (110 / 210) * (1 - best.get('push', 0))
            cls = 'pv'          # one style: the size of the margin over -110 did not predict results (2026-11-19 tier check)
            tip = (f'{best["kind"]} {best["text"]}: wins {100 * best["p"]:.1f}%, needs {100 * need:.1f}% at −110 · '
                   f'about {100 * best["ev"]:+.1f}¢ per $1')
            right = (f'<span class="{cls}" title="{theme.esc(tip)}">{100 * best["p"]:.1f}%'
                     f'<small> / {100 * need:.1f}% needed</small></span>')
        more = f' · {len(rs)} reasons' if len(rs) > 1 else ''
        m = re.fullmatch(r'(.+?) \((.+)\)', rs[0][2])                 # 'UConn −3.5 (opponent 9 pts better ...)'
        pick, because = m.groups() if m else (rs[0][2], '')
        return (f'<li data-sport="{theme.esc(s["sport"])}" data-strat="{" ".join(keys)}"><details class="spot"><summary>'
                f'<span class="smain"><span class="sline">{theme.esc(when)} · {theme.esc(s["sport"])} · {theme.esc(s["away"])} @ {theme.esc(s["home"])}</span>'
                f'<span class="smatch">{theme.esc(pick)}</span>'
                f'<span class="swhy"><b>{theme.esc(src)}</b>{": " + theme.esc(because) if because else ""}{more}</span>{rs[0][4]}</span>'
                f'<span class="sedge">{_badge(rs[0][1])}{right}</span></summary>'
                f'<div class="sdetail">{"".join(r[3] for r in rs)}{_labels(s)}'
                + (f'<p class="hint">Our own ratings lean the other way here (ours {theme.esc(s["ours"])}, market '
                   f'{theme.esc(s["market"])}). This row rests on the strategy\'s own test, not on our ratings.</p>'
                   if s.get('lean_note') else '')
                + 
                f'<a class="sopen" href="{theme.esc(s["page"])}">Open game card →</a>'
                f'<a class="sopen sabout" href="#spotsguide" onclick="showTab(\'spotsguide\'); '
                f'document.getElementById(\'strat-{keys[0]}\').closest(\'details,section\').open = true; '
                f'document.getElementById(\'strat-{keys[0]}\').scrollIntoView(); return false">'
                f'What is {theme.esc(STRATEGY_SHORT.get(keys[0], "this"))}? →</a></div></details></li>')

    global TOP_ROWS
    TOP_ROWS = rows             # the private Top Plays start from exactly these rows (top_plays.py)
    log_spots(rows)
    today = datetime.now().astimezone().date()
    main, watch_only = [], []
    for s in sorted(rows, key=lambda s: s['sort']):
        rs = reasons(s)
        rs.sort(key=lambda r: r[0] == 'watch')                       # a real edge leads; the timing note goes last
        (watch_only if all(r[0] == 'watch' for r in rs) else main).append((s, rs))

    def label(d):
        nice = d.strftime('%a %b %d').replace(' 0', ' ')
        return f'Today · {nice}' if d == today else f'Tomorrow · {nice}' if (d - today).days == 1 else nice
    days = {}
    for s, rs in main:
        days.setdefault(s['dt'].date(), []).append(row_html(s, rs))
    body = ''.join(
        f'<details class="sgroup"{" open" if (d - today).days <= 1 else ""}><summary class="spotday">{theme.esc(label(d))}'
        f' <span><span class="scount">{len(v)}</span></span></summary><ol class="spotlist">{"".join(v)}</ol></details>'
        for d, v in days.items())
    if watch_only:
        body += (f'<details class="sgroup swatch"><summary class="spotday">{sy.NAMES["watch"]} <span>timing notes, not bets · '
                 f'<span class="scount">{len(watch_only)}</span></span></summary><ol class="spotlist">'
                 + ''.join(row_html(s, rs) for s, rs in watch_only) + '</ol></details>')
    # filter chips: sport and strategy, built from what is listed now (counts include the watch section)
    allr = main + watch_only
    sports = {}
    strats = {}
    for s, rs in allr:
        sports[s['sport']] = sports.get(s['sport'], 0) + 1
        for k in dict.fromkeys(r[0] for r in rs):
            strats[k] = strats.get(k, 0) + 1
    chip = lambda k, v, txt, on=False: (f'<button type="button" class="schip" data-k="{k}" data-v="{theme.esc(v)}" '
                                        f'aria-pressed="{"true" if on else "false"}">{theme.esc(txt)}</button>')
    order = ['NFL', 'CFB', 'NBA', 'CBB']
    filters = ('<div class="sfilters" role="group" aria-label="Filter by sport">' + chip('sport', 'all', 'All sports', True)
               + ''.join(chip('sport', sp, f'{sp} {n}') for sp, n in sorted(sports.items(), key=lambda x: order.index(x[0]) if x[0] in order else 9))
               + '</div><div class="sfilters" role="group" aria-label="Filter by strategy">' + chip('strat', 'all', 'All strategies', True)
               + ''.join(chip('strat', k, f'{STRATEGY_SHORT.get(k, "System")} {n}')
                         for k, n in sorted(strats.items(), key=lambda x: (x[0] == 'watch', -x[1]))) + '</div>') if len(allr) > 5 else ''     # a short list needs no filters
    script = r"""<script>(function(){var root=document.querySelector('.spots');if(!root)return;var f={sport:'all',strat:'all'};
function apply(){var any=false;root.querySelectorAll('li[data-sport]').forEach(function(li){var ok=(f.sport==='all'||li.dataset.sport===f.sport)&&(f.strat==='all'||li.dataset.strat.split(' ').indexOf(f.strat)>=0);li.hidden=!ok;if(ok)any=true;});
var filtered=f.sport!=='all'||f.strat!=='all';root.querySelectorAll('details.sgroup').forEach(function(g){var n=g.querySelectorAll('li[data-sport]:not([hidden])').length;g.hidden=!n;g.querySelector('.scount').textContent=n;if(filtered&&n)g.open=true;});
var none=root.querySelector('.sfnone');if(none)none.hidden=any;}
root.querySelectorAll('.schip').forEach(function(c){c.addEventListener('click',function(){var k=c.dataset.k;f[k]=c.dataset.v;root.querySelectorAll('.schip[data-k="'+k+'"]').forEach(function(x){x.setAttribute('aria-pressed',x.dataset.v===f[k]?'true':'false');});apply();});});})();</script>"""
    if not allr:
        body = '<p class="hint spotnone">Nothing qualifies in the next 7 days.</p>'
    return ('<section class="card spots"><p class="pagelead">Games in the next 7 days where a strategy that passed our tests applies. Research, '
            'not picks. <a href="#spotsguide" onclick="showTab(\'spotsguide\'); window.scrollTo(0, 0)">See the strategies</a></p>'
            + filters + body
            + ('<p class="hint spotnone sfnone" hidden>Nothing matches these filters.</p>' + script if allr else '')
            + '</section>')


# Info tab: what each dashboard tab shows (dashboard → [(tab, description)])
INFO = [      # high level on purpose (Dylan, 2026-12-07): what goes in and how to read it, never weights, formulas or settings
    ('How our ratings are built', [
        ('What a rating is', "How many points better or worse a team is than an average team in its league (goals in the NHL). "
                             "Take the gap between two teams, add home field, and you have our line for the game."),
        ('The idea', "Final scores can mislead. A team can win ugly, or lose on one bad bounce. So our football and college "
                     "basketball models look at how a team plays, adjust for who it has played, and count recent games more. "
                     "Early in a season they lean on last year, and that fades as real games come in."),
        ('NFL', "Our own model, built from every play of the season: how well each team moves the ball and how well it stops "
                "the other team. A backup quarterback is not in the rating. The card shows separately what a change like that "
                "is usually worth."),
        ('College football', "Our own model, built from how efficient teams are, their big plays, the battle up front, turnovers "
                             "and scoring. Each team starts from last season, adjusted for the players and talent it has now. "
                             "A bigger home crowd means a bigger home advantage."),
        ('College basketball', "Our own model of each team's offense, defense and pace, built from every Division I box score. "
                               "Each team starts from last season, adjusted for who left and who transferred in. Crowd size, "
                               "long road trips, altitude and senior night make small changes to the home advantage."),
        ('NBA and NHL', "These work differently. We read each team's strength from the betting lines of its recent games, plus "
                        "the final scores. So our number is roughly where the line would be if nothing had changed. When "
                        "today's line is far from it, something probably has: an injury, a goalie, rest."),
        ('How good are they?', "Good, but the final betting line is still a little more accurate than our models on average. "
                               "That is why we treat a big difference as a question to research, not an answer."),
        ('What we keep to ourselves', "We tell you what goes into our numbers and how to read them. The exact formulas, weights "
                                      "and settings are ours."),
    ]),
    ('How to think about the numbers', [
        ('Gap', "How far our line is from the market. " + theme.EDGE_NOTE + " In the NBA and NHL "
                         "it has not predicted results either. Use it to find games worth a closer look."),
        ('Research Assistant', "Looks for the reason we and the market disagree: injuries, lineup changes, recent news. If the "
                               "news explains the difference, the market is probably right and our number is behind. If "
                               "nothing explains it, the game is more interesting. It is written with AI and links its sources."),
        ('Line movement', "Where the line started and where it is now. A move toward our number means others see it the same "
                          "way. A move away usually means news, and a big move gets a warning on the card."),
        ('Sharp market', "The line at Pinnacle, a sportsbook known for taking bets from professionals. It is a good "
                         "check on whether the line you see is in step with the sharpest one."),
        ('Lucky and Unlucky', "Compares a team's record with how it has actually played. Unlucky teams have fewer wins than they "
                              "earned, and Lucky teams have more. It tells you the record may be fooling people. It is not a "
                              "bet on its own: in past seasons these tags were a coin flip against the spread."),
        ('Matchup', "Where one team's strength meets the other team's weakness. Good context, but it does not change our line."),
        ('Injuries', "The Injury Wire lists only news that can move a line. Where a card shows points next to a player, that is our "
                     "estimate of what his team loses without him."),
        ('Weather', "Forecasts for outdoor football games. Wind matters most: 15 mph or more hurts passing and kicking."),
        ('Blowouts', "In college games with a line of 20 or more points, the market has been clearly better than ratings. We "
                     "still show our number, but we mark it low confidence and keep the game off Best spots."),
    ]),
    ('Where Lucky and Unlucky come from', [
        ('NFL and college football', "How well a team has played on each down, and what the betting market expected, against its "
                                     "actual wins. NFL turnover margin is shown next to it, since turnovers are partly luck."),
        ('College basketball and NBA', "Scoring margin, hot or cold shooting that tends to even out, and what the market expected, "
                                       "against actual wins. Close-game records are shown too."),
        ('NHL', "The quality of chances a team creates and allows, and its goal difference, against its points in the "
                "standings. A great goalie can look like luck here, so check the goalie table."),
    ]),
    ('Best spots and how we test', [
        ('What is listed', "Upcoming games where a strategy that passed all of our tests applies. The Strategies tab explains "
                           "each one, its record, and what we are still tracking."),
        ('How a strategy gets in', "It has to beat the line in both the earlier and later years we tested, over at least 300 "
                                   "games, by more than luck would explain, and still be working in recent seasons. Most ideas "
                                   "we test fail."),
        ('How it gets out', "We keep scoring every strategy on new games. If it stops working, it is paused."),
        ('What is left out', "Games where news explains why we differ from the market, college bowl games, and blowouts. The NBA and NHL have nothing "
                             "listed until a strategy there passes."),
    ]),
    ('How the site updates', [
        ('Every hour', "Lines, scores and ratings refresh every hour from 7 AM to 1 AM ET. The time is at the top of each page."),
        ('Research notes', "The Research Assistant runs several times a day. Each card says when its notes arrive, or that none "
                           "are coming."),
        ('Research, not picks', "Everything here is a starting point for your own decisions, not a list of bets to copy. No model "
                                "sees everything that moves a game."),
        ('Disclaimer', "For information and entertainment. Not financial or gambling advice."),
    ]),
]


def run(script):
    env = {**os.environ, 'CFB_NO_BROWSER': '1', 'NFL_NO_BROWSER': '1', 'CBB_NO_BROWSER': '1', 'NBA_NO_BROWSER': '1', 'NHL_NO_BROWSER': '1', 'EPL_NO_BROWSER': '1', 'GOLF_NO_BROWSER': '1', 'MLB_NO_BROWSER': '1', 'PYTHONIOENCODING': 'utf-8'}
    print(f'\n=== {script} ===', flush=True)
    r = subprocess.run([sys.executable, script], cwd=HERE, env=env)
    return r.returncode == 0


STRATEGY_GUIDE = [   # (key, sports, what it does, why it can work) -- plain English for the Strategies page
    ('cfb_v2_open', 'College football',
     'Our own college football model rates every team on a dozen stats (how often plays succeed, big plays, havoc '
     'plays like sacks and tackles for loss, how well the line blocks), each adjusted for who the team has played. From '
     'week 5 on, when our number is 3 or more points away from the opening line, it backs our side.',
     'The opener is the softest line of the week: it is posted before most bettors weigh in. In past seasons the line '
     'moved toward our number about 70% of the time, so the edge is real but mostly gone by kickoff.'),
    ('cbb_v2_open', 'College basketball',
     'The basketball version: our model rates every team on shooting, turnovers, rebounding, free throws and pace, '
     'adjusted for opponent. From November 15 on, when our number is 5 or more points from the opening line, it backs '
     'our side.',
     'Same idea as the football one: openers on hundreds of college basketball games are hard to set well. Its record '
     'covers less than two seasons of opening lines, so treat it as newer and less tested than the football version.'),
    ('cbb_3p_fade', 'College basketball',
     'Compares each team\'s 3-point shooting with the 3-point shooting it allows. When one team is 7+ points better at '
     'that than its opponent, it backs the other team (the one that has been "bricking").',
     'A few weeks of 3-point shooting is mostly luck, especially what opponents shoot against you. The market treats a '
     'hot or cold streak as real. This one held up against the closing line too, every season from 2022 on.'),
    ('priced', 'NFL, college football, college basketball',
     'We take our projected line, move it most of the way back toward the market (in the past only part of a '
     'disagreement turned out to be real), and work out how often each side covers at the posted number. A game is '
     'listed when that beats what −110 odds need, but only in markets where this exact rule has beaten the opener '
     'before.',
     'It is our ratings, priced honestly. The markets where it has passed so far: {proven}.'),
    ('nfl_bye_edge', 'NFL',
     'A team coming off its bye week, playing a team that did not have one. Backs the rested team.',
     'Two weeks to prepare and heal. The market prices some of it, but in past seasons not all of it at the opener.'),
    ('nfl_div_under', 'NFL',
     'Division rivals play twice a year. This backs the under in those games.',
     'Defenses know the opposing scheme well, which tends to keep scores down more than the total expects.'),
    ('nfl_high_total_under', 'NFL',
     'When a game\'s total is among the highest 10% of the season, it backs the under.',
     'The public loves overs in expected shootouts, and the very highest totals have been set a little too high.'),
    ('nfl_wind_under', 'NFL',
     'Outdoor games with 15+ mph wind in the forecast (checked within 48 hours of kickoff). Backs the under.',
     'Wind hurts deep passing and kicking. It was tested on game-time wind, so it means the most once the forecast settles.'),
    ('teaser', 'NFL',
     'Six-point teasers on underdogs of +1.5 to +3, moving them through 3 and 7 (the two most common final margins), in '
     'games with a total of 46 or lower or a division matchup.',
     'Low-scoring games land on 3 and 7 even more often. A two-team teaser at −120 needs each leg to win about 74%; '
     'these legs won about 77% in the years the rule was not built on (2015–25).'),
    ('watch', 'NFL, college basketball',
     'Not a bet. Our number is far enough from the market that, in past seasons, the line moved toward ours most of '
     'the time (NFL gaps of 2+ points, college basketball gaps of 2–4).',
     'It is about timing: if you already like that side, earlier has usually been better. It does not say the side wins.'),
    ('cbb_b2b_fade', 'College basketball (tracking only)',
     'A team playing on back-to-back days, against an opponent with at least two days off. Backs the rested team.',
     'Tired legs are real, but the market already knows about schedules: against the opener this won 55% of 559, '
     'against the closing line only 52%. It was one of 86 prior-game ideas we tested, and one or two of those should look '
     'this good by luck alone, so it has to prove itself on new games.'),
    ('cbb_tov_carry', 'College basketball (tracking only)',
     'A team whose defense forced turnovers on a quarter or more of the other team\'s possessions in its last game. Backs '
     'that team (only when its opponent did not also do it).',
     'A defense that forces lots of turnovers may be better than its box-score ratings show, and the market may be '
     'slow to give it credit, especially as an underdog. Steady every season (52% of 4,746 vs the close, 54% of 1,090 vs '
     'the opener), but the edge is small and it was one of 86 ideas tested.'),
    ('cfb_lag', 'College football (tracking only)',
     'Compares each team\'s average margin with what its play-by-play numbers say it should be (success rate: how often '
     'its plays gain enough, against how often its opponents\' plays do). When one team is much further behind its numbers '
     'than the other (9+ points a game), it backs that team. Both teams need 4+ games against FBS opponents; no bowls.',
     'Turnovers, special teams and a few big plays can make a good team\'s scores look worse than its play, and that kind '
     'of luck tends to even out. It won 56% of 577 against the opener (both halves) and 54% of 1,131 against the close, but it came '
     'from a round of 106 ideas and fell just short of our luck check.'),
    ('nba_cold_over', 'NBA (tracking only)',
     'The over when threes have been missing in both teams\' last five games: 34.2% or lower, counting both sides\' '
     'shots. Both teams need 10+ games; regular season only.',
     'Three-point shooting swings a lot from week to week, and a cold stretch can pull the total down too far. It won 56% '
     'of 395 against the closing total, including 54% of 98 games it had never been tested on, but that is still within luck '
     'for a round of 106 ideas.'),
    ('mlb_aces_under', 'MLB (tracking only, starts with the 2027 season)',
     'The under when both probable starters have a FIP of 3.50 or lower this season (5+ starts) but the total is still '
     '8.5 or more.',
     'FIP measures what a pitcher controls (strikeouts, walks, home runs). When two pitchers are throwing well but the '
     'total is still high, the market may be leaning on ERA or the park. It returned 20% per bet over 194 games against '
     'the closing total from 2019 on, profitable in both halves and recently, but 194 games is short of our 300-game '
     'minimum, so it has to prove itself on new games. Graded against the closing total.'),
    ('nfl_double', 'NFL (tracking only)',
     'Two signals on the same side: our line is 2 or more points off the opener, and that team also has the better '
     'offensive success rate (Moving the Chains). Regular season, week 4 on.',
     'On its own our line won 52%, and Moving the Chains 53%. When they agreed it was 55% of 859 against '
     'the opener, in both halves and stronger lately. The catch: by kickoff it is 52%, so it depends on the opening '
     'number. It came from a round of 302 tests, so it has to prove itself on new games.'),
    ('nfl_total_gap', 'NFL (tracking only)',
     'Our total is 3 or more points off the opening total. It takes our side, over or under.',
     'Our total uses how efficient and how fast both teams have been, not just their scores. It won 55% of 1,017 against '
     'the opening total, the same in both halves, and the line moved our way three times as often as it moved against us. By '
     'kickoff the edge is gone (49%), and even one point worse than the opener leaves about a coin flip.'),
    ('nba_cold_season', 'NBA (tracking only)',
     'The over when threes have been missing all season in both teams\' games: 34.8% or lower, counting their own shots and '
     'their opponents\'. Both teams need 10+ games; regular season only.',
     'Three-point shooting has a lot of luck in it, so a cold start tends to even out, and totals can be slow to adjust. It '
     'won 56% of 1,115 against the closing total since 2019-20. But almost all of that came by 2022-23: over the three seasons '
     'after that it won 103 of 205, a coin flip, so the market may have caught on. It has to prove itself on new games.'),
    ('nfl_off_sr', 'NFL (tracking only)',
     'Backs the team whose offense has the better success rate this season (how often a play gains enough: 40% of '
     'the yards needed on first down, 60% on second, all of it on third or fourth), from week 4 on. It tags most games.',
     'Offense carries over from week to week much more than defense, and the opening line seems slow to give it full '
     'credit: 53% of 4,030 against the opener since 2006, a stronger result than luck explains for the 148 ideas we '
     'tested. But 2006-15 came in at 52.1%, just under the 52.4% needed to win at -110, and against the close it is '
     '52%, so it has to prove itself on new games.'),
    ('nfl_def_fade', 'NFL (tracking only)',
     'When one team\'s defense allows a much lower success rate (5.9+ points, the biggest quarter of gaps), it backs '
     'the OTHER team, the one with the worse defense.',
     'The other side of the same story: the market seems to pay too much for a great defense, because defense '
     'swings more from week to week. It won 54% of 1,061 against the closing line and held up in both halves, but '
     'among 148 ideas tested that is within luck.'),
    ('cfb_los', 'College football (tracking only)',
     'Compares how often each team\'s defense stuffs runs at or behind the line with how often its own offense gets '
     'stuffed. When one team is 10+ points better, the game card shows a grey tag. It is not on Best spots.',
     'Winning the line of scrimmage sounds like it should matter, and it won 55% against the opener in past seasons, but '
     'that is within luck for how many ideas we tested. It is graded every week and joins Best spots only if it keeps '
     'holding up.'),
]


def criteria_text(key):
    """'better than luck alone would explain; last 5 seasons (2022-2026) 56.0% of 1,237 (above ...)' (criteria.json)"""
    c = sy.criteria(key)
    if not c:
        return ''
    k = sy.killed(key)
    return (f'{"better than luck alone would explain" if c["luck_ok"] else "could still be luck"}; '
            f'last 5 seasons ({c["recent_seasons"]}) {100 * c["recent"]:.1f}% of {c["recent_n"]:,} '
            f'({"above" if c["recent_ok"] else "below"} the {100 * c["break_even"]:.1f}% break-even)'
            + (f'; live: {k.get("wins", round(k["rate"] * k["n"]))} of {k["n"]} bets ({100 * k["rate"]:.0f}%), '
               f'too far under break-even to be luck, so it is paused' if k else ''))


def criteria_why(key):
    """Why a strategy that meets the long-history bar is not on Best spots (rules 3, 4, 7)."""
    c, k = sy.criteria(key), sy.killed(key)
    if k:
        return (f'Its live bets since we started listing it won only {100 * k["rate"]:.0f}% ({k["n"]} graded), too far under '
                f'break-even to be bad luck, so it is paused until it recovers.')
    if not c:
        return 'It has not been through the monthly luck and recent-seasons checks yet.'
    if not c['luck_ok']:
        return (f'Its record does not clear the luck check: z {c["z"]:.2f}, and the best of the {c["tests"]} ideas in its '
                f'test batch would typically reach {c["bar"]:.2f} by luck alone.')
    return (f'It has stopped clearing break-even lately: {100 * c["recent"]:.1f}% over the last five seasons '
            f'({c["recent_seasons"]}).')


def strategy_record(key, sysr, sport=None):
    """One line on how a strategy has done, from the same test files the site uses."""
    if key in sysr:
        r = sysr[key]
        b = r.get('bench', 'open')
        a = r[b]['all']
        return (f'{100 * a["rate"]:.0f}% of {a["n"]:,} past games against the {"opening" if b == "open" else "closing"} line'
                + (' (only just passed)' if r.get('tentative') else '')
                + ('' if r.get('passed') else ' (not passing right now, so not on Best spots)'))
    if key == 'priced' and sport and proven_list(sport) == 'none yet':
        return f'nothing in {"the NFL" if sport == "nfl" else SPORT_LABEL[sport].lower()} has passed our tests yet'
    return {'priced': f'listed only in markets that passed: {proven_list(sport)}; each row shows that market\'s own record',
            'teaser': '76% of 746 legs at the closing line, 2014–26 (75–78% in each of the last five seasons). A two-team '
                      'teaser at −110 needs 72.4% per leg, which this clears; at −120 it needs 73.9%, too thin to prove, '
                      'so it only clears break-even at −110 or better',
            'watch': 'the line moved toward our number 58%+ of the time in these gap sizes',
            'cfb_los': '55% of 703 against the opener in past seasons (has not passed)',
            'cbb_b2b_fade': '55% of 559 against the opener, 52% of 1,710 against the close (has not passed)',
            'cbb_tov_carry': '54% of 1,090 against the opener, 52% of 4,746 against the close (has not passed)',
            'cfb_lag': '56% of 577 against the opener, 54% of 1,131 against the close (has not passed)',
            'nba_cold_over': '56% of 395 against the closing total (has not passed)',
            'nfl_double': '55% of 859 against the opener, 52% of 865 against the close',
            'nfl_total_gap': '55% of 1,017 against the opening total, 49% of 1,049 against the closing total',
            'nba_cold_season': '56% of 1,115 against the closing total since 2019-20, but 50% of 205 from 2023-24 to 2025-26 (has not passed)',
            'nfl_off_sr': '53% of 4,030 against the opener, 52% of 4,227 against the close (has not passed)',
            'mlb_aces_under': '+20% per bet over 194 games against the closing total, 2019-26 (has not passed: under 300 games)',
            'nfl_def_fade': '54% of 1,061 against the close, 53% of 1,004 against the opener (retired)'}.get(key, '')


_LIVE = []


def live_records():
    """strategy_live.load(), once per build."""
    if not _LIVE:
        import strategy_live
        _LIVE.append(strategy_live.load())
    return _LIVE[0]


LEAGUE_STRATS = {'nfl': ('NFL',), 'cfb': ('college football',), 'cbb': ('college basketball',), 'nba': ('NBA',), 'nhl': ('NHL',)}


def strategy_cards(sport=None):
    """(cards on Best spots, cards we only track) as HTML: every strategy, or one league's (its page's Strategies tab)."""
    try:
        sysr = {k: r for rs in json.load(open(os.path.join(HERE, 'system_test.json'), encoding='utf-8'))
                .get('systems', {}).values() for k, r in rs.items()}
    except (OSError, ValueError):
        sysr = {}
    timing = {'priced': 'early', 'teaser': 'range', 'watch': 'timing', 'cfb_los': None, 'cbb_b2b_fade': None,
              'cbb_tov_carry': None, 'nfl_off_sr': None, 'nfl_def_fade': None, 'mlb_aces_under': None,
              'cfb_lag': None, 'nba_cold_over': None, 'nfl_double': None, 'nfl_total_gap': None, 'nba_cold_season': None}
    def status(key):
        """(on Best spots?, why not) under the strict bar."""
        if key == 'watch':
            return False, 'It is a timing note, not a bet: these sides won only 51–52% against the opener.'
        if key == 'nfl_def_fade':
            return False, ('Retired 2026-11-20: it worked for years (56% against the close in 2006-10) but has stopped: '
                           '52% since 2021 and 51% over the last three seasons. The market seems to have fixed it, so it '
                           'no longer shows on game cards.')
        if key == 'mlb_aces_under':
            return False, ('Only 194 past games, short of the 300 we require. It starts tracking on game cards when the '
                           '2027 MLB season begins.')
        if key == 'nfl_off_sr':
            return False, ('It beats the luck bar, but the 2006-15 half came in at 52.1%, just under the 52.4% needed. '
                           'It has been stronger lately (56% since 2021), which it now has to show on new games.')
        if key in ('nfl_double', 'nfl_total_gap'):
            return False, 'It only works at the opening number, and it has no live record yet. It has to hold up on new games first.'
        if key == 'nba_cold_season':
            return False, 'It has been a coin flip over the last three full seasons, so it has to hold up on new games first.'
        if key in ('cfb_los', 'cbb_b2b_fade', 'cbb_tov_carry', 'cfb_lag', 'nba_cold_over'):
            return False, 'Its record is within luck for how many ideas we tested.'
        if key == 'priced':
            return proven_list() != 'none yet', ''
        if key == 'teaser':
            return (True, '') if sy.criteria_ok('teaser') else (False, criteria_why('teaser'))
        r = sysr.get(key) or {}
        if sy.strict(r, key):
            return True, ''
        if sy.strict(r, key, check_criteria=False):
            return False, criteria_why(key)
        if r.get('chosen_after_holdout'):
            return False, 'Its settings (5 points, from Nov 15) were picked after seeing all the past data, so its record ' \
                          'is not a clean test. It needs new seasons to prove itself.'
        if r.get('passed'):
            return False, 'It passed, but only just: the low end of its likely range is under 51%.'
        return False, 'It is not passing its test right now.'
    import strategy_live
    live = live_records()
    cards, tracked = '', ''
    for key, sports, what, why in STRATEGY_GUIDE:
        if sport and not any(w.lower() in sports.lower() for w in LEAGUE_STRATS[sport]):
            continue
        on, why_not = status(key)
        if sport and key == 'nfl_def_fade':              # retired: kept on the Strategies page only, with the story
            continue
        if sport and key == 'priced' and on and proven_list(sport) == 'none yet':
            on, why_not = False, f'It has passed our tests in other leagues, but not for the {SPORT_LABEL[sport]} yet.' \
                if sport == 'nfl' else f'It has passed our tests in other leagues, but not for {SPORT_LABEL[sport].lower()} yet.'
        now = strategy_live.text(live, key, sport) if key not in ('nfl_def_fade', 'mlb_aces_under') else ''
        if key == 'priced' and not on and 'no finished games' in now:      # shown grey on cards there, not graded
            now = ''
        t = timing[key] if key in timing else system_timing(key)
        card = (f'<section class="card strat" id="strat-{key}"><h3>{theme.esc(sy.NAMES.get(key, key))}</h3>'
                  f'<p class="stratmeta">{_badge(t) if t and on else "<span class=\"tm timing\">Tracking</span>"}'
                  f'<span>{theme.esc(SPORT_LABEL[sport] if sport else sports)}</span></p>'
                  + f'<div class="sbody"><p>{theme.esc(what)}</p>'
                  f'<details><summary>{"Why it can work" if on else "Why it can work, and why it is not proven"}</summary>'
                  f'<p>{theme.esc(why.format(proven=proven_list(sport)))}</p>'
                  + (f'<p><b>Not on Best spots.</b> {theme.esc(why_not)}'
                     + ('' if key in ('nfl_def_fade', 'mlb_aces_under') else
                        ' It shows on game cards (grey).' if key in ('cfb_lag', 'nba_cold_over', 'nfl_double', 'nfl_total_gap', 'nba_cold_season') else
                        ' It still shows on game cards (grey), and is re-tested every month.')
                     + '</p>' if not on else '')
                  + (f'<p><b>Checks:</b> {theme.esc(criteria_text(key))}</p>' if criteria_text(key) else '')
                  + '</details></div>'
                  f'<div class="srecs"><p><b>{"Past seasons" if now else "Record"}</b> {theme.esc(strategy_record(key, sysr, sport))}</p>'
                  + (f'<p><b>Live</b> {theme.esc(now)}</p>' if now else '')
                  + '</div></section>')
        if on:
            cards += card
        else:                                             # folded to one line since 2026-12-28 (Strategies ran 11 phone screens); nothing is cut
            wl = re.search(r'(\d+) wins? and (\d+) loss', now)
            line = ('Retired' if key == 'nfl_def_fade' else
                    f'Live: won {wl.group(1)}, lost {wl.group(2)}' if wl else '')
            where = SPORT_LABEL[sport] if sport else re.sub(r' \(tracking only.*?\)$', '', sports)
            sub = ' · '.join(x for x in ('' if sport else where, line) if x) or 'Tracking'
            head = f'id="strat-{key}"><h3>{theme.esc(sy.NAMES.get(key, key))}</h3>'
            assert head in card
            tracked += (f'<details class="stratfold"><summary {head}<span>{theme.esc(sub)}</span></summary>'
                        + card.replace(f' {head}', '>', 1) + '</details>')
    return cards, tracked


TRACK_NOTE = '<p class="pagelead">Tap one for the rule, its full record and why it is not proven.</p>'


def league_strategies(sport):
    """The Strategies tab on a league page (Dylan, 2026-12-10): this league's strategies, the proven ones first, with their
    past-season and live records. Added to the built page by add_strategies, so every build has the latest numbers."""
    cards, tracked = strategy_cards(sport)
    lead = '<p class="pagelead">Simple rules that point to one side of a game, tested on past seasons. Research, not picks.</p>'
    notes = ('<details class="guidebit"><summary>How to read this</summary><div><p><b>Past seasons</b> is how a strategy did in our tests. '
             '<b>Live</b> is how it has done on real games since we started keeping score, updated every hour. Past results are no '
             'guarantee. <a href="index.html#spotsguide">How we test, and what the labels mean</a></p></div></details>')
    if not cards and not tracked:
        body = ('<section class="card"><h3>None yet</h3><p>We have tested many hockey ideas on past seasons, such as fading backup goalies '
                'and tired teams. None has held up well enough to list or track. If one does, it will show here.</p></section>')
    else:
        body = ((f'<h2 class="stratsh">Passed our tests</h2><div class="stratgrid">{cards}</div>' if cards else '')
                + (f'<h2 class="stratsh">Tracking: not proven yet</h2>{TRACK_NOTE}<div class="stratgrid">{tracked}</div>' if tracked else ''))
    css = '\n'.join(l for l in LANDING_CSS.splitlines() if l.startswith(('.tm', '.strat', '@media (max-width: 560px) { .stratgrid'))
                    or l.startswith('      border-radius: 3px; color: #fff; margin-right: 6px'))
    return (f'<style>{css}\n.leaguestrats {{ display: grid; gap: 16px; }} .leaguestrats .card {{ padding: 16px 18px; }} .leaguestrats h3 {{ margin: 0 0 8px; }}'
            f'.leaguestrats p {{ margin: 0 0 10px; font-size: 14px; line-height: 1.5; }} .leaguestrats p:last-child {{ margin-bottom: 0; }} .leaguestrats a {{ color: var(--accent); }} '
            f'.leaguestrats .srec {{ background: rgba(100, 116, 139, .1); border-radius: 6px; padding: 8px 10px; }}</style><div class="info leaguestrats">{lead}{body}{notes}</div>')


def add_strategies(page):
    """Put the Strategies tab into a built league page, after Power Ratings (replacing the one in a kept copy of the live page)."""
    path = os.path.join(SITE, page)
    with open(path, encoding='utf-8') as f:
        s = f.read()
    s = re.sub(r'<button data-page="strategies" role="tab">.*?</button>', '', s)
    s = re.sub(r'<section class="page" id="strategies">.*?<i class="stratend" hidden></i></section>', '', s, flags=re.S)
    btn = re.search(r'<button data-page="power" role="tab">.*?</button>', s)
    if not btn or s.count('</div></main>') != 1:
        raise ValueError('no place for the tab')
    body = league_strategies(page[:-5])
    s = s[:btn.end()] + '<button data-page="strategies" role="tab">Strategies</button>' + s[btn.end():]
    s = s.replace('</div></main>', f'<section class="page" id="strategies">{body}<i class="stratend" hidden></i></section></div></main>')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(s)


def spots_guide():
    """The Strategies page: what each Best spots strategy does, in plain English, with its badge and record."""
    cards, tracked = strategy_cards()
    badges = ''.join(f'<dt>{_badge(t)}</dt><dd>{theme.esc(TIMING[t][2])}</dd>' for t in TIMING)
    intro = [
        ('How Best spots works',
         '<p>Best spots lists upcoming games where a strategy that <b>passed all of our tests</b> applies. Anything '
         'short of that is listed under Tracking above and stays off. Past results are no guarantee, each strategy shows '
         'its past-season test and its live results since we started keeping score, and this is research, not picks.</p><details class="method"><summary>The tests, and when a strategy is '
         'paused</summary><div>To be listed, it beat the line in the earlier and later years of past seasons on its own; the low end of its likely win rate is '
         '51% or better (not a near miss); it has 300+ past games; its rule was set before the later years were looked at; '
         'its record beats what the best of the ideas tested alongside it would reach by luck alone; and it is still above '
         'break-even over the last five seasons. Once listed, it is paused if it stops working on new games: if its last '
         '200 live games drop under 50%, or sooner, after 20+ live games, if its record is too far under break-even to be '
         'bad luck. '
         'Everything is re-tested every month, and anything that stops holding up drops off on its own.</div></details><p>Each game shows the side, the strategy, and a colored badge for which line '
         'it was tested against. Tap it for the details and the game card.</p>'),
        ('Which line each edge was tested against',
         '<p>Each edge was measured against a specific line, and that decides what the record means:</p>'
         '<dl class="plain">' + badges + '</dl><p>Most of what we have is an <b>Opener edge</b>: the market finds the same '
         'thing by game time. Only edges that also beat the closing line are marked <b>Holds to the close</b>. Most readers '
         'can\'t get the opening line (it is posted early, often with low limits), so read an Opener edge as research on '
         'how the line moves, not as a price you can count on.</p>'),
    ]
    outro = [
        ('Words you will see',
         '<dl class="plain"><dt>The opener</dt><dd>The first line posted for a game. Most of our edges show up against it '
         'and fade as the line moves toward the final ("closing") number. Every <b>Opener edge</b> row shows the opener, the '
         'line now, and how many points have already gone (amber) or how much better the line is now (green). Where the '
         'opener comes from: <b>college football</b> uses the real opening line from CollegeFootballData, the same line '
         'our tests used. <b>College basketball and the NFL</b> use the first line our hourly check saw, with the time; '
         'in college basketball that has matched the real opener exactly 64% of the time and within a point 91% of the '
         'time, usually about 2½ days before tip. Totals use the first total we saw.</dd>'
         '<dt>The close</dt><dd>The last line before the game starts, the sharpest number. Beating it is much harder than '
         'beating the opener.</dd>'
         '<dt>Win chance vs. needed</dt><dd>The number on the right of a ' + sy.NAMES['priced'] + ' row: how often that '
         'side wins at the posted line, next to what it takes to break even at −110 (52.4%, a bit less when a push is '
         'possible). Solid green = clears it by 3+ points, green text = 1.5–3, faded = less.</dd></dl>'),
        ('What is not here, and why',
         '<p><b>Unlucky / Lucky tags</b> (teams winning more or less than their play) are on the team pages but not here: replayed '
         'on past seasons they won about 50% against the line. <b>The NHL and Premier League</b> are off until something '
         'there passes the same tests. <b>Games we flag</b> (a big line move that usually means news) stay off ' + sy.NAMES['priced'] + '. '
         '<b>Lopsided college games</b> (a line of 20+ points) stay off Best spots entirely. <b>Games on news hold</b> are off Best spots entirely: a '
         'quarterback change on either team (our ratings were built on the old one), or a gap our Research Assistant found '
         'the news explains. Their game cards still show the strategies, greyed, with the reason. <b>Strategies that stop '
         'working live</b> are paused: 20+ live bets with a record too far under break-even to be bad luck.</p>'),
        ('How to use it',
         '<ol><li>Read the badge first: <b>Opener edge</b> rows were tested against the opener; <b>Holds to the close</b> '
         'rows can wait.</li><li>For early ones, compare the line you can get with the opener shown.</li><li>Open the game '
         'card: injuries, weather and how our line is built.</li><li>Treat each row as a reason to look closer, not a bet. '
         'Even the best of these win 54–57% of the time.</li></ol>'),
    ]
    sec = lambda items: ''.join(f'<details class="guidebit"><summary>{theme.esc(t)}</summary><div>{c}</div></details>' for t, c in items)
    return ('<div class="info spotsguide"><p class="pagelead">Simple rules that point to one side of a game, tested on past seasons. '
            'Research, not picks.</p><h2 class="stratsh">Passed our tests</h2>'
            f'<div class="stratgrid">{cards}</div><h2 class="stratsh">Tracking: not proven yet</h2>{TRACK_NOTE}'
            f'<div class="stratgrid">{tracked}</div><h2 class="stratsh">How we test them</h2><div>{sec(intro + outro)}</div></div>')


def _md(text):
    """The small Markdown the newsletter files use: ## headings, - lists, **bold**, [links](url), paragraphs."""
    def inline(s):
        s = theme.esc(s)
        s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
        return re.sub(r'\[(.+?)\]\((https?://[^)\s]+)\)', r'<a href="\2">\1</a>', s)
    out = []
    pic = re.compile(r'!\[(.*?)\]\(img/([\w.-]+\.(?:png|jpg))\)')
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.strip().splitlines()
        m = pic.fullmatch(block.strip())
        if m:   # a picture on its own line: newsletter/img/<file>, copied to site/nl/ by newsletter_tab()
            out.append(f'<figure><img src="nl/{m[2]}" alt="{theme.esc(m[1])}" loading="lazy"></figure>')
            continue
        if lines[0].startswith('## '):
            out.append(f'<h4>{inline(lines[0][3:])}</h4>')
            lines = lines[1:]
        if lines and all(l.startswith('- ') for l in lines):
            out.append('<ul>' + ''.join(f'<li>{inline(l[2:])}</li>' for l in lines) + '</ul>')
        elif lines:
            out.append(f'<p>{inline(" ".join(lines))}</p>')
    return ''.join(out)


ISSUE_PAGES = []
SECTION_PAGES = {   # share links for the home page's tabs: page -> (tab, title, summary) (Dylan, 2026-12-21)
    'strategies': ('spotsguide', 'NFL & College Betting Strategies, Tested | AlphaPoint Sports',
                   'Simple NFL, college football and college basketball betting strategies tested on past seasons: how each one works, '
                   'its record then and its live results now.'),
    'best-spots': ('spots', 'Best spots · AlphaPoint Sports',
                   'Games that match a strategy that passed our tests, with the reason for each. Research, not picks.'),
    'newsletter': ('newsletter', 'Sports Betting Research Newsletter | AlphaPoint Sports',
                   'Free sports betting research to read online or by email: what we tested in the NFL and college sports, what we learned '
                   'and how our numbers compare with the market.'),
    'featured': ('featured', 'Featured games · AlphaPoint Sports',        # its own page until 2026-12-22; old links still work
                 'The games worth a closer look in every sport: our line next to the market, the gap, and the news behind it. '
                 'Research, not picks.'),
}


REAL_PAGES = {'strategies': 'Strategies', 'newsletter': 'Newsletter'}      # the rest of SECTION_PAGES only send people on


STUBS = [f'{x}.html' for x in SECTION_PAGES if x not in REAL_PAGES]


def section_page(page, title, summary, body, name=None, css=''):
    """A real page (strategies.html, newsletter.html, one newsletter issue): readable at its own address, with its own title."""
    if page in DESCRIPTIONS and page not in ISSUE_PAGES or page == '404.html':
        raise ValueError(f'newsletter Link: {page} is already a page')
    DESCRIPTIONS[page] = summary
    if page not in ISSUE_PAGES:
        ISSUE_PAGES.append(page)
    name = name or REAL_PAGES.get(page[:-5], 'Newsletter')
    out = theme.render_page(title=title, league=name, headline=name, meta_items=[], tabs=[('read', name, body)],
                            footer='AlphaPoint Sports \u00b7 Not financial or gambling advice')
    out = out.replace('</style>', LANDING_CSS + css + '.pagehead .wrap { padding-bottom: 12px; }</style>', 1)
    with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
        f.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                f'</head>\n<body>\n{out}\n</body>\n</html>')


# Pages for what people type into a search box (Dylan, 2026-12-28): the ratings and the betting basics sat behind tabs, so no
# search could land on them. Same numbers as the league page, read from it after it is built.
RATING_PAGES = {'nfl': ('NFL', 'NFL'), 'cfb': ('College Football', 'college football'), 'cbb': ('College Basketball', 'college basketball'),
                'nba': ('NBA', 'NBA'), 'nhl': ('NHL', 'NHL')}
SEARCH_CSS = """
.ratepage { max-width: 860px; } .ratepage p { font-size: 16px; line-height: 1.55; max-width: 72ch; } .ratepage a { color: var(--accent); }
.ratepage table { width: 100%; border-collapse: collapse; font-size: 15px; } .ratepage th { padding: 8px 6px; font: 600 13px/1.2 var(--body); color: var(--muted); text-align: right; border-bottom: 3px solid var(--rule); }
.ratepage td { padding: 9px 6px; text-align: right; border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; } .ratepage .tl { text-align: left; } .ratepage td b { font-weight: 700; }
.ratepage .cdiv { color: var(--muted); } .ratepage h2 { margin: 26px 0 8px; font: 700 22px/1.15 var(--display); } @media (max-width: 560px) { .ratepage .cdiv { display: none; } }
"""


def rating_page(sport):
    """<sport>-power-ratings.html: every team, best first, from the league page's Power Ratings table."""
    big, small = RATING_PAGES[sport]
    with open(os.path.join(SITE, f'{sport}.html'), encoding='utf-8') as f:
        t = re.search(r'id="power-table".*?</table>', f.read(), re.S)
    txt = lambda pat, r: html_lib.unescape(re.sub(r'<[^>]+>', '', (re.search(pat, r, re.S) or [None, ''])[1])).strip()
    teams = []
    for r in re.findall(r'<tr data-group.*?</tr>', t.group(0), re.S) if t else []:
        teams.append((txt(r'class="tlink"[^>]*>(.*?)</button>', r), txt(r'class="sub">(.*?)</span>', r),
                      txt(r'<td class="muted">(\d+-\d+(?:-\d+)?)</td>', r), txt(r'class="chip[^"]*">(.*?)</span>', r)))
    teams = [x for x in teams if x[0] and x[3]]
    if len(teams) < 25:
        raise ValueError(f'only {len(teams)} teams')
    now = datetime.now()
    day = f'{now:%B} {now.day}, {now.year}'
    unit = 'goals' if sport == 'nhl' else 'points'
    rows = ''.join(f'<tr><td class="tl">{i}</td><td class="tl"><b>{theme.esc(n)}</b></td><td class="tl cdiv">{theme.esc(c)}</td><td>{theme.esc(w)}</td><td><b>{theme.esc(v)}</b></td></tr>'
                   for i, (n, c, w, v) in enumerate(teams, 1))
    others = ' \u00b7 '.join(f'<a href="{x}-power-ratings.html">{b}</a>' for x, (b, _) in RATING_PAGES.items() if x != sport and f'{x}.html' in ACTIVE)
    body = (f'<div class="ratepage"><p>All {len(teams)} teams, best first, updated {day}. A rating is how many {unit} better or worse than an average team we think a team is. '
            f'The difference between two teams, plus home {"court" if sport in ("nba", "cbb") else "ice" if sport == "nhl" else "field"}, is where our line for a game starts.</p>'
            f'<p><a href="{sport}.html">See our line next to the market for every {small} game</a></p>'
            f'<table><thead><tr><th class="tl" scope="col">#</th><th class="tl" scope="col">Team</th><th class="tl cdiv" scope="col">{"Division" if sport in ("nfl", "nba", "nhl") else "Conference"}</th>'
            f'<th scope="col">Record</th><th scope="col">Rating</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<h2>More ratings</h2><p>{others}</p><p>New to this? <a href="how-to-read-betting-lines.html">How to read a betting line</a></p></div>')
    section_page(f'{sport}-power-ratings.html', f'{big} Power Ratings: All {len(teams)} Teams Ranked | AlphaPoint Sports',
                 f'{small[0].upper() + small[1:]} power ratings for all {len(teams)} teams, updated {day}. Our top five: {", ".join(x[0] for x in teams[:5])}.',
                 body, name=f'{small[0].upper() + small[1:]} power ratings', css=SEARCH_CSS)


def basics_page():
    """how-to-read-betting-lines.html: the New to betting? section at an address of its own."""
    body = ('<div class="guide">' + basics('The eight things you need to read a betting line, with an example for each.')
            + '<div class="ratepage"><h2>See it on a real game</h2><p>Every game on this site shows our line, the market and the gap between them: '
            + ' \u00b7 '.join(f'<a href="{x}.html">{b}</a>' for x, (b, _) in RATING_PAGES.items() if f'{x}.html' in ACTIVE)
            + '</p><p><a href="index.html#guide">How to research a game in about five minutes</a></p></div></div>')
    section_page('how-to-read-betting-lines.html', 'How to Read Betting Lines: Spread, Total & \u2212110 Explained | AlphaPoint Sports',
                 'What \u22123.5, over/under 47.5 and \u2212110 mean, in plain words with an example for each. For anyone new to betting lines.',
                 body, name='How to read a betting line', css=SEARCH_CSS)


def search_pages():
    for sport in RATING_PAGES:
        if f'{sport}.html' in ACTIVE:
            try:
                rating_page(sport)
            except Exception as e:                  # never block publishing
                print(f'  ! {sport} ratings page: {type(e).__name__}: {e}')
    basics_page()
    try:
        playoff_page()
    except Exception as e:                          # never block publishing
        print(f'  ! playoffs page: {type(e).__name__}: {e}')


PLAYOFFS = 'nfl-playoffs.html'


def playoff_page():
    """nfl-playoffs.html (Dylan, 2026-12-29): the playoff picture, then the bracket (nfl_playoffs.py). Linked from the NFL page and every footer."""
    import nfl_playoffs as po
    made = po.page(SITE, {g['gid']: g for g in all_games() if g['league'] == 'nfl'})
    if made:
        section_page(PLAYOFFS, *made, name='NFL playoffs' if po.load()['games'] else 'NFL playoff picture', css=po.CSS)


def issue_page(link, title, summary, tab=None, body=''):
    """
    <link>.html: an address for sharing one newsletter issue (Dylan, 2026-12-21). Link previews (X, texts) ignore the part of
    an address after '#', so a link to the Newsletter tab always showed the home page's card. This page only carries the
    issue's own title, summary and picture (brand/og-<link>.png, else og-newsletter.png; make_cards.py) and sends people on to
    the issue, or to a tab of the home page (tab: SECTION_PAGES).
    """
    page = f'{link}.html'
    if tab is None or link in REAL_PAGES:                # its own page search engines can list (Dylan, 2026-12-22)
        return section_page(page, title, summary, body)
    if page in DESCRIPTIONS and page not in ISSUE_PAGES or page == '404.html':
        raise ValueError(f'newsletter Link: {link} is already a page')
    to = f'index.html?utm_source=share&amp;utm_campaign={link}#{tab or f'newsletter~{link}'}'
    DESCRIPTIONS[page] = summary
    if page not in ISSUE_PAGES:
        ISSUE_PAGES.append(page)
    with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
        f.write(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                f'<title>{theme.esc(title)}</title></head><body style="font:16px system-ui,sans-serif;padding:24px">'
                f'<p><a id="to" href="{to}">Read: {theme.esc(title)}</a></p>'
                '<script>location.replace(document.getElementById("to").href+(/^#[a-z]+$/.test(location.hash)?"~"+location.hash.slice(1):""))</script></body></html>')


def newsletter_tab():
    """
    Newsletter tab (Dylan, 2026-12-20): every issue, newest first, from newsletter/*.md (first line '# Title', second
    'Date: ...'). Titles and dates are free; the text is members-only (.nlbody in private_site/free_copy.py).
    """
    folder = os.path.join(HERE, 'newsletter')
    files = sorted((f for f in os.listdir(folder) if f.endswith('.md')), reverse=True) if os.path.isdir(folder) else []
    if os.path.isdir(os.path.join(folder, 'img')):   # pictures go with the full site only (free_copy.py copies pages)
        shutil.copytree(os.path.join(folder, 'img'), os.path.join(SITE, 'nl'), dirs_exist_ok=True)
    issues = ''
    for f in files:   # every issue starts closed: a headline and a one-line summary, click to read (Dylan, 2026-12-20)
        with open(os.path.join(folder, f), encoding='utf-8') as fh:
            lines = fh.read().splitlines()
        title = lines[0].lstrip('# ').strip() if lines else f
        meta, body = {}, lines[1:]
        while body and re.match(r'(Date|Summary|Link):', body[0]):
            key, _, val = body.pop(0).partition(':')
            meta[key] = val.strip()
        teaser = meta.get('Summary') or next((re.sub(r'[*_`]|\[([^\]]*)\]\([^)]*\)', r'\1', x).strip() for x in body
                                              if x.strip() and not x.lstrip().startswith(('#', '-', '!'))), '')
        link = meta.get('Link', '')
        if re.fullmatch(r'[a-z0-9-]+', link):
            issue_page(link, f'{title} \u00b7 AlphaPoint Sports', teaser, body=(
                f'<div class="nlpage nlone"><p class="nldate">{theme.esc(meta.get("Date", ""))}</p><h2>{theme.esc(title)}</h2>'
                f'<div class="nlbody">{_md(chr(10).join(body))}</div><p><a href="newsletter.html">All issues</a></p></div>'))
        else:
            link = ''
        issues += (f'<details class="nlissue"{f" id={chr(34)}nl-{link}{chr(34)}" if link else ""}><summary><span class="nldate">{theme.esc(meta.get("Date", ""))}</span>'
                   f'<b>{theme.esc(title)}</b><span class="nlteaser">{theme.esc(teaser)}</span>'
                   f'<span class="nlmore"></span></summary><div class="nlbody">{_md(chr(10).join(body))}</div></details>')
    return ('<div class="nlpage"><p class="pagelead">What we tested, what we learned and what changed on the site, every '
            'week. Read it here, or <a href="/login" data-umami-event="signup-newsletter">get it by email</a>.</p>'
            + (issues or '<p class="hint">The first issue is on its way.</p>') + '</div>'
            # a link to one issue (#newsletter~playoff-rewind) opens it
            '<script>addEventListener("load",function(){var m=/^#newsletter~([a-z0-9-]+)$/.exec(location.hash),'
            'd=m&&document.getElementById("nl-"+m[1]);if(d){d.open=true;d.style.scrollMarginTop="64px";d.scrollIntoView()}})</script>')


SPORT_LABEL = {'nfl': 'NFL', 'cfb': 'College football', 'cbb': 'College basketball', 'nba': 'NBA', 'nhl': 'NHL', 'epl': 'Premier League'}


# The home page (Dylan, 2026-12-20: lead with the games, not with slogans and sport tiles): one Featured games
# section in every league, the biggest game first and larger (marquee.py), then ratings and injuries from the league pages.
LEAGUES = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')
_GAMES = None


def all_games():
    """Every upcoming game in every published league, read once from the finished pages."""
    global _GAMES
    if _GAMES is None:
        tv = {}
        for sport in LEAGUES:
            try:
                with open(os.path.join(HERE, f'spots_{sport}.json'), encoding='utf-8') as f:
                    tv.update({str(x.get('gid')): (x.get('feat') or {}).get('tv') for x in json.load(f)})
            except (OSError, ValueError):
                continue
        clash = {gid for gid, card in FX.items() if 'Top 25 clash' in card[:1500]}
        _GAMES = marquee.load(SITE, [x for x in LEAGUES if f'{x}.html' in ACTIVE], tv, clash)
    return _GAMES


def _tile(g, i, size='sm'):
    return (f'<span class="logo {size} img tb {g["cls"][i]}" aria-hidden="true"></span>' if g['cls'][i] else
            theme.logo_img(g['names'][i], None, size))


def _clock(t):
    return t.strftime('%I:%M %p').lstrip('0')


def _day(t):
    n = (t.date() - datetime.now().date()).days
    return 'Today' if n == 0 else 'Tomorrow' if n == 1 else t.strftime('%a, %b %d').replace(' 0', ' ')


def _line(g, txt):
    """'Vikings −3.5' -> 'MIN −3.5'; '' when no line is up."""
    for n, a in sorted(zip(g['names'], g['abbr']), key=lambda x: -len(x[0])):
        if txt.startswith(n + ' '):
            return a + txt[len(n):]
    return 'Pick' if txt.upper() in ('PICK', 'PK') else ''


def _when(g):
    """'Today, 8:20 PM ET · NFL · Sunday Night Football': the line above each featured game on the home page."""
    why = re.search(r'class="fx-reason">(.*?)</span>', FX.get(g['gid'], ''))       # 'Top 25 clash · No. 10 vs No. 16'
    label = theme.esc(g['league'].upper()) + (f' · {why.group(1).split(" · ")[0]}' if why and why.group(1) else '')
    return f'<b>{_day(g["kick"])}</b>, {_clock(g["kick"])} ET · {label}'


def marquee_list(games):
    """The home page's one list of big games: featured games in popularity order (Dylan, 2026-12-20: one section, not two)."""
    rows = ''
    for g in sorted(games, key=lambda g: g['kick']):
        ours, mkt = _line(g, g['ours']), _line(g, g['market'])
        nums = f'Ours <b>{theme.esc(ours)}</b>' if ours else ''
        rows += (f'<li><a href="{g["href"]}"><span class="d">{_when(g)}</span>'
                 f'{_tile(g, 0)}<span class="t">{theme.esc(g["names"][0])}</span><span class="x">{nums}</span>'
                 f'{_tile(g, 1)}<span class="t">{theme.esc(g["names"][1])}</span>'
                 f'<span class="x">{"Market " + theme.esc(mkt) if mkt else "No line yet"}</span></a></li>')
    return f'<ul class="plain mq">{rows}</ul>'


GAME_PAGES = {}      # game page -> its picture (game_pages.py); GAME_KEPT: pages of games already played
GAME_KEPT = []


def build_game_pages():
    """A page for every upcoming game (game_pages.py), linked from its card, the home page and the strip of games."""
    import game_pages as gp
    css = {}
    files, extra, jobs = gp.shared_files(SITE), fx_extra(), []
    for sport in gp.SPORTS:
        path = os.path.join(SITE, f'{sport}.html')
        games = sorted((g for g in all_games() if g['league'] == sport), key=lambda g: g['kick'])
        if not games:
            continue
        with open(path, encoding='utf-8') as f:
            s = f.read()
        attr = lambda el: (re.search(rf'id="{el}"[^>]*data-src="([^"]+)"', s) or [None, ''])[1]
        tag = f'data-teams="{attr("team-data")}" data-mu="{attr("mu-src")}"'
        cards = {m.group(1): m.group(0) for m in re.finditer(r'<article class="card game gx[^"]*"[^>]*data-gid="([^"]+)".*?</article>', s, re.S)}
        for m in re.finditer(r'\.(tb-[\w-]+)\{background:(#\w+);color:(#\w+)\}', s):
            css[m.group(1)] = (m.group(2), m.group(3), m.group(3))
        for m in re.finditer(r'\.(tb-[\w-]+)::before\{border-color:(#\w+)\}', s):       # the badge's line: the team's second color
            if m.group(1) in css:
                css[m.group(1)] = css[m.group(1)][:2] + (m.group(2),)
        for g in games:                              # before any page is written: the pages link to each other
            if g['gid'] in cards:
                g['card_href'], g['href'], g['cities'] = g['href'], gp.name_of(g), gp.cities(cards[g['gid']])
        for g in games:
            if g['gid'] not in cards:
                continue
            try:
                page, (week, _) = g['href'], gp.when_label(g)
                near = [o for o in games if o is not g and (gp.when_label(o)[0] == week if week else o['kick'].date() == g['kick'].date())]
                rows = marquee_list(marquee.pick(near, 12) if len(near) > 16 else near)      # a full college slate: the 12 biggest
                colors = [css.get(c, ('#13263f', '#ffffff', '#4b8dff')) for c in g['cls']]
                when = _when(g) + (f' · {week}' if week else '') + (' · Neutral site' if g['neutral'] else '')
                out = gp.page_html(g, cards[g['gid']], tag, colors, fx_css(cards[g['gid']] + rows), (f'More {week} games' if week else f'More games {g["kick"]:%A, %b} {g["kick"].day}', rows), files, extra, when)
            except Exception as e:                   # one bad card never stops the others: its links go back to the pop-up
                print(f'  ! game page {g["gid"]}: {type(e).__name__}: {e}')
                g['href'] = g['card_href']
                continue
            with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
                f.write(out)
            GAME_PAGES[page] = gp.picture_name(g, colors, page)
            jobs.append((g, colors, GAME_PAGES[page]))
            (a, h), (kind, ours) = g['names'], gp.KIND.get(sport, ('Odds, Spread & Injuries', 'our line and total'))
            bowl = re.search(r'class="gtag[^"]*" title="(?:[^"]*? at the )?([^"]*? Bowl)\b[^"]*"', cards[g['gid']]) if sport == 'cfb' else None
            bowl = html_lib.unescape(bowl.group(1)) + ' ' if bowl else ''
            TITLES[page] = f'{a} vs. {h} {week + " " if week else bowl}{kind}{"" if week else g["kick"].strftime(", %b ") + str(g["kick"].day)} | AlphaPoint Sports'
            DESCRIPTIONS[page] = (f'{a} {"vs." if g["neutral"] else "at"} {h}, {g["kick"].strftime("%A, %B")} {g["kick"].day}: {ours} next to the market, '
                                  'injuries, matchups and the news behind the gap. Research, not picks.')
            # Full details is a real link to the page (search engines follow it); a plain click still opens the pop-up
            new = _details_link(cards[g['gid']], page)
            s = s.replace(cards[g['gid']], new, 1)
            if g['gid'] in FX:
                FX[g['gid']] = _details_link(FX[g['gid']], page)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(s)
    gp.pictures(jobs, SITE, LAST_SITE)
    GAME_KEPT.extend(gp.keep_played(SITE, LAST_SITE, GAME_PAGES))
    link_started()
    print(f'  Game pages: {len(GAME_PAGES)} upcoming, {len(GAME_KEPT)} played')


def link_started():
    """A game keeps its own link while it is being played (Dylan, 2026-12-22): its card points at the kept page, so Share does too."""
    kept = {}
    for page in GAME_KEPT:
        with open(os.path.join(SITE, page), encoding='utf-8') as f:
            m = re.search(r'<article class="card game gx[^"]*"[^>]*data-gid="([^"]+)"', f.read())
        if m:
            kept[page.split('-')[0], m.group(1)] = page
    for sport in {k[0] for k in kept}:
        path = os.path.join(SITE, f'{sport}.html')
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            s = f.read()

        def fix(m):
            page = kept.get((sport, m.group(1)))
            return _details_link(m.group(0), page) if page and not re.search(r'class="gpop" href="[^"#]+-\d', m.group(0)) else m.group(0)
        new = re.sub(r'<article class="card game gx(?![^"]*final)[^"]*"[^>]*data-gid="([^"]+)".*?</article>', fix, s, flags=re.S)
        if new != s:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new)


def _details_link(card, page):
    return re.sub(r'<(button|a)\b[^>]*class="gpop"[^>]*>(.*?)</\1>',
                  lambda m: (f'<a class="gpop" href="{page}" onclick="if(event.ctrlKey||event.metaKey||event.shiftKey)return true;'
                             f'apDetails(this.closest(\'.card\').querySelector(\'dialog.gmodal\'));return false">{m.group(2)}</a>'), card, count=1, flags=re.S)


LEAD_GAP, LEAD_DAY = 20, 3
LEAD_BIG = {'nfl': 2, 'cfb': 3, 'nba': 3, 'cbb': 4}       # a gap worth researching (gap_research.GAP_MIN)


def _home_margin(g, txt):
    """'Vikings \u22123.5' -> +3.5 for the home team, -3.5 for the visitors; None when there is no spread (hockey odds, no line)."""
    m = re.search(r'^(.*?) ?(PK|[\u2212+-]?\d+(?:\.\d+)?)$', (txt or '').strip())
    if g['league'] == 'nhl' or not m:
        return 0.0 if (txt or '').strip().lower() in ('pick', 'pk') and g['league'] != 'nhl' else None
    if m.group(2) == 'PK':
        return 0.0
    v = -float(m.group(2).replace('\u2212', '-'))
    return v if m.group(1) == g['names'][1] else -v


def lead_game():
    """
    (game id, html) of the game the home page leads with: a big featured game in the next week that is also worth reading
    (Dylan, 2026-12-22: lead with an interesting game). marquee.score picks how big it is; LEAD_GAP points more for a
    real gap with the market (LEAD_BIG) that the Research Assistant has looked into; LEAD_DAY off for each day away; no line yet = last.
    """
    now = datetime.now()
    have = [g for g in all_games() if g['gid'] in FX and (g['kick'].date() - now.date()).days <= 7]
    if not have:
        return '', ''

    def worth(g):
        a, b = _home_margin(g, g['ours']), _home_margin(g, g['market'])
        gap = abs(a - b) if a is not None and b is not None else 0
        read = 'class="lmove gapwhy"' in FX[g['gid']]
        return (b is not None, marquee.score(g, now) - LEAD_DAY * (g['kick'].date() - now.date()).days
                + (LEAD_GAP if read and gap >= LEAD_BIG.get(g['league'], 3) else 0))
    g = max(have, key=worth)
    card = FX[g['gid']]
    with open(os.path.join(SITE, f'{g["league"]}.html'), encoding='utf-8') as f:
        page = f.read()
    for cls in g['cls']:           # the team colors, for the band across the top
        m = re.search(rf'\.{re.escape(cls or "-")}\{{background:(#\w+);color:(#\w+)\}}', page)
        if m:
            card = re.sub(rf'<div class="side"(?: style="[^"]*")?>(?=<span class="logo md[^"]* {re.escape(cls)}")',
                          f'<div class="side" style="--band2:{m.group(1)};--tink:{m.group(2)}">', card, count=1)
    card = _lead_note(card)
    return g['gid'], f'<div class="lead"><p class="d">{_when(g)}{" · Neutral site" if g["neutral"] else ""}</p>{card}</div>'


def _lead_note(card, words=70):
    """
    The big game gets a longer Research Assistant write-up in smaller text (Dylan, 2026-12-21): the first ~70 words of
    the full note from Full details, without its opening line of numbers (the card shows those just below).
    Other cards keep the one-liner.
    """
    m = re.search(r'<div class="lmove gapwhy">(.*?)(?:<details|</div>)', card, re.S)      # not what is under Read more
    front = re.search(r'(<div class="gra"><b class="grh">Research Assistant</b>(?:<b>[^<]*</b> )?)([^<]*)(</div>)', card)
    if not (m and front):
        return card
    paras = [html_lib.unescape(re.sub(r'<[^>]+>', '', x)).strip() for x in re.findall(r'<p>(.*?)</p>', m.group(1), re.S)]
    paras = [x for x in paras if x]
    if paras and paras[0].startswith('We have '):
        paras = paras[1:]
    if paras and 'class="gplain"' in card:        # the plain sentence right above says it already (2026-12-28)
        paras[0] = re.sub(r'^We are [\d.]+ points? higher on [^.]+ than the market\.\s*', '', paras[0])
    text = theme.short_text(' '.join(paras), words)
    if len(text.split()) <= len(html_lib.unescape(front.group(2)).split()):
        return card
    first = theme.short_text(text, 36)        # phones show only these whole sentences (.lmore is hidden there)
    rest = text[len(first):].strip()
    body = theme.esc(first) + (f'<span class="lmore"> {theme.esc(rest)}</span>' if rest else '')
    return card.replace(front.group(0), front.group(1) + body + front.group(3), 1)


def ratings_list(sport, n=5):
    with open(os.path.join(SITE, f'{sport}.html'), encoding='utf-8') as f:
        s = f.read()
    t = re.search(r'id="power-table".*?</table>', s, re.S)
    rows = ''
    for r in re.findall(r'<tr data-group.*?</tr>', t.group(0), re.S)[:n] if t else []:
        cls = re.search(r'\btb-[\w-]+', r)
        name = re.search(r'class="tlink"[^>]*>(.*?)</button>', r, re.S)
        rec = re.search(r'<td class="muted">(\d+-\d+(?:-\d+)?)</td>', r)
        val = re.search(r'class="chip[^"]*">(.*?)</span>', r)
        rk = re.search(r'class="rank">(\d+)<', r)
        if not (name and val and rk):
            continue
        rows += (f'<li><span class="n">{rk.group(1)}</span>{f"""<span class="logo sm img tb {cls.group(0)}" aria-hidden="true"></span>""" if cls else ""}'
                 f'<span>{marquee.text(name.group(1))}</span><span class="rec">{rec.group(1) if rec else ""}</span><b>{val.group(1)}</b></li>')
    if not rows:
        return ''
    title = {'nfl': 'NFL', 'cfb': 'College football', 'cbb': 'College basketball', 'nba': 'NBA', 'nhl': 'NHL'}[sport]
    return (f'<section><h2 class="rule">{title} ratings</h2><ul class="plain rk5">{rows}</ul>'
            f'<a class="morelink" href="{sport}.html#power">All {title if title.isupper() else title.lower()} ratings</a></section>')


def injury_list(games, n=4):
    """The top Injury Wire items for teams with a game coming up, one sport at a time so no league fills the list."""
    playing = {c for g in games for c in g['cls']}
    by = []
    for sport in LEAGUES:
        path = os.path.join(SITE, f'{sport}.html')
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            m = re.search(r'class="card wirecard">.*?<ul class="wlist">(.*?)</ul>', f.read(), re.S)
        items = []
        for li in re.findall(r'<li class="wi">.*?</li>', m.group(1), re.S) if m else []:
            cls, team, txt = re.search(r'\btb-[\w-]+', li), re.search(r'</span><b>(.*?)</b>', li, re.S), re.search(r'<p>(.*?)</p>', li, re.S)
            if cls and team and txt and cls.group(0) in playing and 'class="wtag ret"' not in li:
                items.append(f'<li><b><span class="logo sm img tb {cls.group(0)}" aria-hidden="true"></span>{team.group(1)}</b>'
                             f'{theme.esc(theme.short_text(marquee.text(txt.group(1)), 18))}</li>')
        by.append(items)
    out = [x[i] for i in range(n) for x in by if len(x) > i][:n]
    return (f'<section><h2 class="rule">Key injuries</h2><ul class="plain inj3">{"".join(out)}</ul></section>') if out else ''


def add_strips():
    """The strip of games under the header: a sport page shows its own next games, every other page the biggest ones."""
    now = datetime.now()
    games = all_games()
    for page in [p for p in sorted(ACTIVE)] + ['index.html']:
        path = os.path.join(SITE, page)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            s = f.read()
        own = [g for g in games if f'{g["league"]}.html' == page]
        if page in ACTIVE:
            show = sorted(own, key=lambda g: g['kick'])
            show = show[:16] if page != 'cbb.html' else sorted(marquee.pick([g for g in own], 16, 2, now), key=lambda g: g['kick'])
            label = (theme.esc(page[:-5].upper()), 'Next games')
        else:
            show = sorted(marquee.pick(games, 14, 2, now), key=lambda g: g['kick'])
            label = ('Next up', 'All sports')
        row = lambda g, i, word, v: f'<span class="r">{_tile(g, i)}<em>{word}</em><b>{theme.esc(v) or "—"}</b></span>'
        items = ''.join(f'<a href="{g["href"]}"><small>{g["kick"].strftime("%a")} {_clock(g["kick"])}{"" if page in ACTIVE else " · " + g["league"].upper()}</small>'
                        f'{row(g, 0, "Ours", _line(g, g["ours"]))}{row(g, 1, "Market", _line(g, g["market"]))}</a>' for g in show)
        strip = (f'<div class="strip"><div class="wrap"><div class="snext">{label[0]}<small>{label[1]}</small></div>{items}</div></div>'
                 if items else '<div class="strip" hidden></div>')
        s = re.sub(r'<div class="strip".*?(?=<i class="stripend")', lambda m: strip, s, count=1, flags=re.S)
        if page not in ACTIVE:         # badges for teams that only appear in the strip or the home page lists
            s = s.replace('</style>', fx_css(s) + '</style>', 1)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(s)


def landing(results):
    updated = datetime.now().strftime('%b %d, %I:%M %p').replace(' 0', ' ')
    spots_html = best_spots()
    n_proven = spots_html.count('<li data-sport')
    games = all_games()
    gid, lead = lead_game()
    n_all, every = all_featured(gid)
    live = [x for x in LEAGUES if any(g['league'] == x for g in games)]
    show = [x for x in ('nfl', 'cbb', 'cfb', 'nba', 'nhl') if x in live][:2]
    stale = [SPORT_LABEL[p[:-5]] for p in sorted(ACTIVE) if not results.get(p, True)]
    rest = [g for g in games if g['gid'] != gid]
    picks = marquee.pick([g for g in rest if g['gid'] in FX] or rest, 6)
    home = ('<p class="hometag"><b>Our line, the market\u2019s line, and the news behind the gap.</b> Every game, free. '
            '<a href="index.html#guide" onclick="if(showTab(&#39;guide&#39;)){scrollTo(0,0);return false}">New to betting?</a></p>'
            '<div class="homehead"><h2>Featured games</h2>'
            + (f'<a class="seeall" href="#featured" aria-expanded="false" aria-controls="featured">See all {n_all + bool(lead)}</a>' if n_all else '') + '</div>'
            f'<div class="hometop{"" if lead else " nolead"}">{lead}<div>'
            f'{marquee_list(picks) if picks else "<p>No games in the next week.</p>"}'
            + (f'<a class="morelink seeall" href="#featured" aria-expanded="false" aria-controls="featured">All {n_all + bool(lead)} featured games</a>' if n_all else '')
            + f'</div></div><div id="featured" hidden>{every}</div>'
            f'<div class="home3">{"".join(ratings_list(x) for x in show)}{injury_list(games)}</div>'
            '<p class="homenote">We rate every team, set our own line for each game and compare it with the betting market. The '
            'Research Assistant then looks for why they differ. Research and education, not picks. '
            '<a href="index.html#guide" onclick="if(showTab(&#39;guide&#39;)){scrollTo(0,0);return false}">How to use the site</a></p>'
            + (f'<p class="hint">Showing the last good update for: {theme.esc(", ".join(stale))}.</p>' if stale else ''))
    info = '<div class="info">' + ''.join(
        f'<section class="card"><h3>{theme.esc(title)}</h3><dl>'
        + ''.join(f'<dt>{theme.esc(k)}</dt><dd>{theme.esc(v)}</dd>' for k, v in rows) + '</dl></section>'
        for title, rows in INFO) + '</div>'
    page = theme.render_page(title='AlphaPoint Sports', league='Home', headline='Sharper research, every game',
                             meta_items=[('Updated', updated)],
                             tabs=[('home', 'Home', home),
                                   # its own tab since 2026-12-07 (Dylan); .allspots is what free_copy.py locks
                                   ('spots', f'Best spots ({n_proven})' if n_proven else 'Best spots', f'<div class="allspots">{spots_html}</div>'),
                                   ('spotsguide', 'Strategies', spots_guide()),
                                   ('newsletter', 'Newsletter', newsletter_tab()),
                                   # Model performance is private since 2026-11-23 (Dylan: 'track it here, not publicly'):
                                   # performance.json still feeds the daily digest and weekly email; perf_tab() is kept
                                   ('guide', 'How to use', guide()), ('info', 'Info', info)],
                             extra=fx_extra() + FX_SCRIPT, footer='AlphaPoint Sports · Not financial or gambling advice')
    page = page.replace('</style>', fx_css(home) + LANDING_CSS + perf_page.PERF_CSS + '</style>', 1)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'</head>\n<body>\n{page}\n</body>\n</html>')


LEGAL_SECTIONS = [   # legal.html (Dylan, 2026-11-22: disclaimers before the site goes public). Plain language; formal
                     # Terms of Use and a Privacy Policy should be reviewed by a lawyer before sign-ups or affiliate links.
    ('Research, not advice', [
        'AlphaPoint Sports is a research and education site. Nothing here is betting, financial or legal advice, '
        'and nothing here is a pick or a recommendation to place a bet.',
        'Projections, fair lines, strategies and track records are estimates from models and past data. Past results, '
        'including backtests, do not guarantee future results, and any bet can lose.',
        'Data comes from public sources and is refreshed on a schedule, so it can be late, incomplete or wrong. Always '
        'check the current line and any injury news with your sportsbook before you act on anything.',
        'The Research Assistant notes and the Injury Wire are written by an AI assistant from news reports and official '
        'injury reports, with a link to each source. Scores, records and games-missed counts in them are checked '
        'automatically against official game results twice a day, and statuses are re-checked before each game, but '
        'they can still be wrong or out of date. Always open the linked source.']),
    ('Age and where it is legal', [
        'Sports betting is for adults 21 and over (or the legal age where you live), and only where it is legal. '
        'It is your responsibility to know and follow the laws where you are.',
        'AlphaPoint does not take bets, hold money or work with any sportsbook.']),
    ('Responsible gaming', [
        'Bet only what you can afford to lose. Set a budget and a time limit before you start, and never chase losses.',
        'If betting stops being fun, take a break. Most sportsbooks and many states offer deposit limits, cool-off '
        'periods and self-exclusion.',
        'Help is free and confidential, 24/7: call or text 1-800-GAMBLER (1-800-426-2537). More at the National Council '
        'on Problem Gambling (ncpgambling.org) and Gamblers Anonymous (gamblersanonymous.org).']),
    ('Data, names and logos', [
        'Ratings, odds, injury and game data come from the sources named at the bottom of each page.',
        'AlphaPoint is independent: not affiliated with or endorsed by any league, team, sportsbook, exchange or data '
        'provider. Team names, logos and trademarks belong to their owners and are shown only to identify teams.']),
    ('Copyright and use of this site', [   # Dylan, 2026-11-23: 'no one can copy our ratings or project without consent'
        'AlphaPoint Sports owns its original work on this site: our ratings and power rankings, projected and fair '
        'lines, win probabilities, strategies and their track records, Research Assistant notes, written analysis, '
        'and the site’s software, design and layout. All rights reserved.',
        'You may read the site and share links to it for your own personal, non-commercial use.',
        'Without our written permission you may not copy, republish, redistribute or sell any of that work; scrape, '
        'crawl or bulk-download the site or its data files by automated means; use it to build or feed another '
        'product, model, dataset or service (including training AI models); or copy the site’s code or design.',
        'Data, names and logos that come from others remain theirs (see below); these terms cover only what AlphaPoint '
        'creates. The public source code is visible on GitHub so the site can be hosted there, but it is not licensed '
        'for reuse.']),
    ('Privacy', [
        'The site has no ads, and you can read it without an account. Accounts are optional and handled by Whop: when you sign in, the site keeps one sign-in cookie so it '
        'knows you are a member, and Whop’s own privacy policy covers the details you give Whop.',
        'We count visits with Umami and Cloudflare Web Analytics. Neither uses cookies or follows you to other sites: '
        'they record the page, where the visit came from (for example a link on X), the country and the type of device, '
        'and Umami notes whether the visitor was signed in, not who they are. It also counts taps on the sign-up and newsletter links, and which games are opened and shared. We use this only to see which pages help people.',
        'A few conveniences are saved in your own browser only: your favorite teams, the lines you saw on your last '
        'visit, and whether you have seen the card walkthrough. They are never sent to us, and clearing your browser’s '
        'site data removes them. The site is hosted on Cloudflare, which keeps standard technical logs of visits. '
        'Fonts are served from this site, not from Google.']),
]


AI_CRAWLERS = ['GPTBot', 'CCBot', 'ClaudeBot', 'Claude-Web', 'anthropic-ai',
               'Google-Extended', 'Bytespider', 'Applebot-Extended', 'meta-externalagent',
               'Amazonbot', 'cohere-ai', 'Diffbot', 'ImagesiftBot', 'Omgilibot', 'Timpibot']


INDEXNOW_KEY = '59753cbb05caad827000f116628bb570'


def site_extras():
    """
    404.html (GitHub Pages shows it for any missing page), sitemap.xml and robots.txt (Dylan, 2026-11-23). robots.txt
    asks AI training crawlers to stay out (the copyright notice forbids scraping); search engines stay welcome, and so do
    AI search tools that link to pages (ChatGPT-User, OAI-SearchBot, PerplexityBot: Dylan, 2026-12-22). Crawlers only read
    robots.txt at the root of a domain, so it takes effect once the site has its own domain.
    """
    pages = (['index.html'] + [p for p, *_ in DASHBOARDS if p in ACTIVE]
             + [p for p in ISSUE_PAGES if p not in STUBS] + sorted(GAME_PAGES) + ['links.html', 'legal.html'])
    day = datetime.now().strftime('%Y-%m-%d')
    # a date only where the page really changes daily: search engines ignore the dates of a site that stamps everything 'today'
    fresh = {'index.html', 'strategies.html', PLAYOFFS} | {p for p, *_ in DASHBOARDS} | set(GAME_PAGES) | {f'{x}-power-ratings.html' for x in RATING_PAGES}
    urls = ''.join(f'<url><loc>{LIVE_SITE}{"" if p == "index.html" else p}</loc>{f"<lastmod>{day}</lastmod>" if p in fresh else ""}</url>'
                   for p in pages if os.path.exists(os.path.join(SITE, p)))
    with open(os.path.join(SITE, 'sitemap.xml'), 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    with open(os.path.join(SITE, f'{INDEXNOW_KEY}.txt'), 'w', encoding='utf-8') as f:      # proves to Bing that indexnow.py speaks for this site; public by design
        f.write(INDEXNOW_KEY)
    robots = ['# AlphaPoint Sports: our ratings and research may not be scraped or used to train AI models',
              '# (see legal.html#copyright).']
    robots += [f'User-agent: {b}' for b in AI_CRAWLERS] + ['Disallow: /', '', 'User-agent: *', 'Allow: /', '',
                                                         f'Sitemap: {LIVE_SITE}sitemap.xml']
    with open(os.path.join(SITE, 'robots.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(robots) + '\n')
    links = ''.join(f'<a class="card tile" href="{LIVE_SITE}{p}"><span class="abbr">{theme.esc(a)}</span>'
                    f'<span class="name">{theme.esc(n)}</span></a>' for p, _, _, a, n, *_ in DASHBOARDS if p in ACTIVE)
    body = (f'<div class="info"><section class="card"><h3>That page isn’t here</h3><p>The link may be old or mistyped. '
            f'Try the <a href="{LIVE_SITE}">home page</a> or jump straight to a sport:</p></section></div>'
            f'<div class="tiles">{links}</div>')
    page = theme.render_page(title='Page not found · AlphaPoint Sports', league='404', headline='Page not found',
                             meta_items=[], tabs=[('nf', 'Not found', body)], footer='AlphaPoint Sports')
    page = page.replace('</style>', LANDING_CSS + '</style>', 1)
    # the 404 page can be shown at any depth, so its links back into the site must be absolute
    page = page.replace('href="index.html', f'href="{LIVE_SITE}index.html').replace('href="legal.html', f'href="{LIVE_SITE}legal.html')
    with open(os.path.join(SITE, '404.html'), 'w', encoding='utf-8') as f:
        f.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
                f'<base href="{LIVE_SITE}">\n</head>\n<body>\n{page}\n</body>\n</html>')


def legal_page():
    """legal.html: the full disclaimer and responsible-gaming page the footer of every page links to."""
    body = '<div class="info">' + ''.join(
        '<section class="card"' + (' id="copyright"' if title.startswith('Copyright') else '') + '>'
        f'<h3>{theme.esc(title)}</h3>' + ''.join(f'<p>{theme.esc(p)}</p>' for p in ps) + '</section>'
        for title, ps in LEGAL_SECTIONS) + '</div>'
    page = theme.render_page(title='Disclaimer & responsible gaming · AlphaPoint Sports', league='Disclaimer',
                             headline='Disclaimer & responsible gaming', meta_items=[],
                             tabs=[('legal', 'Disclaimer', body)], footer='AlphaPoint Sports')
    page = page.replace('</style>', LANDING_CSS + '</style>', 1)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'</head>\n<body>\n{page}\n</body>\n</html>')


def externalize(page):
    """
    Move a published page's on-demand data into files beside it (Dylan, 2026-11-22: slim the pages; CBB was 220 KB
    gzipped, half of it data only used when someone taps a team or a matchup): the team pop-up JSON goes to
    <page>_teams.json and the matchup templates to <page>_mu.html, fetched on the first tap (dashboard_theme JS).
    A version stamp in the link makes browsers fetch the new file after each build. The local and shareable copies keep
    everything inline.
    """
    path = os.path.join(SITE, page)
    with open(path, encoding='utf-8') as f:
        s = f.read()
    stem, ver = page[:-5], datetime.now().strftime('%Y%m%d%H%M')
    m = re.search(r'(<script type="application/json" id="team-data")>(.*?)</script>', s, re.S)
    if m and len(m.group(2)) > 5000:
        with open(os.path.join(SITE, f'{stem}_teams.json'), 'w', encoding='utf-8') as f:
            f.write(m.group(2))
        s = s.replace(m.group(0), f'{m.group(1)} data-src="{stem}_teams.json?v={ver}"></script>', 1)
    tpl = re.findall(r'<template id="mu-[^"]*">.*?</template>', s, re.S)
    if tpl:
        with open(os.path.join(SITE, f'{stem}_mu.html'), 'w', encoding='utf-8') as f:
            f.write(''.join(tpl))
        first = s.index(tpl[0])
        for t in tpl:
            s = s.replace(t, '', 1)
        s = s[:first] + f'<div id="mu-src" hidden data-src="{stem}_mu.html?v={ver}"></div>' + s[first:]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(s)


def keep_live_copy(page):
    """
    A page failed and this build has no copy of it (GitHub starts each build with an empty site/): re-publish the copy
    from the last good build, which build.yml unpacks into site_last/, so the site shows the last good page instead
    of a 404. (Until 2026-12-13 this fetched the public GitHub page; that address now only forwards to the gated site.)
    """
    try:
        src = os.path.join(LAST_SITE, page)
        if not os.path.exists(src):
            print(f'  ! No last good copy of {page} to keep.')
            return
        with open(src, encoding='utf-8') as f:
            text = f.read()
        if 'AlphaPoint' not in text:
            print(f'  ! The last copy of {page} looks wrong; not kept.')
            return
        with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
            f.write(text)
        for dep in set(re.findall(r'data-src="([A-Za-z0-9_.-]+)(?:\?[^"]*)?"', text)):   # its on-demand data files
            if os.path.exists(os.path.join(LAST_SITE, dep)):
                shutil.copyfile(os.path.join(LAST_SITE, dep), os.path.join(SITE, dep))
        print(f'  Kept the last good copy of {page}.')
    except Exception as e:
        print(f'  ! Could not keep the last copy of {page}: {e}')


def perf_tab():
    """The Model performance tab from performance.json (refreshed by main() each build)."""
    try:
        with open(os.path.join(HERE, 'performance.json'), encoding='utf-8') as f:
            perf = json.load(f)
        try:
            with open(os.path.join(HERE, 'backtests.json'), encoding='utf-8') as f:
                bt = json.load(f)
        except (OSError, ValueError):
            bt = None
        extra = {}
        for key, fn in (('tags', 'tag_backtest.json'), ('valuation', 'valuation.json'), ('totals', 'totals.json'),
                        ('systems', 'system_test.json')):
            try:
                with open(os.path.join(HERE, fn), encoding='utf-8') as f:
                    extra[key] = json.load(f)
            except (OSError, ValueError):
                pass
        return perf_page.tab(perf, bt, extra)
    except (OSError, ValueError):
        return perf_page.tab(None)


DESCRIPTIONS = {   # <meta name="description"> and the link-preview text (Dylan, 2026-11-23: cosmetic pass)
    'index.html': 'Our line next to the market for every NFL, college football, college basketball, NBA and NHL game, with '
                  'power ratings, injuries and the news behind the gap. Research, not picks.',
    'cfb.html': 'College football power ratings, fair lines and research for every FBS game: line moves, injuries and '
                'why our number differs from the market.',
    'nfl.html': 'NFL power ratings, fair lines and research for every game: line moves, injuries, teasers and why our '
                'number differs from the market.',
    'cbb.html': 'College basketball power ratings, fair lines and research for all of Division I: line moves, '
                'injuries and why our number differs from the market.',
    'nba.html': 'NBA power ratings, fair lines and research for every game: rest, injuries, line moves and why our '
                'number differs from the market.',
    'nhl.html': 'NHL win probabilities with each goalie, fair moneylines and research for every game.',
    'epl.html': 'Premier League win, draw and loss probabilities, fair prices and team news research for every match.',
    'mlb.html': 'MLB power ratings, probable starters, fair lines and research for every game.',
    'golf.html': 'Golf win, top-10 and placement probabilities for PGA Tour events and the majors.',
    'links.html': 'Every AlphaPoint Sports link in one place: the site and our social accounts. Sharper research, every game.',
    'legal.html': 'AlphaPoint Sports disclaimer, responsible gaming resources and terms of use.',
}


TITLES = {     # what people search for (Dylan, 2026-12-22); {week} is filled from the page's next NFL game
    'index.html': 'AlphaPoint Sports: Power Ratings, Fair Lines & Game Research',
    'nfl.html': 'NFL Power Ratings & {week} Lines | AlphaPoint Sports',
    'cfb.html': 'College Football Power Ratings & Lines | AlphaPoint Sports',
    'cbb.html': 'College Basketball Power Ratings & Lines | AlphaPoint Sports',
    'nba.html': 'NBA Power Ratings, Lines & Injuries | AlphaPoint Sports',
    'nhl.html': 'NHL Win Probabilities, Fair Odds & Goalies | AlphaPoint Sports',
}


def page_title(page, s, old):
    """The page's search title (TITLES), else its own."""
    t = TITLES.get(page)
    if not t:
        return old
    wk = re.search(r'<article class="card game gx(?![^"]*final)[^"]*"[^>]*data-gid="\d{4}_(\d\d)_', s)
    n = int(wk.group(1)) if wk else 0
    return t.replace('{week}', f'Week {n}' if 1 <= n <= 18 else 'Playoff' if n else 'Game')


def head_tags(page):
    """
    Add the site icon, home-screen icon, search description and link-preview tags (Open Graph / X cards) to a
    published page's <head>. Skips a page that already has them (a copy kept from the live site).
    """
    path = os.path.join(SITE, page)
    with open(path, encoding='utf-8') as f:
        s = f.read()
    if 'og:image' in s or '<head>' not in s:
        return
    stem = page[:-5]
    m = re.search(r'<title>(.*?)</title>', s, re.S)
    title = theme.esc(page_title(page, s, html_lib.unescape(m.group(1)).strip() if m else 'AlphaPoint Sports'))
    desc = theme.esc(DESCRIPTIONS.get(page, DESCRIPTIONS['index.html']))
    img = (f'{LIVE_SITE}brand/og-'
           f'{stem if os.path.exists(os.path.join(HERE, "brand", f"og-{stem}.png")) else page[:3] if page.endswith("-power-ratings.html") or page == PLAYOFFS else "index" if page.startswith("how-to") else "newsletter" if page in ISSUE_PAGES else "index"}.png')
    if page in GAME_PAGES:
        pic = GAME_PAGES[page]
        img = f'{LIVE_SITE}brand/{pic if os.path.exists(os.path.join(SITE, "brand", pic)) else f"og-{page[:3]}.png"}'
    url = LIVE_SITE + ('' if page == 'index.html' else page)
    pairs = [('name', 'description', desc), ('name', 'theme-color', '#0b1a2e'),
             ('name', 'apple-mobile-web-app-title', 'AlphaPoint'),
             ('property', 'og:type', 'website'), ('property', 'og:site_name', 'AlphaPoint Sports'),
             ('property', 'og:title', title), ('property', 'og:description', desc), ('property', 'og:url', url),
             ('property', 'og:image', img), ('property', 'og:image:width', '1200'), ('property', 'og:image:height', '630'),
             ('name', 'twitter:card', 'summary_large_image'), ('name', 'twitter:site', '@' + theme.X_HANDLE), ('name', 'twitter:title', title),
             ('name', 'twitter:description', desc), ('name', 'twitter:image', img)]
    tags = [f'<meta {k}="{n}" content="{v}">' for k, n, v in pairs]
    tags += ['<link rel="icon" type="image/png" sizes="32x32" href="brand/favicon-32.png">',
             '<link rel="icon" type="image/png" sizes="48x48" href="brand/favicon-48.png">',
             '<link rel="apple-touch-icon" href="brand/icon-180.png">']
    # developer notes stay out of the published page (2026-11-23 audit: comments carried names and dates)
    s = re.sub(r'/\*[\s\S]*?\*/', '', s)
    s = re.sub(r'(?m)^[ \t]*//[^\n]*\n', '', s)
    s = re.sub(r'<!--[\s\S]*?-->', '', s)
    if PLAYOFFS in ISSUE_PAGES and page != PLAYOFFS:      # only while the page exists
        s = s.replace('<br><a href="how-to-read-betting-lines.html">', f'<br><a href="{PLAYOFFS}">NFL playoffs</a> \u00b7 <a href="how-to-read-betting-lines.html">', 1)
        if page == 'nfl.html':
            s = re.sub(r'(<div class="sechead"><h2>Games</h2>.*?</div>)', rf'\1<p class="hint"><a style="color:var(--accent)" href="{PLAYOFFS}">See the NFL playoff picture and every matchup</a></p>', s, count=1, flags=re.S)
    if m:   # the title belongs in <head> too (the theme puts it at the top of <body>)
        s = s.replace(m.group(0), '', 1)
        tags.insert(0, f'<title>{title}</title>')
    if page == 'index.html':       # who we are, for search engines: only what the page shows (name, logo, our accounts)
        org = {'@type': 'Organization', '@id': LIVE_SITE + '#org', 'name': 'AlphaPoint Sports', 'url': LIVE_SITE, 'logo': f'{LIVE_SITE}brand/icon-180.png',
               'sameAs': [f'https://x.com/{theme.X_HANDLE}', f'https://www.tiktok.com/@{theme.TIKTOK_HANDLE}']}
        site = {'@type': 'WebSite', '@id': LIVE_SITE + '#site', 'name': 'AlphaPoint Sports', 'url': LIVE_SITE, 'publisher': {'@id': LIVE_SITE + '#org'}}
        tags.append(f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@graph": [org, site]})}</script>')
    if page != '404.html':
        tags.append(f'<link rel="canonical" href="{LIVE_SITE if page in STUBS else url}">')
    tags = '\n'.join(tags) + '\n'
    s = s.replace('</head>', tags + '</head>', 1)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(s)


def links_page():
    """links.html, the link in every social bio (links_page.py)."""
    import links_page as lp
    return lp.render()


def coming_soon(name):
    """The page shown for a sport that isn't published yet (ACTIVE)."""
    body = (f'<div class="info"><section class="card"><h3>{theme.esc(name)} is coming soon</h3>'
            f'<p>We are rebuilding this page on our own models and data we can publish. Until then, these pages are '
            f'live:</p></section></div>'
            + '<div class="tiles">' + ''.join(
                f'<a class="card tile" href="{p}"><span class="abbr">{a}</span><span class="name">{theme.esc(n)}</span>'
                f'<span class="go">Open →</span></a>' for p, _, _, a, n, *_ in DASHBOARDS if p in ACTIVE) + '</div>')
    page = theme.render_page(title=f'{name} · AlphaPoint Sports', league=name, headline=f'{name}: coming soon',
                             meta_items=[], tabs=[('soon', 'Coming soon', body)],
                             footer='AlphaPoint Sports · Not financial or gambling advice')
    page = page.replace('</style>', LANDING_CSS + '</style>', 1)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'</head>\n<body>\n{page}\n</body>\n</html>')


def main():
    os.makedirs(SITE, exist_ok=True)
    results = {}
    try:                                            # new-season preseason files (NFL, CFB) before the models run
        import rollover
        rollover.ensure()
    except Exception as e:                          # never block the build
        print(f'  ! rollover: {e}')
    for page, script, output, _, name, *_ in DASHBOARDS:
        src = os.path.join(HERE, output)
        before = os.path.getmtime(src) if os.path.exists(src) else 0
        ok = run(script)
        # A script can exit cleanly without building (e.g. no data); only a freshly written page counts
        results[page] = ok and os.path.exists(src) and os.path.getmtime(src) > before
        if page not in ACTIVE:                      # built privately; the site gets the coming-soon page
            with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
                f.write(coming_soon(name))
            continue
        if results[page]:
            shutil.copyfile(src, os.path.join(SITE, page))
            try:
                externalize(page)
            except Exception as e:                  # never block publishing: the page still works with inline data
                print(f'  ! {page}: could not move on-demand data to files: {e}')
                shutil.copyfile(src, os.path.join(SITE, page))
        elif not os.path.exists(os.path.join(SITE, page)):
            keep_live_copy(page)
    try:
        import model_performance
        model_performance.build()
    except Exception as e:
        print(f'  ! model performance: {e}')
    for page in sorted(ACTIVE):                     # each league page's Strategies tab, with records graded just above
        try:
            add_strategies(page)
        except Exception as e:                      # never block publishing: the page works without the tab
            print(f'  ! {page}: no Strategies tab: {e}')
    # Render before opening the file: a crash used to leave an empty home page live (2026-11-29). On failure the
    # last published copy is kept instead.
    for page in sorted(ACTIVE):
        try:
            collect_featured(page)
        except Exception as e:                      # never block publishing: the league page keeps its own Featured tab
            print(f'  ! {page}: featured games not moved: {e}')
    try:
        build_game_pages()
    except Exception as e:                          # never block publishing: games keep their pop-ups
        print(f'  ! game pages: {type(e).__name__}: {e}')
    for page, render in (('index.html', lambda: landing(results)), ('legal.html', legal_page), ('links.html', links_page)):
        try:
            html = render()
        except Exception:
            import traceback
            traceback.print_exc()
            print(f'  ! {page}: build failed, keeping the live copy')
            keep_live_copy(page)
            continue
        with open(os.path.join(SITE, page), 'w', encoding='utf-8') as f:
            f.write(html)
    try:
        add_strips()
    except Exception as e:                          # cosmetic: never block publishing
        print(f'  ! game strip: {e}')
    if TOP_ROWS is not None:        # private Top Plays: encrypted log only, never a page on this site (top_plays.py)
        try:
            import top_plays
            top_plays.run(TOP_ROWS)
        except Exception as e:
            print(f'  ! Top Plays skipped: {type(e).__name__}')
    for link, (tab, title, summary) in SECTION_PAGES.items():
        issue_page(link, title, summary, tab, {'strategies': spots_guide, 'newsletter': newsletter_tab}.get(link, str)())
    try:
        search_pages()
        site_extras()
    except Exception as e:                          # cosmetic: never block publishing
        print(f'  ! 404 / sitemap / robots: {e}')
    for page in [p for p, *_ in DASHBOARDS] + ['index.html', 'legal.html', 'links.html', '404.html'] + ISSUE_PAGES + list(GAME_PAGES):
        if os.path.exists(os.path.join(SITE, page)):
            try:
                head_tags(page)
            except Exception as e:                  # cosmetic: never block publishing
                print(f'  ! {page}: could not add head tags: {e}')
    if os.path.isdir(os.path.join(HERE, 'brand')):   # icons and link-preview images (make_brand.py)
        shutil.copytree(os.path.join(HERE, 'brand'), os.path.join(SITE, 'brand'), dirs_exist_ok=True)
    print('\nSite built:', {p: 'ok' if ok else 'FAILED' for p, ok in results.items()})


if __name__ == '__main__':
    main()
