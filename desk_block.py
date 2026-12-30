"""
desk_block.py
One private block for the login-gated Top Plays page (top_plays.page). desk.enc is written on Dylan's computer already
rendered, compressed and encrypted (AES-256, the TOP_PLAYS_KEY secret), because this repo is public. It is shown nowhere
else: never on the public site, the data branch or in build logs. Standard library only.
"""
import os
import zlib

import top_plays as tp

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk.enc')


def encode(text):
    return tp._crypt(zlib.compress(text.encode('utf-8'), 9)).decode('ascii').strip() + '\n'


def block():
    """The block's HTML; empty when the file is missing or can't be read, so Top Plays always gets its page."""
    try:
        if not os.path.exists(PATH):
            return ''
        with open(PATH, encoding='ascii') as f:
            return zlib.decompress(tp._crypt(f.read().strip().encode() + b'\n', True)).decode('utf-8')
    except Exception as e:
        print(f'Desk block skipped: {type(e).__name__}')
        return ''
