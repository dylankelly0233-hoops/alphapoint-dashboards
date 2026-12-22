"""
game_art.py: the look of each game's share picture, 1200x630 (Dylan, 2026-12-22: "be creative ... they don't have to be so
blocky and the same"). The game picks its scene: snow for Christmas games, stadium lights for night games, and for the rest
one of three (painted field, diagonal clash, retro stripes), chosen from the matchup so it never changes between builds.
Team colors and names only: no logos, no lines or records (they would go stale).
"""
import html
import random

W, H = 1200, 630
BASE = '''*{box-sizing:border-box;margin:0}body{width:1200px;height:630px;overflow:hidden;position:relative;background:#0b1a2e;color:#fff;font-family:"Barlow Condensed";font-weight:800}
svg.bg{position:absolute;inset:0}.x{position:absolute;white-space:nowrap;line-height:.9}
.brand{position:absolute;display:flex;align-items:center;gap:12px;font-size:32px;font-weight:700}.brand img{width:46px;border-radius:11px}.brand i{font-style:normal;color:#7fb0ff}
.day{font-weight:700;font-size:42px;line-height:1.1}.lab{font-weight:700;font-size:32px;line-height:1.1}'''


def _rgb(c):
    c = c.lstrip('#')
    c = ''.join(x * 2 for x in c) if len(c) == 3 else c
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def mix(c, d, t):
    return '#' + ''.join(f'{round(a + (b - a) * t):02x}' for a, b in zip(_rgb(c), _rgb(d)))


def lum(c):
    return sum(w * (v / 255) ** 2.2 for w, v in zip((.2126, .7152, .0722), _rgb(c)))


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)))
    return (y + .05) / (x + .05)


def bright(team):
    """The team's color that shows up best on a dark background."""
    best = max(team, key=lambda c: (lum(c) > .06) * (1 + max(_rgb(c)) - min(_rgb(c))))      # the liveliest one that isn't too dark
    return best if lum(best) > .12 else mix(best, '#ffffff', .35)


def accent(team):
    """A second color that shows on the team's own background."""
    return max((team[2], team[1], '#ffffff', '#0b1a2e'), key=lambda c: (contrast(c, team[0]) >= 1.8, c == team[2], c == team[1], contrast(c, team[0])))


def text_on(team):
    """The team's own color for words on its background, when it reads well there; else white or navy."""
    return next((c for c in (team[2], team[1]) if contrast(c, team[0]) >= 4), max('#ffffff', '#0b1a2e', key=lambda c: contrast(c, team[0])))


def fit(names, width, top):
    return min(top, int(width / (.47 * max(len(n) for n in names))))


def svg(inner):
    return f'<svg class="bg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">{inner}</svg>'


def brand(d, style):
    return f'<div class="brand" style="{style}"><img src="{d["root"]}/brand/icon-180.png"><span>ALPHA<i>POINT</i> SPORTS</span></div>'


