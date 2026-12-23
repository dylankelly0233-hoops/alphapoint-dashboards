"""
site_check.py — AlphaPoint Sports: are the published pages working? (Dylan, 2026-11-30: "a stamp of approval that the
CBB, NFL and CFB pages are working flawlessly" before adding NBA and NHL.)

Reads the built pages (no browser, no API calls, no Claude usage) and checks, per page:
  FAIL  page missing or tiny · not updated in UPDATED_MAX_H hours · a game card without our line, the market or the
        edge · more than half the upcoming games show no number for our line (WARN when fewer) · a pop-up card whose Full details is missing or empty · broken text on a card (nan, undefined, null,
        Traceback, a {placeholder}) · the same game twice
  WARN  flagged gaps the Research Assistant owes but hasn't researched · researched games with no one-line why
  info  games with no market or no Pinnacle line yet (normal at some hours) · '!' source warnings in the build log
  home  featured previews present, no 'News:' chips
Prints a summary; appends one line per page to reports/site_check_log.csv (the track record over days of builds).

Run: python site_check.py [--dir site] [--log /tmp/build.log] [--no-log-file]
"""
import csv
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta

PAGES = {'nfl': 'nfl.html', 'cfb': 'cfb.html', 'cbb': 'cbb.html', 'nba': 'nba.html', 'nhl': 'nhl.html'}
# Not published yet (build_site.ACTIVE): the site holds a coming-soon page, so check the private build the CI writes to
# the repo root. Logged as 'nba-preview' etc. and left out of RESULT; move a sport to PAGES when it goes live.
PREVIEW = {}
GAP_MIN = {'nfl': 2.0, 'cfb': 3.0, 'cbb': 4.0, 'nba': 3.0, 'nhl': 0.3}       # same as gap_research.GAP_MIN
UPDATED_MAX_H = 30
LOG_FILE = os.path.join('reports', 'site_check_log.csv')
BROKEN = re.compile(r'\bnan\b|\bNaN\b|\bundefined\b|\bnull\b|Traceback|\{[a-z_]+\}|\binf\b|−nan')


def _arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv and sys.argv.index(name) + 1 < len(sys.argv) else default


def _text(h):
    h = re.sub(r'<(script|style)\b.*?</\1>', ' ', h, flags=re.S)
    h = re.sub(r'data-tip="[^"]*"|title="[^"]*"', ' ', h)
    return html.unescape(re.sub(r'<[^>]+>', ' ', h))


def _foot(card, label):
    m = re.search(r'<span class="k">' + label + r'(?:<button[^>]*>\?</button>)?</span>\s*(<b>|<span[^>]*>)?(.*?)</(?:b|span)>',
                  card, re.S)
    return _text(m.group(2)).strip() if m else None


def _updated_age_h(page):
    m = re.search(r'Updated <b>([A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M) ET</b>', page)
    if not m:
        return None
    now = datetime.now()
    try:
        t = datetime.strptime(f'{m.group(1)} {now.year}', '%b %d, %I:%M %p %Y')
    except ValueError:
        return None
    if t > now + timedelta(days=2):            # a December page read in January
        t = t.replace(year=now.year - 1)
    return (now - t).total_seconds() / 3600


def _owed(sport):
    """Gaps the Research Assistant owes right now: flagged, unresearched and inside its window (gap_todo: football
    7 days before kickoff, basketball 36 h), so a game next week isn't counted as late."""
    try:
        import gap_todo
        return {str(g['gid']) for g in gap_todo.todo(sport, _arg('--cand', '.')).get('gaps') or []}
    except Exception:
        return set()


def _fav(txt):
    """'Indiana −14' / 'PK' -> (team, signed spread of that team); team None for a pick'em; None if unparseable."""
    t = (txt or '').replace('−', '-').replace('–', '-').strip()
    if re.fullmatch(r'(?i)pk|pick.?em', t):
        return (None, 0.0)
    m = re.match(r'^(.*?)\s*([+-]\d+(?:\.\d+)?)\s*$', t)
    return (m.group(1).strip(), float(m.group(2))) if m else None


