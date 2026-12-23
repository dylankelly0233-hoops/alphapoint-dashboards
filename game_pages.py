"""
game_pages.py: a page of its own for every game (Dylan, 2026-12-22), so a search or a shared link lands on that matchup.

    nfl-jaguars-cowboys-week-16-2026.html

build_site.main() calls build() once the league pages are finished. Each page is the game's own card and Full details from
the league page, laid out as a page, so the two can never disagree. The look and the scripts are shared files (theme.css,
theme.js), which keeps each page small. After kickoff the last page stays up for KEEP_DAYS with a note saying so.
Each page has its own link-preview picture (game_art.py: matchup, day and time only, nothing that can go stale), drawn with the Chrome
that GitHub's build machines already have. No Chrome = the sport's own picture. Other sports: add them to SPORTS.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import dashboard_theme as theme
import finals
import game_art

HERE = os.path.dirname(os.path.abspath(__file__))
SPORTS = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')
KEEP_DAYS = {'nfl': 30, 'cfb': 30, 'cbb': 2, 'nba': 7, 'nhl': 7}       # college basketball plays up to 150 games a day
KIND = {'nba': ('Line & Injuries', 'our line'), 'nhl': ('Win Odds & Goalies', 'our win chances')}      # search title, description
SITE = 'https://alphapointsports.com/'
LEAGUE = {'cfb': 'College football', 'cbb': 'College basketball'}
SPORT = {'nfl': 'American Football', 'cfb': 'American Football', 'cbb': 'Basketball', 'nba': 'Basketball', 'nhl': 'Ice Hockey'}
ROUNDS = {19: 'Wild Card', 20: 'Divisional Round', 21: 'Conference Championship', 22: 'Super Bowl'}
PAGE_RE = re.compile(rf'^(?:{"|".join(SPORTS)})-[a-z0-9-]+-\d{{4}}(?:-\d\d-\d\d)?\.html$')
NOTE = '<p class="gpnote">This game has started or is over. These are the numbers from before it began.</p>'
NEWS = ('<p class="gpnews">The weekly newsletter: what we tested, what we learned and what changed. <a href="newsletter.html" data-umami-event="newsletter-read">Read it</a> '
        '<a href="/login" data-umami-event="newsletter-email">Get it by email</a></p>')
CSS = """
.gphero .card.game .gacts { border: 0; } .gphero .lead .gfront { display: none; }
.gdetail { max-width: 860px; margin-top: 6px; } .gdetail .gteams { display: block; }
.gprate { margin: 14px 0 2px; font: 700 18px/1.2 var(--display); }
.gpmore { margin-top: 30px; } .gpmore ul.mq { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 380px), 1fr)); column-gap: 40px; }
.gpnote { margin: 0 0 14px; padding: 11px 14px; border-left: 4px solid var(--accent); background: var(--surface-2); font-size: 15px; }
.gpnote b { font: 700 24px/1.2 var(--display); display: block; margin-bottom: 3px; }
.gpnews { margin: 28px 0 0; padding-top: 14px; border-top: 1px solid var(--line); font-size: 15px; color: var(--muted); } .gpnews a { margin-left: 8px; color: var(--accent); text-decoration: none; font-weight: 600; white-space: nowrap; }
.pagehead .wrap { padding-bottom: 12px; } h1.title { white-space: normal; text-wrap: balance; }
.gphero .lead .side ~ .side .tlink { text-align: right; } .gdetail .mubtn { margin-left: 8px; }
@media (max-width: 760px) { .gphero .lead .gx > .gtot { display: grid; grid-column: 1 / 3; grid-row: 6; margin: 10px 0 0; padding: 9px 0 10px !important; border-top: 1px solid var(--line); }
  .gphero .lead .gtot::before { display: none; } .gphero .lead .gtot > div > b, .gphero .lead .gtot > div > span:not(.k) { font-size: 21px; } }
"""


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', re.sub(r"['’&.]", '', s.lower())).strip('-')


def when_label(g):
    """('Week 16', 'week-16-2026') for the NFL; ('', '2026-12-30') for anything else."""
    m = re.match(r'(\d{4})_(\d\d)_', g['gid']) if g['league'] == 'nfl' else None
    if not m:
        return '', g['kick'].strftime('%Y-%m-%d')
    name = ROUNDS.get(int(m.group(2)), f'Week {int(m.group(2))}')
    return name, f'{slug(name)}-{m.group(1)}'


def name_of(g):
    return f'{g["league"]}-{slug(g["names"][0])}-{slug(g["names"][1])}-{when_label(g)[1]}.html'


def cities(card):
    """('Jacksonville', 'Dallas') from the card's two team names; '' where the site shows none (colleges)."""
    sides = re.findall(r'<div class="side".*?</div>', card, re.S)[:2]
    return [html.unescape((re.search(r'<i class="fcity">(.*?)</i>', x) or [None, ''])[1]).strip() for x in sides]


def _strip_notes(s):          # developer notes stay out of published files (same rule as build_site.head_tags)
    return re.sub(r'(?m)^[ \t]*//[^\n]*\n', '', re.sub(r'/\*[\s\S]*?\*/', '', s))