def night(d, r):
    """Stadium lights over a full house."""
    a, b = map(bright, d['teams'])
    beam = ''.join(f'<polygon points="{x},{70} {x + s * 330},{470} {x + s * 640},{470}" fill="url(#bm{i})"/>' for i, (x, s) in enumerate(((120, 1), (1080, -1))))
    lamps = ''
    for x, s in ((120, 1), (1080, -1)):
        lamps += f'<rect x="{x - 5}" y="60" width="10" height="330" fill="#1b2a42"/>'
        lamps += ''.join(f'<circle cx="{x - 52 + 26 * i}" cy="{34 + 24 * j}" r="9.5" fill="#fff"/><circle cx="{x - 52 + 26 * i}" cy="{34 + 24 * j}" r="19" fill="#dcebff" opacity=".22"/>' for i in range(5) for j in range(3))
    crowd = ''.join(f'<circle cx="{r.uniform(0, W):.0f}" cy="{(y := r.uniform(352, 462)):.0f}" r="{r.uniform(2.5, 5):.1f}" fill="{(a if x < .5 else b) if r.random() < .55 else "#cfd9e8"}" opacity="{r.uniform(.25, .85):.2f}"/>'
                    for x in (r.random() for _ in range(950)))
    turf = ''.join(f'<polygon points="{600 + (i - 6) * 118},{462} {600 + (i - 5) * 118},{462} {600 + (i - 5) * 210},{H} {600 + (i - 6) * 210},{H}" fill="{"#1c7a3e" if i % 2 else "#18692f"}"/>' for i in range(12))
    s = fit(d['names'], 500, 128)
    bg = svg(f'''<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#050b18"/><stop offset="1" stop-color="#1a2f55"/></linearGradient>
<linearGradient id="bm0" x1="0" y1="0" x2=".7" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="{a}" stop-opacity="0"/></linearGradient>
<linearGradient id="bm1" x1="1" y1="0" x2=".3" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="{b}" stop-opacity="0"/></linearGradient></defs>
<rect width="{W}" height="{H}" fill="url(#sky)"/>{crowd}{turf}<rect y="456" width="{W}" height="8" fill="#e8eef7"/>{beam}{lamps}''')
    glow = lambda c: f'color:{mix(c, "#ffffff", .7)};text-shadow:0 0 6px {c},0 0 26px {c},0 0 60px {c},0 4px 14px #000'
    n = d['names']
    return (bg + f'<div class="x" style="left:0;width:570px;text-align:center;top:{236 - s // 3}px;font-size:{s}px;{glow(a)}">{n[0]}</div>'
            f'<div class="x" style="right:0;width:570px;text-align:center;top:{236 - s // 3}px;font-size:{s}px;{glow(b)}">{n[1]}</div>'
            f'<div class="x" style="left:0;width:1200px;text-align:center;top:212px;font-size:46px;color:#dce7f7">{d["at"]}</div>'
            f'<div class="x lab" style="left:0;width:1200px;text-align:center;top:66px">{d["label"]}</div>'
            f'<div class="x day" style="left:0;width:1200px;text-align:center;top:496px;text-shadow:0 2px 8px #0008">{d["day"]}</div>' + brand(d, 'left:0;right:0;justify-content:center;bottom:22px;text-shadow:0 2px 8px #0008'))


def snow(d, r):
    """Christmas: both teams in falling snow."""
    (a, b), (ia, ib) = [t[0] for t in d['teams']], [text_on(t) for t in d['teams']]
    flake = lambda x, y, s, o: (f'<g transform="translate({x:.0f} {y:.0f}) rotate({r.uniform(0, 60):.0f}) scale({s:.2f})" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity="{o:.2f}">'
                                + ''.join(f'<g transform="rotate({60 * k})"><path d="M0 0V-24M0 -14L-7 -21M0 -14L7 -21" fill="none"/></g>' for k in range(6)) + '</g>')
    dots = ''.join(f'<circle cx="{r.uniform(0, W):.0f}" cy="{r.uniform(0, 560):.0f}" r="{r.uniform(1.5, 5):.1f}" fill="#fff" opacity="{r.uniform(.35, .95):.2f}"/>' for _ in range(230))
    big = ''.join(flake(r.uniform(20, 1180), r.uniform(20, 440), r.uniform(.6, 1.7), r.uniform(.25, .6)) for _ in range(20))
    drift = '<path d="M0 520C170 470 300 505 470 512S800 455 960 490S1130 520 1200 484V630H0Z" fill="#dfe9f5"/><path d="M0 556C220 512 420 560 640 540S1010 520 1200 552V630H0Z" fill="#fff"/>'
    s, n = fit(d['names'], 620, 158), d['names']
    bg = svg(f'''<defs><radialGradient id="g" cx=".5" cy=".3" r=".9"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset="1" stop-color="#000" stop-opacity=".25"/></radialGradient></defs>
<rect width="{W}" height="{H}" fill="{a}"/><path d="M{W} 0V{H}H0V470C330 430 420 170 760 130S1060 60 1100 0Z" fill="{b}"/><path d="M0 470C330 430 420 170 760 130S1060 60 1100 0" fill="none" stroke="#fff" stroke-width="7"/>
<rect width="{W}" height="{H}" fill="url(#g)"/>{big}{dots}{drift}''')
    return (bg + f'<div class="x" style="left:58px;top:86px;font-size:{s}px;color:{ia};text-shadow:0 5px 0 #0003">{n[0]}</div>'
            f'<div class="x" style="right:58px;top:{318 - (s - 100) // 4}px;font-size:{s}px;color:{ib};text-shadow:0 5px 0 #0003">{n[1]}</div>'
            f'<div class="x lab" style="left:60px;top:36px;color:{ia}">{d["label"]}</div>'
            f'<div class="x day" style="left:60px;bottom:26px;color:#0b1a2e">{d["day"]}</div>' + brand(d, 'right:58px;bottom:24px;color:#0b1a2e').replace('<i>', '<i style="color:#1d6ff2">'))


