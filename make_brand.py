"""
make_brand.py
AlphaPoint Sports — draws the site's icons into brand/ (link-preview pictures: make_cards.py) (Dylan, 2026-11-23: cosmetic pass).

  brand/favicon-32.png   browser-tab icon (favicon-48.png for sharper screens)
  brand/icon-180.png     phone home-screen icon (apple-touch-icon)
  brand/icon-512.png     large icon

Run locally when the branding changes (not in the GitHub build); commit brand/.
build_site.py copies brand/ into the site and points every page's <head> at these files.
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'brand')
NAVY, WHITE = '#0b1a2e', '#ffffff'

DOT = '#4b8dff'      # the logo's blue point (lighter blue reads better on navy)


def icon(size):
    """Logo B, "Peak point" (Dylan, 2026-12-14): navy rounded square, a white peak shaped like an A, a blue point on top.
    Drawn on a 160-unit grid, the same as brand/logo.svg."""
    s = size * 4                                   # draw large, shrink for smooth edges
    k = s / 160
    im = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([4 * k, 4 * k, 156 * k, 156 * k], radius=32 * k, fill=NAVY)
    w = (22 if size <= 48 else 20) * k              # a touch bolder at tab-icon size
    pts = [(40 * k, 124 * k), (80 * k, 58 * k), (120 * k, 124 * k)]
    d.line(pts, fill=WHITE, width=round(w), joint='curve')
    for x, y in pts:                               # round caps
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=WHITE)
    r = (16 if size <= 48 else 14) * k
    d.ellipse([80 * k - r, 34 * k - r, 80 * k + r, 34 * k + r], fill=DOT)
    return im.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    icon(32).save(os.path.join(OUT, 'favicon-32.png'))
    icon(180).convert('RGB').save(os.path.join(OUT, 'icon-180.png'))   # iOS fills transparency with black
    icon(512).save(os.path.join(OUT, 'icon-512.png'))
    icon(48).save(os.path.join(OUT, 'favicon-48.png'))
    print('brand/ written:', sorted(os.listdir(OUT)))


if __name__ == '__main__':
    main()