def _pin_line(card):
    """Pinnacle's current spread shown on a card's Sharp market row ('A -3 -> B -4' keeps the last one)."""
    m = re.search(r'Sharp market.*?Pinnacle\s*(.*?)</div>', card, re.S)
    if not m:
        return None
    t = _text(re.sub(r'<span class="muted">.*?</span>', '', m.group(1), flags=re.S)).split('·')[0]
    t = t.split('total')[0].split('→')[-1].strip(' ·')     # last number after an arrow; before the total
    return _fav(t.replace('no move', '').strip())


def _disagree(market, pin):
    """Describe a market-vs-Pinnacle disagreement (different favorites, or 3+ points apart); '' when they agree."""
    a, b = _fav(market), pin
    if not a or not b:
        return ''
    (ta, na), (tb, nb) = a, b
    if ta and tb and ta.lower() != tb.lower():
        return f'different favorites: market {ta} {na:+g}, Pinnacle {tb} {nb:+g}'
    if (ta is None) != (tb is None):       # one is a pick'em: the other is its distance from 0
        d = abs(na) + abs(nb)
    else:
        d = abs(na - nb)
    return f'{d:g} points apart: market {market}, Pinnacle {tb or "PK"} {nb:+g}' if d >= 3 else ''


def _mixed(card):
    """Mixed messages on one card (Dylan, 2026-12-23): a player 'out' in the write-up and 'returning' in the injury list, or
    a second total of ours next to 'Our total'."""
    t = _text(card)
    back = re.findall(r"([A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+)+) \([A-Z]{1,4}\) returning \(", t)
    out = [f'{p} is out and returning' for p in dict.fromkeys(back) if re.search(re.escape(p) + r"(?: \([^)]*\))? (?:is|remains|was ruled|has been ruled) out\b", t)]
    return out + (['two totals of ours'] if re.search(r'\bTotal ?Fair \d', t) else [])


