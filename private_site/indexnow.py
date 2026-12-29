"""
Tell Bing (and DuckDuckGo, Yahoo and others that use the same service) about new pages right after a deploy (Dylan,
2026-12-28). IndexNow is free, needs no account, and Google does not use it. Sends page addresses only, nothing else.
  python3 indexnow.py public/sitemap.xml /tmp/old_sitemap.xml      new addresses only; the main pages too, once a day
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone

HOST = 'alphapointsports.com'


def urls(path):
    try:
        with open(path, encoding='utf-8') as f:
            return re.findall(r'<loc>(.*?)</loc>', f.read())
    except OSError:
        return []


def to_send(new, old, hour):
    if not old:                       # could not read the live list: say nothing rather than everything, every hour
        return []
    fresh = [u for u in new if u not in set(old)]
    main = [u for u in new if not re.search(r'-\d{4}(-\d\d-\d\d)?\.html$', u)] if hour == 13 else []
    return list(dict.fromkeys(fresh + main))


def main():
    new, old = urls(sys.argv[1]), urls(sys.argv[2])
    key = next((f[:-4] for f in os.listdir(os.path.dirname(sys.argv[1])) if re.fullmatch(r'[0-9a-f]{32}\.txt', f)), '')
    send = to_send(new, old, datetime.now(timezone.utc).hour)
    if not key or not send:
        return print(f'IndexNow: nothing new ({len(new)} pages)')
    body = json.dumps({'host': HOST, 'key': key, 'keyLocation': f'https://{HOST}/{key}.txt', 'urlList': send}).encode()
    req = urllib.request.Request('https://api.indexnow.org/indexnow', body, {'Content-Type': 'application/json; charset=utf-8'})
    with urllib.request.urlopen(req, timeout=20) as r:
        print(f'IndexNow: told {len(send)} addresses, answer {r.status}')


if __name__ == '__main__':
    main()
