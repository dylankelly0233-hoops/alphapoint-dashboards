"""
game_art.py: each game's share picture, 1200x630: a light page, team names in navy, a badge in each team's colors. The same for
every sport (Dylan, 2026-12-22: he picked this one over a navy and a full-color format, "navy team colors on navy background
doesn't go great"). Team colors, names and badges like the site's: no logos, no lines or records (stale in a shared link).
"""
import html

INK = '#0b1a2e'
CSS = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;overflow:hidden;position:relative;font-family:"Barlow Condensed";font-weight:600}
.top,.foot{position:absolute;left:64px;right:64px;display:flex;align-items:center;justify-content:space-between;font-size:30px;line-height:1}
.brand{display:flex;align-items:center;gap:14px;font-weight:700;font-size:32px;letter-spacing:.3px}.brand img{width:46px;border-radius:9px}
.day{font-weight:700;font-size:38px}.team{position:absolute;left:64px}.city{font-size:30px;line-height:1;margin-bottom:4px;letter-spacing:.4px}.name{font-weight:700;line-height:.98;white-space:nowrap}
.rule{position:absolute;left:64px;right:64px;height:2px}.badge{position:absolute;right:64px;width:172px;height:112px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:62px;border-bottom:12px solid}'''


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


def page(names, cities, abbr, teams, label, kick, root):
    """The picture as an HTML page. cities: 'Jacksonville' above 'Jaguars', '' for colleges; teams: ((background, text, ring), ...)."""
    e = html.escape
    d = {'names': [e(n) for n in names], 'city': [e(c) for c in cities], 'abbr': [e(a) for a in abbr], 'teams': teams, 'label': e(label), 'root': root,
         'line': 'Sharper research, every game', 'day': f'{kick:%A, %B} {kick.day}, {kick.strftime("%I:%M %p").lstrip("0")} ET'}
    faces = ''.join(f'@font-face{{font-family:"Barlow Condensed";font-weight:{w};src:url({root}/brand/fonts/BarlowCondensed-{w}.woff2)}}' for w in (600, 700))
    return f'<!doctype html><meta charset="utf-8"><style>{faces}{CSS}</style>{paper(d)}'
