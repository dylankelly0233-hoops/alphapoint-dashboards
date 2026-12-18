"""Tests for the free copy's paid-text check. Run: python test_free_copy.py"""
import contextlib
import io
import os
import tempfile

import free_copy

NOTE = 'Offensive coordinator Sam Example left for State, and the head coach will call plays.'
HOME = ('<div class="stratgrid"><div id="strat-x"><h3>Example Strategy</h3></div></div>'
        '<article class="card game"><div class="gra"><b>Research Assistant</b>A different read that stays for members only.</div></article>')


def made(cfb):
    """The free files kept when cfb.html has this body."""
    with tempfile.TemporaryDirectory() as t:
        src, dst = os.path.join(t, 'src'), os.path.join(t, 'dst')
        os.makedirs(src)
        for f, s in (('index.html', HOME), ('cfb.html', cfb)):
            with open(os.path.join(src, f), 'w', encoding='utf-8') as fh:
                fh.write(s)
        with contextlib.redirect_stdout(io.StringIO()):
            free_copy.copy_site(src, dst)
        out = {}
        for f in os.listdir(dst):
            with open(os.path.join(dst, f), encoding='utf-8') as fh:
                out[f] = fh.read()
        return out


GRA = f'<div class="gra"><b class="grh">Research Assistant</b>{NOTE}</div>'
ROW = '<div class="lmove bowlnews"><span class="k">Bowl news</span>{}</div>'
ITEM = f'<div><b>UConn:</b> {NOTE} <a href="https://example.com">source</a></div>'

# the note is in the free Bowl news row too: the page stays, its assistant box is cut
page = made(GRA + ROW.format(ITEM))
assert 'cfb.html' in page and 'class="gra"' not in page['cfb.html']
# the same note anywhere else is still a leak: the page is left out
assert 'cfb.html' not in made(GRA + f'<p>{NOTE}</p>')
# an empty Bowl news row does not excuse what comes after it
assert 'cfb.html' not in made(GRA + ROW.format('No news found.') + f'<div><div><b>x</b> {NOTE}</div></div>')
assert 'cfb.html' not in made(GRA + ROW.format('<div><b>UConn:</b> Other news.</div>') + f'<div><b>x</b> {NOTE}</div>')
print('free copy tests: 4 passed')
