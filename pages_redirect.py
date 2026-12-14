"""
The old GitHub Pages address forwards to the site on Cloudflare (Dylan, 2026-12-13: free accounts for everyone).

GitHub Pages can't check a login, so while it served the full pages anyone could skip signing up. Since 2026-12-13
build.yml publishes only this: one small page per real page that sends the reader to the same page on Cloudflare
(keeping ?query and #part), plus a 404 page that does the same for any other path, so old bookmarks and shared
links keep working. No data, no dashboards.

    python pages_redirect.py site /tmp/redirect
"""
import os
import sys

from build_site import LIVE_SITE

BASE = '/alphapoint-dashboards/'     # the GitHub Pages project path every old link starts with

STUB = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="robots" content="noindex">
<link rel="canonical" href="{url}">
<meta http-equiv="refresh" content="0; url={url}">
<title>AlphaPoint Sports has moved</title>
<script>location.replace({js} + location.search + location.hash);</script>
</head><body style="font-family:system-ui,sans-serif;padding:40px">
<p>AlphaPoint Sports has moved to <a href="{url}">{site}</a>.</p>
</body></html>
"""

# any other path: same path on the new site
NOT_FOUND = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="robots" content="noindex">
<title>AlphaPoint Sports has moved</title>
<script>
var p = location.pathname, b = {base};
if (p.indexOf(b) === 0) p = p.slice(b.length); else p = p.replace(/^\\//, '');
location.replace({site} + p + location.search + location.hash);
</script>
</head><body style="font-family:system-ui,sans-serif;padding:40px">
<p>AlphaPoint Sports has moved to <a href="{url}">{url}</a>.</p>
</body></html>
"""


def js(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def build(src, out):
    os.makedirs(out, exist_ok=True)
    n = 0
    for root, _, files in os.walk(src):
        for name in files:
            if not name.endswith('.html') or name == '404.html':
                continue
            rel = os.path.relpath(os.path.join(root, name), src).replace(os.sep, '/')
            if rel.startswith('_') or '/_' in rel:      # never mirror private folders
                continue
            url = LIVE_SITE + ('' if rel == 'index.html' else rel)
            dest = os.path.join(out, *rel.split('/'))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(STUB.format(url=url, js=js(url), site=LIVE_SITE))
            n += 1
    if not os.path.exists(os.path.join(out, 'index.html')):
        with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
            f.write(STUB.format(url=LIVE_SITE, js=js(LIVE_SITE), site=LIVE_SITE))
        n += 1
    with open(os.path.join(out, '404.html'), 'w', encoding='utf-8') as f:
        f.write(NOT_FOUND.format(base=js(BASE), site=js(LIVE_SITE), url=LIVE_SITE))
    with open(os.path.join(out, 'robots.txt'), 'w', encoding='utf-8') as f:
        f.write('User-agent: *\nAllow: /\n')
    print(f'Forwarding pages written: {n} (+404)')


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
