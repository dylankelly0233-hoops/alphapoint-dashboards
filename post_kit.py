"""
post_kit.py: ready-to-post drafts for X (Dylan, 2026-12-23: 'driving site traffic is very important', 'Build the post kit').

Every build writes 3 to 5 drafts to the data branch (post_kit.txt) and the 12:20 PM email shows them (refresh_digest_cloud.md).
Dylan picks, edits and posts; nothing here posts anything. Every number and sentence is read from the finished site, so a draft
can't say what the page doesn't. The link shows the game's own picture, and its utm tags show in Umami as source 'x'.

Research, never picks: no strategies, records, bets or how our numbers did. A game on hold (our line misses a quarterback change)
gets a news draft without our number. News about arrests, deaths and the like is never drafted.
Run: python post_kit.py --site site [--now 2026-12-23T12:17]
"""
import html
import os
import re
import sys
from datetime import datetime, timedelta

import game_pages
import marquee

LEAGUES = ('nfl', 'cfb', 'cbb', 'nba', 'nhl')
GAP = {'nfl': 2, 'cfb': 3, 'cbb': 3, 'nba': 2.5}             # a line gap worth a post
TOTAL_GAP = {'nfl': 3, 'cfb': 4, 'cbb': 5}
MOST, AIM, VARIETY = 5, 3, 12
NEWS_MAX = 120                                                  # a news post is one short sentence
LIMIT, URL_LEN = 280, 23                                       # X counts every link as 23 characters
TAGS = '?utm_source=x&utm_medium=social&utm_campaign=kit'
SENSITIVE = re.compile(r'\b(?:arrest|charged|died|death|dead|assault|suicid|lawsuit|abuse|DUI|gun|shooting|cancer|funeral|passed away)', re.I)
SENT = re.compile(r'(?:(?<=[a-z)\d%][.!?])|(?<=[A-Z]{2}[.!?]))\s+(?=[A-Z])')
SKIP = re.compile(r'^New today|\bunofficial\b', re.I)          # an update leans on names given earlier; rumours stay on the page
LEANS = re.compile(r"^(?:He|She|They|His|Her|Their|That|This|These|If (?:he|she|they)|It)\b|\b(?:also|other)\b")      # can't open a post
# news big enough to move a side or a total goes in the post itself (Dylan, 2026-12-23: 'more news if necessary, especially if it is
# really important to the side or total'); anything smaller stays behind the link
KEY = re.compile(r"\bquarterback|\b(?:interim|without|lost|fired|hired) (?:head )?coach|\bcoach [A-Z][^.;]{2,40}\b(?:left|leaves|is leaving|was fired|took|resigned)|\b(?:offensive|defensive) coordinator"
                 r"|\bstarting (?:center|guard|forward|goalie|running back|receiver|left tackle)|\bleading (?:scorer|rusher|receiver|tackler)|plays about (?:2[4-9]|3\d) minutes|\bstar\b|\btorn\b", re.I)
# the blurb says what it is (Dylan, 2026-12-23), and never claims more than the Research Assistant's verdict on the gap
LABEL = {'explained': 'Why the gap:', 'partly': 'Part of the reason:'}
ABBR = re.compile(r'\b(?:Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec|St|Jr|Sr|vs|No)\.$')


def sentences(t):
    out = []
    for s in SENT.split(t):
        if out and ABBR.search(out[-1]):
            out[-1] += ' ' + s
        else:
            out.append(s)
    return [s.strip() for s in out if s.strip()]