def check_page(sport, path):
    fails, warns, stats = [], [], {}
    if not os.path.exists(path) or os.path.getsize(path) < 20000:
        return ['page missing or nearly empty'], warns, stats
    page = open(path, encoding='utf-8').read()
    age = _updated_age_h(page)
    stats['updated_h'] = None if age is None else round(age, 1)
    if age is None:
        warns.append('no "Updated" time found on the page')
    elif age > UPDATED_MAX_H:
        fails.append(f'not updated for {age:.0f} h')
    # the Featured tab shows copies of some cards (inside 'fx-side'): check each game once, on its schedule card
    cards = [m.group(0) for m in re.finditer(r'<article class="card game[^"]*"[^>]*>.*?</article>', page, re.S)
             if 'class="fx-side">' not in page[max(0, m.start() - 40):m.start()]]
    gids = [(re.search(r'data-gid="([^"]+)"', c) or [None, None])[1] for c in cards]
    gids = [g for g in gids if g]
    dup = sorted({g for g in gids if gids.count(g) > 1})
    if dup:
        fails.append(f'{len(dup)} games appear twice (e.g. {dup[0]})')
    up = [c for c in cards if ' final"' not in c[:60] and 'class="card game final' not in c[:60]]
    stats.update(cards=len(cards), upcoming=len(up))
    if not cards:
        warns.append('no game cards (off day?)')
    if 'id="strategies"' not in page:
        warns.append('no Strategies tab')
    no_line, no_pop, broken, no_mkt, no_pin, unresearched = [], [], [], 0, 0, []
    disagree = []
    owed = _owed(sport)       # gaps the Research Assistant owes now (gap_todo)
    for c in cards:
        gid = (re.search(r'data-gid="([^"]+)"', c) or [None, '?'])[1]
        ours = _foot(c, 'Our line') or _foot(c, 'AlphaPoint') or _foot(c, 'Projected')
        mkt, edge = _foot(c, 'Market'), _foot(c, 'Edge') or _foot(c, 'Gap')      # NBA / NHL say Gap
        if not ours or mkt is None or edge is None:
            no_line.append(gid)
        pops, dlg = c.count('class="gpop"'), re.search(r'<dialog class="tmodal gmodal".*?</dialog>', c, re.S)
        if pops and (not dlg or len(_text(dlg.group(0)).split()) < 15):
            no_pop.append(gid)
        bad = BROKEN.search(_text(c))
        if bad:
            broken.append(f'{gid} ("{bad.group(0)}")')
    # our line shown as a dash: the card exists but our model gave no number (2026-12-14: the CFB model failed on every
    # build and all 40 bowl cards showed no line of ours, while the check above passed them)
    # ('PICK' is a line; CBB games against non-Division I teams have no rating on purpose)
    no_ours = [(re.search(r'data-gid="([^"]+)"', c) or [None, '?'])[1] for c in up
               if 'Non-D1' not in c[:300] and not re.search(r'\d|PICK', _foot(c, 'Our line') or _foot(c, 'AlphaPoint') or _foot(c, 'Projected') or '')]
    if no_ours and len(no_ours) * 2 > len(up):
        fails.append(f'{len(no_ours)} of {len(up)} upcoming games have no line of ours (model failed? e.g. {no_ours[0]})')
    elif no_ours:
        warns.append(f'{len(no_ours)} upcoming games have no line of ours (e.g. {no_ours[0]})')
    for c in up:
        gid = (re.search(r'data-gid="([^"]+)"', c) or [None, '?'])[1]
        mkt = _foot(c, 'Market') or ''
        if mkt in ('', '—') or 'Not posted' in mkt:
            no_mkt += 1
            continue
        if sport in ('nba', 'nhl'):
            pass                  # their market line is Pinnacle
        elif 'Sharp market' not in c:
            no_pin += 1
        else:
            dv = _disagree(mkt, _pin_line(c))
            if dv:
                disagree.append(f'{gid} ({dv})')
        if gid in owed and ('class="gra' not in c or 'Not researched yet' in c):
            unresearched.append(gid)
    mixed = [f"{(re.search(r'data-gid=.([^ ]+?).[ >]', c) or [None, '?'])[1]}: {x}" for c in up for x in _mixed(c)]
    if mixed:
        warns.append(f'{len(mixed)} cards contradict themselves ({"; ".join(mixed[:3])})')
    if no_line:
        fails.append(f'{len(no_line)} cards missing our line / market / edge (e.g. {no_line[0]})')
    if no_pop:
        fails.append(f'{len(no_pop)} cards with an empty or missing Full details (e.g. {no_pop[0]})')
    if broken:
        fails.append(f'{len(broken)} cards with broken text: {", ".join(broken[:3])}')
    priced = len(up) - no_mkt
    info = []          # normal at some hours (lines post through the day; Pinnacle posts college lines on game day)
    if up and no_mkt:
        info.append(f'{no_mkt} of {len(up)} upcoming games have no market posted yet')
    if priced and no_pin:
        info.append(f'{no_pin} of {priced} priced games have no Pinnacle line yet')
    stats['info'] = info
    if disagree:
        warns.append(f'{len(disagree)} games where our market and Pinnacle disagree (check the market source): {"; ".join(disagree[:4])}')
    if unresearched:
        warns.append(f'{len(unresearched)} big gaps not researched yet (e.g. {unresearched[0]})')
    stats.update(no_market=no_mkt, no_pinnacle=no_pin, unresearched=len(unresearched))
    if sport in ('nba', 'nhl'):        # Research Assistant inputs: today's facts in the research file, notes on the current ids
        try:
            c = json.load(open(os.path.join(_arg('--cand', '.'), f'gap_candidates_{sport}.json'), encoding='utf-8'))
            g = c.get('games') or []
            if g and not any(f.get('recent_games') or f.get('goalies') or f.get('out') or f.get('back') or f.get('market_lately')
                             for x in g for f in (x.get('what_changed') or {}).values()):
                warns.append('Research Assistant has no "what changed" facts for any game')
            if c.get('audit'):
                warns.append(f"{len(c['audit'])} research sentences failed the fact-check (catch-up will fix them)")
            old = [k for k in json.load(open(f'gap_notes_{sport}.json', encoding='utf-8')).get('games') or {} if not re.match(r'\d{8}_[A-Z]+_[A-Z]+$', k)]
            if old:
                warns.append(f'{len(old)} research notes use an old game id and cannot show (e.g. {old[0]})')
        except (OSError, ValueError) as e:
            warns.append(f'Research Assistant files unreadable: {type(e).__name__}')
    try:
        import gap_todo
        nw = gap_todo.todo(sport, _arg('--cand', '.')).get('nowhy') or []
        if nw:
            warns.append(f'{len(nw)} researched games with no one-line why (catch-up will fill them)')
    except Exception:
        pass
    return fails, warns, stats


