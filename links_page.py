"""
links.html: one page with every AlphaPoint link, for the "link in bio" on TikTok, YouTube, Facebook and X (Dylan, 2026-12-28).
Short address: alphapointsports.com/links (private_site/worker.js). A light page of its own, not theme.render_page, because
people open it on a phone from inside another app. The picture is the one on the YouTube and Facebook headers.
Clicks are counted in Umami as links-<name>.

    python links_page.py out.html     # a local copy to look at (save it in this folder, next to brand/)
"""
import sys

import dashboard_theme as theme

YOUTUBE_HANDLE = 'AlphaPointHQ'
FACEBOOK_URL = 'https://www.facebook.com/share/199SM7YAws/'      # the Page's share link (Dylan, 2026-12-28); empty hides the row
PERSONAL_X = 'AlphaPointDylan'

# Brand marks from Simple Icons (CC0), 24-unit grid
ICONS = {
    'x': 'M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z',
    'tiktok': 'M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z',
    'youtube': 'M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z',
    'facebook': 'M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z',
}

CSS = """
* { box-sizing: border-box; }
body { margin: 0; background: #0b1a2e; color: #fff; font: 400 16px/1.45 Barlow, system-ui, sans-serif; -webkit-text-size-adjust: 100%; }
.hero { height: clamp(190px, 30vh, 300px); background: url(brand/links-hero.jpg) 62% 42% / cover no-repeat; }
main { width: min(480px, 100%); margin: 0 auto; padding: 0 20px 36px; }
.logo-mk { display: block; width: 84px; height: 84px; margin-top: -42px; position: relative; }
h1 { margin: 16px 0 0; font: 700 38px/1 "Barlow Condensed", Barlow, sans-serif; }
.tag { margin: 6px 0 24px; font-size: 18px; color: #c5d0de; }
a { color: inherit; }
.site { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 15px 18px; border-radius: 6px;
        background: #1a5fd0; text-decoration: none; }
.site b { display: block; font-size: 19px; line-height: 1.25; font-weight: 700; }
.site span { color: #e3ecfb; }
ul { list-style: none; margin: 14px 0 0; padding: 0; }
li a { display: flex; align-items: center; gap: 16px; min-height: 64px; padding: 8px 4px; border-bottom: 1px solid #263a55;
       text-decoration: none; }
li svg { flex: none; width: 24px; height: 24px; fill: #fff; }
li b { font-weight: 600; font-size: 18px; }
li span { margin-left: auto; color: #b3c0d1; }
.arr { flex: none; width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
h2 { margin: 26px 0 0; font-size: 16px; font-weight: 600; color: #c5d0de; }
h2 + ul { margin-top: 0; }
@media (hover: hover) { .site:hover { background: #2a6fe0; } li a:hover { background: #122642; } }
a:focus-visible { outline: 3px solid #8db8ff; outline-offset: 2px; }
.small a { white-space: nowrap; }
.small { margin: 28px 0 0; font-size: 14px; color: #b3c0d1; }
"""

ARROW = '<svg class="arr" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'


def row(icon, name, handle, url, event):
    return (f'<li><a href="{theme.esc(url)}" rel="me noopener" data-umami-event="links-{event}">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[icon]}"/></svg><b>{name}</b><span>{theme.esc(handle)}</span></a></li>')


def render():
    tk, x = theme.TIKTOK_HANDLE, theme.X_HANDLE
    follow = (row('tiktok', 'TikTok', f'@{tk}', f'https://www.tiktok.com/@{tk}', 'tiktok')
              + row('youtube', 'YouTube', f'@{YOUTUBE_HANDLE}', f'https://www.youtube.com/@{YOUTUBE_HANDLE}', 'youtube')
              + row('x', 'X', f'@{x}', f'https://x.com/{x}', 'x')
              + (row('facebook', 'Facebook', 'AlphaPoint Sports', FACEBOOK_URL, 'facebook') if FACEBOOK_URL else ''))
    own = row('x', 'Dylan', f'@{PERSONAL_X}', f'https://x.com/{PERSONAL_X}', 'dylan-x')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AlphaPoint Sports: all our links</title>
{theme.FONTS}
<style>{CSS}</style>
</head>
<body>
<div class="hero"></div>
<main>
{theme.LOGO_SVG}
<h1>AlphaPoint Sports</h1>
<p class="tag">Sharper research, every game.</p>
<a class="site" href="index.html" data-umami-event="links-site"><div><b>See today’s games</b><span>alphapointsports.com</span></div>{ARROW}</a>
<ul>{follow}</ul>
<h2>From the founder</h2>
<ul>{own}</ul>
<p class="small">Research, not picks. 21+. Gambling problem? Call or text <a href="tel:18004262537">1-800-GAMBLER</a>. <a href="legal.html">Disclaimer</a></p>
</main>
</body>
</html>"""


if __name__ == '__main__':
    with open(sys.argv[1], 'w', encoding='utf-8') as f:
        f.write(render())