def shared_files(site):
    """theme.css and theme.js; returns their addresses with a version, so browsers fetch them again only after a change."""
    css = _strip_notes(theme.CSS).replace('dialog.gmodal', ':is(dialog.gmodal, .gdetail)') + CSS
    out = []
    for name, text in (('theme.css', css), ('theme.js', _strip_notes(theme.JS))):
        with open(os.path.join(site, name), 'w', encoding='utf-8') as f:
            f.write(text)
        out.append(f'{name}?v={hashlib.sha1(text.encode()).hexdigest()[:8]}')
    return out


def for_search(g, card):
    """
    The matchup, sport and start time in the form search engines read (schema.org; Dylan, 2026-12-22), and where the page sits
    on the site. Only what the page itself shows: Google's rule. No venue, as the page has none, so no Google event listing.
    """
    from zoneinfo import ZoneInfo
    away, home = [f'{c} {n}'.strip() for c, n in zip((*g['cities'], '', '')[:2], g['names'])]
    team = lambda n: {'@type': 'SportsTeam', 'name': n, 'sport': SPORT[g['league']]}
    url, league = SITE + name_of(g), LEAGUE.get(g['league'], g['league'].upper())
    title = f'{g["names"][0]} {"vs." if g["neutral"] else "at"} {g["names"][1]}'
    game = {'@type': 'SportsEvent', 'name': f'{away} {"vs." if g["neutral"] else "at"} {home}', 'sport': SPORT[g['league']], 'url': url,
            'startDate': f'{g["kick"]:%Y-%m-%d}' if 'TBD' in card else g['kick'].replace(tzinfo=ZoneInfo('America/New_York')).isoformat(),
            **({'competitor': [team(away), team(home)]} if g['neutral'] else {'awayTeam': team(away), 'homeTeam': team(home)})}
    trail = [('Home', SITE), (league, f'{SITE}{g["league"]}.html'), (title, url)]
    crumbs = {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': i, 'name': n, 'item': u} for i, (n, u) in enumerate(trail, 1)]}
    text = json.dumps({'@context': 'https://schema.org', '@graph': [game, crumbs]}, ensure_ascii=False).replace('<', '\\u003c')
    return f'<script type="application/ld+json">{text}</script>'


def page_html(g, card, tag, colors, badges, others, files, extra, when):
    """The finished page (without head tags) for one game."""
    away, home = g['names']
    title = f'{away} {"vs." if g["neutral"] else "at"} {home}'
    body = re.search(r'<div class="tbody">(.*)</div></dialog>', card, re.S).group(1)
    body = body[body.index('<div class="gteams">'):]              # the title and the numbers are in the band above
    soon = re.search(r'<div class="gsoon">(?:<b class="grh">.*?</b>)?(.*?)</div>', card, re.S)      # this page has no card front to point to
    body = body.replace('Not researched yet. The front of the card says when the notes arrive.', re.sub(r'<[^>]+>', '', soon.group(1)).strip() if soon else 'Not researched yet.')
    top = re.sub(r'<dialog class="tmodal gmodal".*?</dialog>', '', card, flags=re.S)
    top = re.sub(r'<(a|button)\b[^>]*class="gpop"[^>]*>.*?</\1>', f'<a class="gpop" href="{g["league"]}.html">All {g["league"].upper()} games</a>', top, flags=re.S)
    for cls, (bg, ink, _) in zip(g['cls'], colors):
        top = re.sub(rf'<div class="side"(?: style="[^"]*")?>(?=<span class="logo md[^"]* {re.escape(cls or "-")}")',
                     f'<div class="side" style="--band2:{bg};--tink:{ink}">', top, count=1)
    inner = (f'<article class="card gp fx" data-sport="{g["league"]}" {tag}><div class="gphero"><div class="lead"><p class="d">{when}</p>{top}</div></div>'
             f'<div class="gdetail"><h2 class="gprate">Power ratings</h2>{body}</div></article>'
             + (f'<section class="gpmore"><h2 class="rule">{others[0]}</h2>{others[1]}</section>' if others[1] else '') + NEWS)
    page = theme.render_page(title=title, league=g['league'].upper(), headline=title, meta_items=[('Updated', datetime.now().strftime('%b %d, %I:%M %p').replace(' 0', ' '))],
                             tabs=[('game', 'Game', inner)], extra=extra, footer='AlphaPoint Sports · Not financial or gambling advice')
    page = re.sub(r'<h1 class="title">.*?</h1>', f'<h1 class="title">{html.escape(title)}</h1>', page, count=1, flags=re.S)
    page = page.replace(f'<style>{theme.CSS}</style>', f'<link rel="stylesheet" href="{files[0]}">', 1)
    page = page.replace(f'<style>{theme.badge_css()}</style>', f'<style>{badges}</style>', 1)
    page = page.replace(f'<script>{theme.JS}</script>', f'<script src="{files[1]}"></script>', 1)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<meta name="ap-kick" content="{g["kick"].isoformat()}">\n{for_search(g, card)}\n</head>\n<body>\n{page}\n</body>\n</html>')


# ---- link-preview pictures -------------------------------------------------------------------------------------------


def chrome():
    for c in (os.environ.get('CHROME_BIN'), 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'):
        if c and shutil.which(c):
            return shutil.which(c)
    return None


def picture(g, colors, out, exe):
    root = 'file:///' + HERE.replace('\\', '/').lstrip('/')
    label = ' · '.join(x for x in (LEAGUE.get(g['league'], g['league'].upper()), when_label(g)[0]) if x)
    s = game_art.page(g['names'], g['cities'], g['abbr'], colors, label, g['kick'], root)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        src = os.path.join(tmp, 'c.html')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(s)
        subprocess.run([exe, '--headless', '--disable-gpu', '--no-sandbox', '--hide-scrollbars', '--allow-file-access-from-files', f'--user-data-dir={tmp}/p',
                        '--window-size=1200,630', '--virtual-time-budget=2000', f'--screenshot={out}', 'file:///' + src.replace('\\', '/').lstrip('/')],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True)


def pictures(jobs, site, last):
    """jobs: [(game, colors, file name)]. Reuses the last build's picture when nothing in it changed (the name says so)."""
    os.makedirs(os.path.join(site, 'brand'), exist_ok=True)
    todo = []
    for g, colors, name in jobs:
        old = os.path.join(last, 'brand', name)
        if os.path.exists(old):
            shutil.copyfile(old, os.path.join(site, 'brand', name))
        else:
            todo.append((g, colors, os.path.join(site, 'brand', name)))
    exe = chrome()
    if todo and not exe:
        print('  ! game pictures: no Chrome here, using the sport picture')
        return

    def one(j):
        try:
            picture(*j, exe)
        except Exception as e:                  # the page then uses the sport's picture
            print(f'  ! game picture {os.path.basename(j[2])}: {type(e).__name__}')
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, todo))
    print(f'  Game pictures: {len(todo)} drawn, {len(jobs) - len(todo)} reused')