def read(site, g):
    """What the game's own page says: (news sentences, our total, market total, our reason for the total, on hold), or None."""
    path = os.path.join(site, game_pages.name_of(g))
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        s = f.read()
    b = re.search(r'<div class="lmove gapwhy">.*?</button></span>(.*?)(?=<div class="lmove|<dialog|</article>)', s, re.S)
    top, _, more = (b.group(1) if b else '').partition('<details')
    p = re.search(r'<p>(.*?)</p>', top, re.S)
    news = sentences(marquee.text(re.sub(r'<span class="ranum">.*?</span>', ' ', p.group(1), flags=re.S))) if p else []
    news = [x for x in news if not SKIP.search(x)]
    tot = re.search(r'Total points:</b>(.*?)</p>', more, re.S)
    why = [x for x in sentences(marquee.text(tot.group(1))) if re.match(r'Our total (?:leans on|expects)', x)] if tot else []
    extra = [n for n in sentences(marquee.text(re.sub(r'<span class="ranum">.*?</span>', ' ', tot.group(1), flags=re.S))) if not SENSITIVE.search(n) and not re.match(r'No |We found no', n)] if tot else []
    num = lambda k: (lambda m: float(m.group(1)) if m else None)(re.search(rf'>{k}<button.*?</button></span><(?:b|span)>([\d.]+)<', s, re.S))
    return {'news': [] if SENSITIVE.search(' '.join(news)) else news, 'ours_t': num('Our total'), 'mkt_t': num('Market total'), 'why': why, 'total_news': extra,
            'hold': 'On hold' in s or 'does not adjust for him' in s or 'does not include it' in s}


def length(t):
    return len(re.sub(r'https?://\S+', 'x' * URL_LEN, t))


def fav(x):
    return re.sub(r' (?:[−-][\d.]+|\d+%)$', '', x)


def important(news):
    """The news a post must carry: the first sentence when it is KEY, plus the next KEY ones, as (long, short) choices, longest first."""
    if not news or LEANS.search(news[0]) or not KEY.search(news[0]):
        return []
    keep = [news[0]] + [n for n in news[1:3] if KEY.search(n)]
    out = [' '.join(keep[:k]) for k in range(len(keep), 0, -1)]
    first = news[0].split('; ')[0]                             # a long sentence can stop at its first full clause
    return out + ([first.rstrip('.') + '.'] if first != news[0] and KEY.search(first) else [])


def verdict(sport, gid):
    """The Research Assistant's verdict on this gap, or None (no note, or out of date)."""
    try:
        import gap_research
        return gap_research.verdict(sport, gid)
    except Exception:
        return None


def drafts(g, x, now):
    """[(kind, points, [the same post in different words])] for one game: two short lines and the link (Dylan, 2026-12-23: 'short
    and punchy'). The link's picture shows the matchup, day and time, so the words don't."""
    lg, (a, h) = g['league'], g['names']
    link = game_pages.SITE + game_pages.name_of(g) + TAGS
    priced = bool(re.search(r' [−-][\d.]+$', g['market'])) and lg != 'nhl'
    m = re.search(r'([\d.]+)$', g['gap'])
    size = float(m.group(1)) if m and lg != 'nhl' else 0
    over = f'{g["market"]} over {the(lg, h if fav(g["market"]) == a else a)}'
    post = lambda *lines: '\n'.join(lines) + '\n' + link

    def tell(short, news, label):
        """The short versions, each with the important news in place of its last line when there is some and it fits."""
        res = []
        for lines in short:
            full = (post(*lines[:-1], f'{label} {n}', '') for n in news)
            res.append(next((f for f in full if length(f) <= LIMIT), post(*lines)))
        return res
    big = important(x['news'])
    out = []
    if priced and not x['hold'] and size >= GAP.get(lg, 99) and x['news'] and re.search(r' [−-][\d.]+$', g['ours']):
        flip = fav(g['ours']) != fav(g['market'])
        first = g['market'] if flip else over                  # when we favor different teams, both are named already
        out.append(('line', 12 + 3 * min(size, 6) + (6 if flip else 0) + (4 if big else 0), tell([
            (f'{first}, says the market.', f'{g["ours"]}, say our numbers.', '', "Here's what's behind the gap:"),
            (f'The market: {first}.', f'Us: {g["ours"]}.', '', f'Where the {size:g}-point gap comes from:'),
            (f'We have {g["ours"]}.', f'The market has {first}.', '', 'The news behind it:')], big,
            LABEL.get(verdict(lg, g['gid']), 'What to know:'))))
    if x['ours_t'] and x['mkt_t'] and not x['hold'] and (x['why'] or x['total_news']):
        d = x['ours_t'] - x['mkt_t']
        if abs(d) >= TOTAL_GAP.get(lg, 99):
            more = 'more' if d > 0 else 'less'
            why = [n for n in x['total_news'][:1] if not LEANS.search(n)]       # the page's own news about scoring
            out.append(('total', 6 + 2 * min(abs(d), 7) + (4 if why else 0), tell([
                (f'{a}-{h}: {x["mkt_t"]:g} points, says the market.', f'{x["ours_t"]:g}, say our numbers.', '', f'Why we expect {more} scoring:'),
                (f'{a}-{h} total: {x["mkt_t"]:g}.', f'Ours: {x["ours_t"]:g}.', '', f'What our numbers see:')], why, 'What may explain it:')))
    short = [n for n in x['news'][:1] if len(n) <= NEWS_MAX and not LEANS.search(n)]
    if (big or short) and priced:
        ends = (f'{over} right now. The full picture:', f'The market has {over}. Our numbers and the rest of the news:')
        ts = [next((f for f in (post(n, '', e) for n in big + short) if length(f) <= LIMIT), None) for e in ends]
        if all(ts):
            out.append(('news', 8 + (6 if big else 0), ts))
    return out


