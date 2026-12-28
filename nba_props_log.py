"""
nba_props_log.py
The encrypted log and the private page block for the NBA player projections test (rules: nba_props.py). Standard library
only: the Cloudflare step has no pandas. nba_props.log is append-only: one encrypted, compressed line per build (AES-256,
the TOP_PLAYS_KEY secret), because the repo is public. The block is shown only on the login-gated Top Plays page.
"""
import html
import json
import math
import os
import random
import zlib
from datetime import datetime

import top_plays as tp

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nba_props.log')
ALL = ['minutes', 'pts', 'reb', 'ast', 'tpm']
NAMES = {'minutes': 'Minutes', 'pts': 'Points', 'reb': 'Rebounds', 'ast': 'Assists', 'tpm': 'Threes'}
MIN_GRADED = 1500


def read():
    """Every record. Raises if a line can't be read, so a bad key or file never leads to double entries."""
    out = []
    if os.path.exists(LOG):
        with open(LOG, encoding='ascii') as f:
            for line in f:
                if line.strip():
                    out += json.loads(zlib.decompress(tp._crypt(line.strip().encode() + b'\n', True)))
    return out


def append(recs):
    if recs:
        with open(LOG, 'a', encoding='ascii', newline='\n') as f:
            f.write(tp._crypt(zlib.compress(json.dumps(recs, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)).decode().strip() + '\n')


def results(log, kind):
    """[(stat, graded, our miss, season-average miss, last-10 miss, gain, low, high of the 95% range, share in range)]"""
    act = {r['gid']: r['a'] for r in log if r['type'] == 'g_' + kind}
    rows = [(r['gid'][:8], q, act[r['gid']][q[0]]) for r in log if r['type'] == kind and r['gid'] in act for q in r['p'] if q[0] in act[r['gid']]]
    out, n = [], len(rows)
    for i, s in enumerate(ALL if rows else []):
        miss = [[abs(a[i] - q[c]) for _, q, a in rows] for c in (2 + i, 15 + i, 20 + i)]      # ours, season average, last 10
        e, sa, l10 = (sum(m) / n for m in miss)
        base, days = miss[1] if sa <= l10 else miss[2], {}
        for (d, _, _), b, o in zip(rows, base, miss[0]):
            x = days.setdefault(d, [0.0, 0])
            x[0], x[1] = x[0] + b - o, x[1] + 1
        rng, days = random.Random(0), list(days.values())
        boot = sorted((lambda k: sum(x[0] for x in k) / sum(x[1] for x in k))(rng.choices(days, k=len(days))) for _ in range(1000))
        held = None if not i else sum(math.floor(q[5 + 2 * i]) <= a[i] <= math.ceil(q[6 + 2 * i]) for _, q, a in rows) / n
        out.append((s, n, e, sa, l10, 1 - e / min(sa, l10), boot[25], boot[974], held))
    return out


def _clock(iso):
    return datetime.fromisoformat(iso).astimezone(tp.ET).strftime('%I:%M %p').lstrip('0')


def page_html(log, now=None):
    """Today's projections, then how they have done."""
    now = now or datetime.now(tp.ET)
    today = {}
    for r in log:                                      # the late one replaces the early one
        if r['type'] in ('early', 'late') and r['gid'].startswith(now.strftime('%Y%m%d')):
            today[r['gid']] = r
    o = ('<h2>NBA player projections (test)</h2><p class="meta">Minutes first, then stats from those minutes. The small numbers are the likely range. '
         'Not picks: this only tests how accurate they are.</p>')
    for r in sorted(today.values(), key=lambda r: r['tip']):
        o += (f'<details class="play"><summary><b>{html.escape(r["away"])} at {html.escape(r["home"])}</b> <span class="meta">{_clock(r["tip"])} ET, '
              f'projected at {_clock(r["at"])}</span></summary><div style="overflow-x:auto"><table><tr><th>Player</th>' + ''.join(f'<th>{NAMES[s]}</th>' for s in ALL) + '</tr>')
        for q in sorted(r['p'], key=lambda q: (q[1] != r['away'], -q[3])):
            o += f'<tr><td>{html.escape(q[0])} <span class="meta">{html.escape(q[1])}</span></td>' + ''.join(
                f'<td>{q[2 + i]:.1f}' + (f' <span class="meta">{q[5 + 2 * i]:.0f} to {q[6 + 2 * i]:.0f}</span>' if i else '') + '</td>' for i in range(5)) + '</tr>'
        o += '</table></div></details>'
    if not today:
        o += '<p class="meta">None yet today. The first ones are made after 10:30 AM ET on game days.</p>'
    for kind, title in (('late', 'Accuracy, projected close to tip-off (the main test)'), ('early', 'Accuracy, projected in the morning')):
        res = results(log, kind)
        o += f'<h2>{title}</h2>'
        if not res:
            o += '<p class="meta">Nothing graded yet.</p>'
            continue
        o += ('<div style="overflow-x:auto"><table><tr><th>Stat</th><th>Graded</th><th>Our miss</th><th>Season average</th><th>Last 10</th>'
              '<th>Better by</th><th>In likely range</th></tr>')
        for s, n, e, sa, l10, g, lo, hi, held in res:
            o += (f'<tr><td>{NAMES[s]}</td><td>{n:,}</td><td><b>{e:.2f}</b></td><td>{sa:.2f}</td><td>{l10:.2f}</td><td>{100 * g:+.1f}%</td>'
                  f'<td>{"" if held is None else f"{100 * held:.0f}%"}</td></tr>')
        o += '</table></div>'
        if kind == 'late':
            n, ok = res[0][1], [NAMES[r[0]] for r in res if r[5] >= (.03 if r[0] == 'minutes' else .02) and r[6] > 0]
            o += '<p class="meta">' + (f'Too early to judge: {n:,} of {MIN_GRADED:,} needed.' if n < MIN_GRADED else 'Passing: ' + (', '.join(ok) or 'none') + '.') + '</p>'
    return o


def page_block():
    """For top_plays.page: empty when there is nothing to show or anything goes wrong, so Top Plays always gets its page."""
    try:
        log = read()
        return page_html(log) if log else ''
    except Exception as e:
        print(f'NBA player projections block skipped: {type(e).__name__}')
        return ''
