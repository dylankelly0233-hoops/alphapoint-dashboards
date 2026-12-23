"""
call_saver.py: fewer calls to CollegeFootballData / CollegeBasketballData (one key, one shared monthly limit).

Dylan, 2026-12-23: the month's 30,000 calls ran out on Dec 23 and he wants to go back to the smaller plan later. Two savings:
  1. the same question is never asked twice in one run of a script;
  2. updates that follow each other (a publish right after the hourly one) share the slate downloads: anything asked with
     reuse_min is kept on disk and used again while it is younger than that. Under 60, so every hourly update is still live.
Only good, non-empty answers are kept. The files are named {cbbv,cfbv}_reuse_*.csv so the build's existing cache carries them.
"""
import glob
import hashlib
import json
import os
import time

REUSE_MIN = 30
_RUN = {}
CALLS = []          # endpoints really asked in this run


def _key(base, endpoint, params):
    return hashlib.md5(json.dumps([base, endpoint, params or {}], sort_keys=True, default=str).encode()).hexdigest()[:16]


def get(prefix, base, endpoint, params, ask, reuse_min=0):
    """ask() -> the parsed answer (may raise). Returns a fresh copy each time, so callers can change it."""
    k = _key(base, endpoint, params)
    if k in _RUN:
        return json.loads(_RUN[k])
    path = f'{prefix}_reuse_{k}.csv'
    if reuse_min:
        try:
            if 0 <= time.time() - os.path.getmtime(path) < reuse_min * 60:
                with open(path, encoding='utf-8') as f:
                    text = f.read()
                out = json.loads(text)
                _RUN[k] = text
                return out
        except (OSError, ValueError):
            pass
    CALLS.append(endpoint)
    out = ask()
    if out:
        _RUN[k] = json.dumps(out)
        if reuse_min:
            try:
                for old in glob.glob(f'{prefix}_reuse_*.csv'):
                    if time.time() - os.path.getmtime(old) > 6 * 3600:
                        os.remove(old)
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(_RUN[k])
            except OSError:
                pass
    return out
