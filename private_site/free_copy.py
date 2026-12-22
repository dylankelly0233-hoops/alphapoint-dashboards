"""
Make the free copy of the site: the finished pages with every members-only part cut out (not hidden).

    python free_copy.py <full site folder> <free folder>

PAID below is the one list that decides what is paid: move a line in or out to change the split. The copy is checked
before it is kept; if anything paid is still in it, nothing is written and the exit code is 1 (worker.js then shows
visitors the sign-in page, never the full site). Only known file types are copied, so a new data file stays
members-only until it is added to copy_site().
"""
import html
import os
import re
import shutil
import sys

# class (or classes joined with a dot) -> what the visitor sees instead ('' = nothing, '=text' = that text, no box)
PAID = {
    'gra': 'Research Assistant',                     # card front: the one-line read
    'gapwhy': 'Research Assistant',                  # Full details: rating watch, why the market differs
    'strats': 'Strategies',                          # Full details: the Strategies row
    'pricing': '',                                   # cover chances (what the Fair Line Value strategy is made of)
    'fstrat': '',                                    # a strategy named in a featured write-up
    'fmixed': '=No lean. Our signals are mixed on this one.',
    'fchip.proven': '',
    'gtag.bounce': '', 'gtag.teaser': '', 'gtag.system': '',
    'allspots': 'Best spots',                        # the Best spots tab
    'stratgrid': 'The strategies and their records',  # Strategies page (how we test stays free)
    'nlbody': 'This issue',                          # Newsletter tab: titles and dates free, the text for members
}
# Featured games are the teaser (Dylan, 2026-12-06): write-up and full Research Assistant are free on the home page and
# in its full featured list. Strategies and pricing stay members-only there too.
FEATURED_FREE = {'gra', 'gapwhy'}
# Row labels that must be gone. They catch a paid row whose class was renamed without updating PAID.
LABELS = {'Research Assistant': 'gra', 'Strategies': 'strats', 'Our pricing': 'pricing'}
NAME_OK = {'Fair Line Value'}      # strategy names the free "how we test" text may mention

# The free 'Bowl news' row on college bowls: its items only, so the match can never run past the row's end.
BOWL_ROW = re.compile(r'<div class="lmove bowlnews">(?:(?!</?div).)*((?:<div><b>(?:(?!</?div).)*</div>)+)</div>', re.S)

GAME = re.compile(r'^[a-z]+-[a-z0-9-]+-\d{4}(-\d\d-\d\d)?\.html$')      # game_pages.py
PAID_SETS = [(frozenset(k.split('.')), v) for k, v in PAID.items()]
TOKEN = re.compile(r'<!--.*?-->|<(script|style)\b[^>]*>.*?</\1\s*>|<(/?)([a-zA-Z][\w-]*)((?:"[^"]*"|\'[^\']*\'|[^>"\'])*)>', re.S)
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


def featured_parts(s):
    """The page cut into [(text, is a Featured tab game)]."""
    parts, start, depth, pos = [], None, 0, 0
    for m in TOKEN.finditer(s):
        if (m.group(3) or '').lower() != 'article':
            continue
        if start is None:
            if not m.group(2) and 'class="card fx"' in m.group(4):
                parts.append((s[pos:m.start()], False))
                start, depth = m.start(), 1
            continue
        depth += -1 if m.group(2) else 1
        if depth == 0:
            parts.append((s[start:m.end()], True))
            pos, start = m.end(), None
    if start is not None:
        raise ValueError('a featured game never closes')
    return parts + [(s[pos:], False)]


def paid_box(attrs, featured=False):
    """The replacement label if this tag is members-only, else None."""
    m = re.search(r'\bclass\s*=\s*["\']([^"\']*)["\']', attrs)
    have = set(m.group(1).split()) if m else set()
    return next((label for need, label in PAID_SETS if need <= have and not (featured and need <= FEATURED_FREE)), None)


def box(label):
    if label.startswith('='):
        return html.escape(label[1:])
    return (f'<div class="members" style="margin:8px 14px;padding:9px 12px;border:1px dashed #64748b;border-radius:8px;'
            f'font-size:13px">{html.escape(label)}: <span class="mo-acct">free with an account. '
            f'<a href="/login">Join free or sign in</a></span><span class="mo-paid">members only. <a href="/login">Sign in</a>'
            f'</span></div>') if label else ''


def strip(s):
    """(free page, [removed pieces])."""
    done = [strip_part(p, featured) for p, featured in featured_parts(s)]
    return ''.join(d[0] for d in done), [c for d in done for c in d[1]]


def strip_part(s, featured):
    """strip() for one part. Raises ValueError if a paid element never closes."""
    out, cut, pos, i = [], [], 0, None
    tag = depth = label = None
    for m in TOKEN.finditer(s):
        name = (m.group(3) or '').lower()
        if not name or name in VOID or m.group(4).rstrip().endswith('/'):
            continue
        if tag:
            if name == tag:
                depth += -1 if m.group(2) else 1
                if depth == 0:
                    cut.append(s[i:m.end()])
                    out.append(box(label))
                    pos, tag = m.end(), None
        elif not m.group(2):
            label = paid_box(m.group(4), featured)
            if label is not None:
                out.append(s[pos:m.start()])
                tag, depth, i = name, 1, m.start()
    if tag:
        raise ValueError(f'<{tag}> at {i} never closes')
    return ''.join(out) + s[pos:], cut