def picture_name(g, colors, page):
    with open(game_art.__file__, encoding='utf-8') as f:          # a new design draws every picture again
        key = json.dumps([g['names'], g['cities'], g['abbr'], g['kick'].isoformat(), colors, f.read()])
    return f'og-{page[:-5]}-{hashlib.sha1(key.encode()).hexdigest()[:6]}.png'


def final_note(page, scores):
    """The note with the final score for a finished game's page; None until we have it."""
    card = re.search(r'<article class="card game gx[^"]*"[^>]*data-gid="([^"]+)".*?</article>', page, re.S)
    sides = re.findall(r'<span class="gname">(.*?)</span>', card.group(0), re.S)[:2] if card else []
    if len(sides) != 2:
        return None
    names = [re.sub(r'<i class="fcity">.*?</i>|<[^>]+>', '', x).strip() for x in sides]
    keys = [(re.search(r'data-team="([^"]+)"', x) or [None, n])[1] for x, n in zip(sides, names)]       # a small school has no team button
    pts = finals.score(scores, card.group(1), *map(html.unescape, keys))
    if not pts:
        return None
    return f'<p class="gpnote"><b>Final: {names[0]} {pts[0]}, {names[1]} {pts[1]}</b>The numbers below are from before the game.</p>'


def keep_played(site, last, made):
    """Pages from the last build whose game is no longer upcoming: kept KEEP_DAYS after kickoff, with a note. Returns the names."""
    kept, scores = [], {}
    for f in sorted(os.listdir(last)) if os.path.isdir(last) else []:
        if not PAGE_RE.match(f) or f in made:
            continue
        with open(os.path.join(last, f), encoding='utf-8') as fh:
            s = fh.read()
        m = re.search(r'name="ap-kick" content="([^"]+)"', s)
        kick = datetime.fromisoformat(m.group(1)) if m else None
        if not kick or datetime.now() - kick > timedelta(days=KEEP_DAYS[f[:3]]):
            continue
        if kick.date() != datetime.now().date():                  # 'Today' was written on the day of the game
            s = re.sub(r'(<p class="d"><b>)(?:Today|Tomorrow)(</b>)', lambda m: f'{m[1]}{kick:%a, %b} {kick.day}{m[2]}', s, count=1)
        if kick <= datetime.now():
            note = final_note(s, scores.setdefault(f[:3], finals.load(f[:3]))) or NOTE
            if note != NOTE or 'class="gpnote"' not in s:
                s = re.sub(r'<p class="gpnote">.*?</p>', '', s, flags=re.S).replace('<article class="card gp fx"', note + '<article class="card gp fx"', 1)
        with open(os.path.join(site, f), 'w', encoding='utf-8') as fh:
            fh.write(s)
        pic = re.search(r'brand/(og-[\w-]+\.png)', s)
        if pic and os.path.exists(os.path.join(last, 'brand', pic.group(1))):
            os.makedirs(os.path.join(site, 'brand'), exist_ok=True)
            shutil.copyfile(os.path.join(last, 'brand', pic.group(1)), os.path.join(site, 'brand', pic.group(1)))
        kept.append(f)
    return kept