def field(d, r):
    """The names painted on the grass, seen from the stands."""
    (a, b), (ia, ib) = [t[0] for t in d['teams']], [text_on(t) for t in d['teams']]
    n = d['names']
    ia, ib = ('#ffffff' if lum(i) < .1 and contrast('#ffffff', g) >= 2.5 else i for g, i in ((a, ia), (b, ib)))      # dark words vanish on grass
    s = fit(n, 780, 156)
    stripes = ''.join(f'<rect x="{i * 100}" width="100" height="760" fill="{"#23813f" if i % 2 else "#1d7237"}"/>' for i in range(14))
    lines = ''.join(f'<rect x="{i * 100 - 2}" width="4" height="760" fill="#fff" opacity=".8"/>' for i in range(1, 14))
    hashes = ''.join(f'<rect x="{x}" y="{y}" width="3" height="16" fill="#fff" opacity=".7"/>' for x in range(20, 1400, 20) for y in (4, 372, 740))
    paint = lambda name, bg, ink, top: (f'<div style="position:absolute;left:0;width:1400px;top:{top}px;text-align:center;font-size:{s}px;line-height:1;letter-spacing:2px;color:{ink};'
                                       f'-webkit-text-stroke:22px {bg};paint-order:stroke fill">{name}</div>')
    return (f'<div style="position:absolute;inset:0;background:linear-gradient(#0a1530,#25477f 34%,#8fb4e0 36%)"></div>'
            f'<div style="position:absolute;left:-100px;top:112px;width:1400px;height:760px;transform-origin:50% 0;transform:perspective(900px) rotateX(32deg);overflow:hidden">'
            f'<svg width="1400" height="760" style="position:absolute">{stripes}{lines}{hashes}<rect width="1400" height="10" fill="#fff"/></svg>{paint(n[0], a, ia, 40)}{paint(n[1], b, ib, 216)}</div>'
            f'<div style="position:absolute;inset:auto 0 0 0;height:104px;background:linear-gradient(#0b1a2e00,#0b1a2ee6 45%)"></div>'
            f'<div class="x lab" style="left:48px;top:40px">{d["label"]}</div><div class="x day" style="right:48px;top:34px">{d["day"]}</div>' + brand(d, 'left:0;right:0;justify-content:center;bottom:18px'))


def clash(d, r):
    """Two colors meeting on a jagged diagonal."""
    (a, b), (ia, ib) = [t[0] for t in d['teams']], [text_on(t) for t in d['teams']]
    ea, eb = map(accent, d['teams'])
    pts, k = [], 11
    for i in range(k + 1):
        y = H * i / k
        pts.append((760 - 320 * i / k + (30 if i % 2 else -30) * r.uniform(.6, 1.5), y))
    edge = ' '.join(f'{x:.0f},{y:.0f}' for x, y in pts)
    off = lambda n: ' '.join(f'{x + n:.0f},{y:.0f}' for x, y in pts)
    rays = lambda cx, cy, c: ''.join(f'<path d="M{cx} {cy}L{cx + 1500 * __import__("math").cos(t):.0f} {cy + 1500 * __import__("math").sin(t):.0f}L{cx + 1500 * __import__("math").cos(t + .09):.0f} {cy + 1500 * __import__("math").sin(t + .09):.0f}Z" fill="{c}" opacity=".13"/>'
                                     for t in [i * .2 for i in range(32)])
    n, ab = d['names'], d['abbr']
    s = fit(n, 560, 150)
    ghost = lambda x, y, t, c, anchor: f'<text x="{x}" y="{y}" font-family="Barlow Condensed" font-weight="800" font-size="460" fill="{c}" opacity=".12" text-anchor="{anchor}">{t}</text>'
    bg = svg(f'''<defs><clipPath id="r"><polygon points="{edge} {W},{H} {W},0"/></clipPath></defs><rect width="{W}" height="{H}" fill="{a}"/>{rays(600, 315, ia)}{ghost(-20, 360, ab[0], ia, "start")}
<g clip-path="url(#r)"><rect width="{W}" height="{H}" fill="{b}"/>{rays(600, 315, ib)}{ghost(W + 10, 620, ab[1], ib, "end")}</g>
<polyline points="{off(-13)}" fill="none" stroke="{ea}" stroke-width="7"/><polyline points="{edge}" fill="none" stroke="#fff" stroke-width="15" stroke-linejoin="miter"/><polyline points="{off(13)}" fill="none" stroke="{eb}" stroke-width="7"/>''')
    return (bg + f'<div class="x" style="left:52px;top:118px;font-size:{s}px;color:{ia};transform:skewX(-9deg);text-shadow:6px 6px 0 #0004">{n[0]}</div>'
            f'<div class="x" style="right:52px;bottom:128px;font-size:{s}px;color:{ib};transform:skewX(-9deg);text-shadow:6px 6px 0 #0004">{n[1]}</div>'
            f'<div class="x lab" style="left:52px;top:44px;color:{ia}">{d["label"]}</div><div class="x day" style="right:52px;bottom:48px;color:{ib}">{d["day"]}</div>'
            + brand(d, f'left:52px;bottom:44px;color:{ia}').replace('<i>', '<i style="color:inherit">'))