def check_home(path):
    fails, warns = [], []
    if not os.path.exists(path):
        return ['home page missing'], warns
    page = open(path, encoding='utf-8').read()
    if '>News: ' in page:
        fails.append("'News:' chips are back on the home page")
    if 'class="card fx"' not in page:
        warns.append('no featured games on the home page')
    feat = os.path.join(os.path.dirname(path), 'featured.html')
    if not os.path.exists(feat):
        fails.append('featured.html (old links) missing')
    if 'id="featured"' not in page:
        fails.append('the full featured list is missing from the home page')
    return fails, warns


def build_log_warnings(path):
    """'!' lines from the build log, grouped by page section (the build prints '  ! ...' for a failed source)."""
    if not path or not os.path.exists(path):
        return []
    out = []
    for line in open(path, encoding='utf-8', errors='replace'):
        s = line.strip()
        if s.startswith('!') and s not in out:
            out.append(re.sub(r'apiKey=[^&\s]+', 'apiKey=***', s))
    return out


def main():
    d = _arg('--dir', 'site')
    stamp = datetime.now().isoformat(timespec='minutes')
    rows, any_fail = [], False
    print(f'SITE CHECK {stamp}')
    pages = [(s, os.path.join(d, fn), False) for s, fn in PAGES.items()]
    pages += [(s, fn, True) for s, fn in PREVIEW.items() if os.path.exists(fn)]
    for sport, path, preview in pages:
        fails, warns, st = check_page(sport, path)
        status = 'FAIL' if fails else 'WARN' if warns else 'PASS'
        any_fail |= bool(fails) and not preview
        print(f"  {sport.upper():4} {status}{' (preview, not in RESULT)' if preview else ''}  {st.get('cards', 0)} cards ({st.get('upcoming', 0)} upcoming), "
              f"updated {st.get('updated_h', '?')} h ago")
        for f in fails:
            print(f'       FAIL  {f}')
        for w in warns:
            print(f'       warn  {w}')
        for x in st.get('info') or []:
            print(f'       info  {x}')
        rows.append([stamp, sport + ('-preview' if preview else ''), status, st.get('cards', 0), st.get('upcoming', 0), st.get('no_market', ''),
                     st.get('no_pinnacle', ''), st.get('unresearched', ''), ' | '.join(fails + warns)])
    hf, hw = check_home(os.path.join(d, 'index.html'))
    hs = 'FAIL' if hf else 'WARN' if hw else 'PASS'
    any_fail |= bool(hf)
    print(f'  HOME {hs}')
    for f in hf:
        print(f'       FAIL  {f}')
    for w in hw:
        print(f'       warn  {w}')
    rows.append([stamp, 'home', hs, '', '', '', '', '', ' | '.join(hf + hw)])
    bl = build_log_warnings(_arg('--log'))
    if _arg('--log') and os.path.exists(_arg('--log')):
        never = sum(1 for line in open(_arg('--log'), encoding='utf-8', errors='replace')
                    if 'Sharp market (Pinnacle)' in line and 'fetched never' in line)
        if never:
            bl.insert(0, f'! {never} sport(s) with no Pinnacle fetch yet (normal only on the day a sport is added)')
        gone = [m.group(0) for line in open(_arg('--log'), encoding='utf-8', errors='replace')
                for m in [re.search(r'Sharp market \(Pinnacle\): 0 of (\d+) games matched, fetched (?!never)\S+', line)]
                if m and int(m.group(1)) >= 5]
        if gone:      # 2026-12-14: Pinnacle dropped out of a whole fetch and nothing flagged it
            bl.insert(0, f'! Pinnacle missing from a whole fetch in {len(gone)} sport(s) (source change? cards lose the '
                         f'Sharp market row and the Research Assistant loses line moves): {gone[0]}')
    if bl:
        print(f'  BUILD LOG: {len(bl)} source warnings')
        for x in bl[:12]:
            print(f'       {x[:160]}')
    if '--no-log-file' not in sys.argv:
        os.makedirs('reports', exist_ok=True)
        new = not os.path.exists(LOG_FILE)
        with open(LOG_FILE, 'a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(['checked', 'page', 'status', 'cards', 'upcoming', 'no_market', 'no_pinnacle',
                            'unresearched', 'issues'])
            w.writerows(rows)
    print('RESULT: ' + ('FAIL' if any_fail else 'OK'))


if __name__ == '__main__':
    main()