def the(lg, name):
    return name if lg in ('cfb', 'cbb') else f'the {name}'


def pick(site, now):
    games = [g for g in marquee.load(site, LEAGUES, now=now) if g['kick'] >= now + timedelta(hours=3)]         # time to read the email and post
    best = []
    for last in (1, 2, 4):                                    # today and tomorrow first; further ahead only on a thin day
        best = []
        for g in games:
            if (g['kick'].date() - now.date()).days > last:
                continue
            x = read(site, g)
            best += [(marquee.score(g, now) + p + (8 if g['kick'].date() == now.date() else 0), k, t, g) for k, p, t in (drafts(g, x, now) if x else [])]
        if len({b[3]['gid'] for b in best}) >= AIM:
            break
    out, leagues, kinds = [], {}, {}
    while best and len(out) < MOST:                           # one draft a game; each repeat of a sport or a kind counts a little less
        b = max(best, key=lambda b: b[0] - VARIETY * leagues.get(b[3]['league'], 0) - 5 * kinds.get(b[1], 0))
        out.append(b)
        leagues[b[3]['league']], kinds[b[1]] = leagues.get(b[3]['league'], 0) + 1, kinds.get(b[1], 0) + 1
        best = [x for x in best if x[3]['gid'] != b[3]['gid']]
    n, done = {}, []
    for p, k, ts, g in sorted(out, key=lambda b: b[3]['kick']):        # no two drafts of a kind in the same words
        done.append((p, k, ts[(now.toordinal() + n.get(k, 0)) % len(ts)], g))
        n[k] = n.get(k, 0) + 1
    return done


def render(picks, now):
    if not picks:
        return 'No drafts today: no upcoming game has fresh news yet.'
    out = [f'Numbers as of {now.strftime("%a %I:%M %p").replace(" 0", " ")} ET. Lines move: glance at the page before you post.']
    for i, (_, kind, t, g) in enumerate(picks, 1):
        out.append(f'--- Draft {i} · {g["league"].upper()} · post before {g["kick"].strftime("%a %I:%M %p").replace(" 0", " ")} ET · {length(t)} of {LIMIT} characters ---\n{t}')
    return '\n\n'.join(out)


if __name__ == '__main__':
    arg = lambda n, d: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
    t = datetime.fromisoformat(arg('--now', datetime.now().isoformat()))
    print(render(pick(arg('--site', 'site'), t), t))