def retro(d, r):
    """Seventies stripes sweeping between the two teams."""
    ta, tb = d['teams']
    cream, ink = '#f5ecd9', '#14213a'
    lines = [c if contrast(c, cream) > 1.35 else mix(c, '#000000', .3) for c in (ta[0], accent(ta) if accent(ta) != '#ffffff' else mix(ta[0], '#ffffff', .4), tb[0], accent(tb) if accent(tb) != '#ffffff' else mix(tb[0], '#ffffff', .4))]
    arcs = ''.join(f'<path d="M-40 {452 + i * 34}H{560 + i * 0}C{820 + i * 14} {452 + i * 34} {800 + i * 26} {-40} {1010 + i * 34} -40" fill="none" stroke="{c}" stroke-width="35"/>' for i, c in enumerate(lines))
    n = d['names']
    s = fit(n, 640, 176)
    pop = lambda t: (t[0] if contrast(t[0], cream) > 2.5 else mix(t[0], '#000000', .45))
    grain = ''.join(f'<circle cx="{r.uniform(0, W):.0f}" cy="{r.uniform(0, H):.0f}" r="1.2" fill="#6b5836" opacity=".22"/>' for _ in range(900))
    return (svg(f'<rect width="{W}" height="{H}" fill="{cream}"/>{arcs}{grain}')
            + f'<div class="x" style="left:52px;top:{92}px;font-size:{s}px;color:{pop(ta)}">{n[0]}</div><div class="x" style="left:52px;top:{92 + int(s * .95)}px;font-size:{s}px;color:{pop(tb)}">{n[1]}</div>'
            f'<div class="x lab" style="left:56px;top:38px;color:{ink}">{d["label"]}</div>'
            f'<div class="x" style="right:50px;bottom:112px;text-align:right;color:{ink};font-size:46px;line-height:1.08;font-weight:700">{d["day"].replace(", ", "<br>", 1)}</div>'.replace('bottom:112px', 'bottom:88px')
            + brand(d, f'right:50px;bottom:24px;color:{ink}').replace('<i>', '<i style="color:#1d6ff2">'))


SCENES = {'night': night, 'snow': snow, 'field': field, 'clash': clash, 'retro': retro}


def scene_for(names, kick):
    if (kick.month, kick.day) in ((12, 24), (12, 25)):
        return 'snow'
    if kick.hour >= 19:
        return 'night'
    return random.Random('|'.join(names) + str(kick.year)).choice(['field', 'clash', 'retro'])


def page(names, abbr, teams, neutral, label, kick, root, scene=None):
    """The picture as an HTML page. teams: ((background, text, ring color), ...) away then home; root: file:// address of the code folder."""
    scene = scene or scene_for(names, kick)
    d = {'names': [html.escape(n) for n in names], 'abbr': [html.escape(a) for a in abbr], 'teams': teams, 'at': 'VS' if neutral else 'AT', 'label': html.escape(label), 'root': root,
         'day': f'{kick:%A, %b} {kick.day}, {kick.strftime("%I:%M %p").lstrip("0")} ET'}
    faces = ''.join(f'@font-face{{font-family:"Barlow Condensed";font-weight:{w};src:url({root}/brand/fonts/BarlowCondensed-{w}.woff2)}}' for w in (700, 800))
    return f'<!doctype html><meta charset="utf-8"><style>{faces}{BASE}</style><body>{SCENES[scene](d, random.Random("|".join(names)))}'