def plain(s):
    """Visible text plus tooltips, one space between words."""
    s = re.sub(r'<(script|style)\b.*?</\1\s*>', ' ', s, flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]*>', ' ', s)))


def secrets_in(cut, teaser=''):
    """
    Text that only members should see: strategy names, assistant reads, strategy picks and reasons. `teaser` is the text
    of the featured games: an assistant read shown there is not a secret.
    """
    found = set()
    for c in cut:
        names = re.findall(r'id="strat-[^"]*"><h3>(.*?)</h3>', c, re.S)
        lines = re.findall(r'class="(?:sname|swhy|sbet[^"]*|smatch)"[^>]*>([^<]+)<', c)
        if c.startswith('<div class="gra"'):
            read = re.sub(r'^<div class="gra[^>]*>|</div>$|<b\b.*?</b>|<span class="k">.*?</span>', '', c, flags=re.S)
            # a read of a few words is a bare fact the free rows show too ('Maple Leafs: Anthony Stolarz', 2026-12-17);
            # its box is cut from the page either way
            lines += [read] if plain(read).strip() not in teaser and len(plain(read).split()) >= 6 else []
        found |= {plain(x).strip() for x in names}
        found |= {t for t in (plain(x).strip() for x in lines) if len(t) >= 25}
    return {f for f in found if len(f) >= 6} - NAME_OK


def check(free, secrets):
    """Problems found in the free files ({path: text}); empty when it is safe to publish."""
    bad = []
    for path, s in free.items():
        for part, featured in featured_parts(s):
            for m in TOKEN.finditer(part):
                if m.group(3) and not m.group(2) and paid_box(m.group(4), featured) is not None:
                    bad.append(f'{path}: paid element {m.group(0)[:80]}')
            for label, cls in LABELS.items():
                if not (featured and cls in FEATURED_FREE) and re.search(r'<span class="k">\s*' + re.escape(label) + r'\s*<', part):
                    bad.append(f'{path}: a "{label}" row')
        # the raw file too, so text inside scripts, tooltips and data files counts
        text = plain(s) + '\n' + html.unescape(s)
        bad += [f'{path}: paid text "{x[:60]}"' for x in secrets if x in text]
    return bad


def copy_site(src, dst):
    free, cut = {}, []
    for f in sorted(os.listdir(src)):
        if f.endswith('.html') or re.fullmatch(r'[a-z]+_teams\.json', f) or f in ('robots.txt', 'sitemap.xml', 'theme.css', 'theme.js'):
            with open(os.path.join(src, f), encoding='utf-8') as fh:
                s = fh.read()
            if f.endswith('.html'):
                s, c = strip(s)
                cut += c
            free[f] = s
    if 'index.html' not in free:
        raise ValueError('no index.html')
    # home page write-ups and Featured tab games, as published to visitors
    teaser = ' '.join(plain(p) for f, s in free.items() if f.endswith('.html') for p, feat in featured_parts(s) if feat)
    teaser += ' '.join(plain(p) for p in re.findall(r'<article class="card featcard">.*?</article>', free['index.html'], re.S))
    # an assistant read can be the same note as a free 'Bowl news' item: then it is not a secret (2026-12-18, a false alarm
    # on UConn's coaching news kept visitors off the college football page for 16 hours)
    teaser += ' ' + ' '.join(plain(m.group(1)) for f, s in free.items() if f.endswith('.html') for m in BOWL_ROW.finditer(s))
    secrets = secrets_in(cut, teaser)
    if not any('stratgrid' in c[:60] for c in cut) or not secrets:
        raise ValueError('found no strategies to remove: did the Strategies page change?')
    bad = check(free, secrets)
    # A problem on one page leaves out that page only (visitors get its sign-up page), not the whole free site: on
    # 2026-12-17 a false alarm on the NHL page closed the home page to visitors for over two hours. Home must be clean.
    drop = {b.split(':')[0] for b in bad} - {'index.html'}
    if bad and len({'game' if GAME.match(d) else d for d in drop}) <= 2:         # game pages count as one
        print(('::error::Left out of the free copy: ' + ', '.join(sorted(drop)) + '\n  ' + '\n  '.join(bad[:20])).replace('\n', '%0A'))
        free = {f: s for f, s in free.items() if f not in drop}
        bad = check(free, secrets)
    if bad:
        raise ValueError('paid content in the free copy:\n  ' + '\n  '.join(bad[:20]))
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst)
    for f, s in free.items():
        with open(os.path.join(dst, f), 'w', encoding='utf-8', newline='') as fh:
            fh.write(s)
    if os.path.isdir(os.path.join(src, 'brand')):
        shutil.copytree(os.path.join(src, 'brand'), os.path.join(dst, 'brand'))
    return len(free), len(cut), len(secrets)


if __name__ == '__main__':
    try:
        n, c, k = copy_site(sys.argv[1], sys.argv[2])
    except Exception as e:
        shutil.rmtree(sys.argv[2], ignore_errors=True)      # never leave an older or half-made copy behind
        print(f'::error::Free copy not made: {e}'.replace('\n', '%0A'))
        sys.exit(1)
    print(f'Free copy: {n} files, {c} paid parts removed, {k} paid phrases checked')
