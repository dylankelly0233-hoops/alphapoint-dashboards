"""
game_pages.py: a page of its own for every game (Dylan, 2026-12-22), so a search or a shared link lands on that matchup.

    nfl-jaguars-cowboys-week-16-2026.html

build_site.main() calls build() once the league pages are finished. Each page is the game's own card and Full details from
the league page, laid out as a page, so the two can never disagree. The look and the scripts are shared files (theme.css,
theme.js), which keeps each page small. After kickoff the last page stays up for KEEP_DAYS with a note saying so.
Each page has its own link-preview picture (matchup, day and time only: nothing in it can go stale), drawn with the Chrome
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

HERE = os.path.dirname(os.path.abspath(__file__))
SPORTS = ('nfl',)
KEEP_DAYS = 30
ROUNDS = {19: 'Wild Card', 20: 'Divisional Round', 21: 'Conference Championship', 22: 'Super Bowl'}
PAGE_RE = re.compile(rf'^(?:{"|".join(SPORTS)})-[a-z0-9-]+-\d{{4}}(?:-\d\d-\d\d)?\.html$')
NOTE = '<p class="gpnote">This game has started or is over. These are the numbers from before it began.</p>'
CSS = """
.gphero .card.game .gacts { border: 0; } .gphero .lead .gfront { display: none; }
.gdetail { max-width: 860px; margin-top: 6px; } .gdetail .gteams { display: block; }
.gprate { margin: 14px 0 2px; font: 700 18px/1.2 var(--display); }
.gpmore { margin-top: 30px; } .gpmore ul.mq { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 380px), 1fr)); column-gap: 40px; }
.gpnote { margin: 0 0 14px; padding: 11px 14px; border-left: 4px solid var(--accent); background: var(--surface-2); font-size: 15px; }
.pagehead .wrap { padding-bottom: 12px; }
@media (max-width: 760px) { .gphero .lead .gx > .gtot { display: grid; grid-column: 1 / 3; grid-row: 6; margin: 10px 0 0; padding: 9px 0 10px !important; border-top: 1px solid var(--line); }
  .gphero .lead .gtot::before { display: none; } .gphero .lead .gtot > div > b, .gphero .lead .gtot > div > span:not(.k) { font-size: 21px; } }
