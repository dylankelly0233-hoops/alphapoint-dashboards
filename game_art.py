"""
game_art.py: each game's share picture, 1200x630 (Dylan, 2026-12-22: professional, repeatable across sports, a few formats).
Three formats on one grid, the same for every sport; the matchup decides which, so it never changes between builds:
  paper   light page, names in ink, team badges on the right
  desk    navy page, names in white, team color panels on the right
  color   the two team colors full width, one above the other
Team colors, names and badges like the site's: no logos, no lines or records (they would go stale in a shared link).
"""
import hashlib
import html

INK, NAVY, WHITE = '#0b1a2e', '#0b1a2e', '#ffffff'
CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;overflow:hidden;position:relative;font-family:"Barlow Condensed";font-weight:600}
.top,.foot{position:absolute;left:64px;right:64px;display:flex;align-items:center;justify-content:space-between;font-size:30px;line-height:1}
.brand{display:flex;align-items:center;gap:14px;font-weight:700;font-size:32px;letter-spacing:.3px}.brand img{width:46px;border-radius:9px}
.day{font-weight:700;font-size:38px}.team{position:absolute;left:64px}.city{font-size:30px;line-height:1;margin-bottom:4px;letter-spacing:.4px}.name{font-weight:700;line-height:.98;white-space:nowrap}
.rule{position:absolute;left:64px;right:64px;height:2px}.badge{position:absolute;right:64px;width:172px;height:112px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:62px;border-bottom:12px solid}
.pane{position:absolute;right:0;width:330px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:128px}'''


def _lum(c):
    c = c.lstrip('#')
    c = ''.join(x * 2 for x in c) if len(c) == 3 else c
    return sum(w * (int(c[i:i + 2], 16) / 255) ** 2.2 for w, i in ((.2126, 0), (.7152, 2), (.0722, 4)))


def on(bg):
    """White or navy, whichever reads better on this color (white unless it is clearly worse)."""
    return WHITE if 1.05 / (_lum(bg) + .05) >= 2.9 else INK


def size(names, width, top):
    return min(top, int(width / (.445 * max(map(len, names)))))


def brand(root):
    return f'<div class="brand"><img src="{root}/brand/icon-180.png">AlphaPoint Sports</div>'


def team(y, city, name, px, ink, soft):
    line = f'<div class="city" style="color:{soft}">{city}</div>' if city else ''
    return f'<div class="team" style="top:{y}px;height:150px;display:flex;flex-direction:column;justify-content:center">{line}<div class="name" style="font-size:{px}px;color:{ink}">{name}</div></div>'


def paper(d):
    px, out = size(d['names'], 850, 112 if any(d['city']) else 126), ''
    for i, y in enumerate((142, 324)):
        bg, ink, ring = d['teams'][i]
        out += team(y, d['city'][i], d['names'][i], px, INK, '#5b6779') + f'<div class="badge" style="top:{y + 19}px;background:{bg};color:{ink};border-color:{ring}">{d["abbr"][i]}</div>'
    rule = lambda y, c='#d3d9e2': f'<div class="rule" style="top:{y}px;background:{c}"></div>'
    return (f'<body style="background:#f7f8fa;color:{INK}"><div class="top" style="top:40px">{brand(d["root"])}<span style="color:#5b6779">{d["label"]}</span></div>'
            f'{rule(114, INK)}{out}{rule(308)}{rule(500, INK)}<div class="foot" style="bottom:46px"><span class="day">{d["day"]}</span><span style="color:#5b6779">{d["line"]}</span></div>')


def desk(d):
    px, out = size(d['names'], 740, 112 if any(d['city']) else 126), ''
    for i, y in enumerate((142, 324)):
        bg, ink, _ = d['teams'][i]
        out += team(y, d['city'][i], d['names'][i], px, WHITE, '#a9b6c8') + f'<div class="pane" style="top:{i * 315}px;height:315px;background:{bg};color:{ink}">{d["abbr"][i]}</div>'
    return (f'<body style="background:{NAVY};color:#fff"><div class="top" style="top:40px;right:394px">{brand(d["root"])}<span style="color:#a9b6c8">{d["label"]}</span></div>'
            f'<div class="rule" style="top:114px;right:394px;background:#ffffff33"></div><div class="rule" style="top:500px;right:394px;background:#ffffff33"></div>{out}'
            f'<div class="pane" style="top:313px;height:4px;background:{NAVY}"></div><div class="pane" style="top:0;height:630px;width:4px;right:330px;background:{NAVY}"></div>'
            f'<div class="foot" style="bottom:46px;right:394px"><span class="day">{d["day"]}</span></div>')


def color(d):
    px, out = size(d['names'], 1060, 138 if any(d['city']) else 150), ''
    for i, y in enumerate((0, 262)):
        bg = d['teams'][i][0]
        ink = on(bg)
        out += f'<div style="position:absolute;left:0;right:0;top:{y}px;height:260px;background:{bg}"></div>' + team(y + 55, d['city'][i], d['names'][i], px, ink, ink + 'cc')
    return (f'<body style="background:#fff;color:{INK}">{out}<div class="top" style="top:38px;justify-content:flex-end;color:{on(d["teams"][0][0])}">{d["label"]}</div>'
            f'<div class="foot" style="bottom:28px"><span class="day">{d["day"]}</span>{brand(d["root"])}</div>')


FORMATS = {'paper': paper, 'desk': desk, 'color': color}


def format_for(names):
    return list(FORMATS)[int(hashlib.sha1('|'.join(names).encode()).hexdigest(), 16) % len(FORMATS)]


def page(names, cities, abbr, teams, label, kick, root, fmt=None):
    """The picture as an HTML page. cities: 'Jacksonville' above 'Jaguars', '' for colleges; teams: ((background, text, ring), ...)."""
    e = html.escape
    d = {'names': [e(n) for n in names], 'city': [e(c) for c in cities], 'abbr': [e(a) for a in abbr], 'teams': teams, 'label': e(label), 'root': root,
         'line': 'Our line next to the market', 'day': f'{kick:%A, %B} {kick.day}, {kick.strftime("%I:%M %p").lstrip("0")} ET'}
    faces = ''.join(f'@font-face{{font-family:"Barlow Condensed";font-weight:{w};src:url({root}/brand/fonts/BarlowCondensed-{w}.woff2)}}' for w in (600, 700))
    return f'<!doctype html><meta charset="utf-8"><style>{faces}{CSS}</style>{FORMATS[fmt or format_for(names)](d)}'