"""


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def when_label(g):
    """('Week 16', 'week-16-2026') for the NFL; ('', '2026-12-30') for anything else."""
    m = re.match(r'(\d{4})_(\d\d)_', g['gid']) if g['league'] == 'nfl' else None
    if not m:
        return '', g['kick'].strftime('%Y-%m-%d')
    name = ROUNDS.get(int(m.group(2)), f'Week {int(m.group(2))}')
    return name, f'{slug(name)}-{m.group(1)}'


def name_of(g):
    return f'{g["league"]}-{slug(g["names"][0])}-{slug(g["names"][1])}-{when_label(g)[1]}.html'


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


def page_html(g, card, tag, colors, badges, others, files, extra, when):
    """The finished page (without head tags) for one game."""
    away, home = g['names']
    title = f'{away} {"vs." if g["neutral"] else "at"} {home}'
    body = re.search(r'<div class="tbody">(.*)</div></dialog>', card, re.S).group(1)
    body = body[body.index('<div class="gteams">'):]              # the title and the numbers are in the band above
    top = re.sub(r'<dialog class="tmodal gmodal".*?</dialog>', '', card, flags=re.S)
    top = re.sub(r'<(a|button)\b[^>]*class="gpop"[^>]*>.*?</\1>', f'<a class="gpop" href="{g["league"]}.html">All {g["league"].upper()} games</a>', top, flags=re.S)
    for cls, (bg, ink) in zip(g['cls'], colors):
        top = re.sub(rf'<div class="side"(?: style="[^"]*")?>(?=<span class="logo md[^"]* {re.escape(cls or "-")}")',
                     f'<div class="side" style="--band2:{bg};--tink:{ink}">', top, count=1)
    inner = (f'<article class="card gp fx" data-sport="{g["league"]}" {tag}><div class="gphero"><div class="lead"><p class="d">{when}</p>{top}</div></div>'
             f'<div class="gdetail"><h2 class="gprate">Power ratings</h2>{body}</div></article>'
             + (f'<section class="gpmore"><h2 class="rule">{others[0]}</h2>{others[1]}</section>' if others[1] else ''))
    page = theme.render_page(title=title, league=g['league'].upper(), headline=title, meta_items=[('Updated', datetime.now().strftime('%b %d, %I:%M %p').replace(' 0', ' '))],
                             tabs=[('game', 'Game', inner)], extra=extra, footer='AlphaPoint Sports · Not financial or gambling advice')
    page = re.sub(r'<h1 class="title">.*?</h1>', f'<h1 class="title">{html.escape(title)}</h1>', page, count=1, flags=re.S)
    page = page.replace(f'<style>{theme.CSS}</style>', f'<link rel="stylesheet" href="{files[0]}">', 1)
    page = page.replace(f'<style>{theme.badge_css()}</style>', f'<style>{badges}</style>', 1)
    page = page.replace(f'<script>{theme.JS}</script>', f'<script src="{files[1]}"></script>', 1)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<meta name="ap-kick" content="{g["kick"].isoformat()}">\n</head>\n<body>\n{page}\n</body>\n</html>')


# ---- link-preview pictures -------------------------------------------------------------------------------------------
PIC_CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;background:#0b1a2e;color:#fff;font-family:Barlow;border-bottom:14px solid #1d6ff2;padding:44px 60px;overflow:hidden}
.b{display:flex;align-items:center;gap:18px;font:700 44px "Barlow Condensed"}.b img{width:70px;border-radius:16px;border:3px solid #2a4266}.b i{font-style:normal;color:#4b8dff}
.t{margin-left:auto;background:#1d6ff2;border-radius:8px;padding:6px 18px;font:700 32px "Barlow Condensed"}
.m{display:flex;gap:6px;margin:34px 0 30px}.m div{flex:1;height:240px;display:flex;align-items:center;justify-content:center;padding:0 24px;text-align:center;font:700 92px/1 "Barlow Condensed"}
h2{font:700 46px/1.2 "Barlow Condensed"}p{font-size:32px;margin-top:6px;color:#c5d0de}'''


def chrome():
    for c in (os.environ.get('CHROME_BIN'), 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'):
        if c and shutil.which(c):
            return shutil.which(c)
    return None


def picture(g, colors, out, exe):
    root = 'file:///' + HERE.replace('\\', '/').lstrip('/')
    faces = ''.join(f'@font-face{{font-family:"{n}";font-weight:{w};src:url({root}/brand/fonts/{f}-{w}.woff2)}}'
                    for n, f, w in (('Barlow', 'Barlow', 400), ('Barlow Condensed', 'BarlowCondensed', 700)))
    e, size = html.escape, 92 if max(map(len, g['names'])) <= 11 else 70
    label = ' · '.join(x for x in (g['league'].upper(), when_label(g)[0]) if x)
    k = g['kick']
    day = f'{k:%A, %B} {k.day}, {k.strftime("%I:%M %p").lstrip("0")} ET'
    s = (f'<meta charset="utf-8"><style>{faces}{PIC_CSS}</style><div class="b"><img src="{root}/brand/icon-180.png"><span>ALPHA<i>POINT</i> SPORTS</span><span class="t">{label}</span></div>'
         '<div class="m">' + ''.join(f'<div style="background:{bg};color:{ink};font-size:{size}px">{e(n)}</div>' for n, (bg, ink) in zip(g['names'], colors))
         + f'</div><h2>{day}</h2><p>Our line next to the market, and the news behind the gap</p>')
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
    key = json.dumps([g['names'], g['kick'].isoformat(), colors, PIC_CSS])
    return f'og-{page[:-5]}-{hashlib.sha1(key.encode()).hexdigest()[:6]}.png'


def keep_played(site, last, made):
    """Pages from the last build whose game is no longer upcoming: kept KEEP_DAYS after kickoff, with a note. Returns the names."""
    kept = []
    for f in sorted(os.listdir(last)) if os.path.isdir(last) else []:
        if not PAGE_RE.match(f) or f in made:
            continue
        with open(os.path.join(last, f), encoding='utf-8') as fh:
            s = fh.read()
        m = re.search(r'name="ap-kick" content="([^"]+)"', s)
        kick = datetime.fromisoformat(m.group(1)) if m else None
        if not kick or datetime.now() - kick > timedelta(days=KEEP_DAYS):
            continue
        if kick <= datetime.now() and NOTE not in s:
            s = s.replace('<article class="card gp fx"', NOTE + '<article class="card gp fx"', 1)
        with open(os.path.join(site, f), 'w', encoding='utf-8') as fh:
            fh.write(s)
        pic = re.search(r'brand/(og-[\w-]+\.png)', s)
        if pic and os.path.exists(os.path.join(last, 'brand', pic.group(1))):
            os.makedirs(os.path.join(site, 'brand'), exist_ok=True)
            shutil.copyfile(os.path.join(last, 'brand', pic.group(1)), os.path.join(site, 'brand', pic.group(1)))
        kept.append(f)
    return kept
