// Unit test of worker.js and the free copy, with made-up values: no server, no real invite codes.
// Needs public/ (a build of the site) with public/_free (free_copy.py). Run: node test.mjs
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { health } from './health.js';
import worker from './worker.js';

const CODE = 'fake-code-for-this-test';
const base = {
  SESSION_KEY: 'x'.repeat(40),
  INVITES: JSON.stringify({ [createHash('sha256').update(CODE).digest('hex')]: 'Test' }),
  ASSETS: {
    fetch: async (r) => {
      const f = new URL('./public' + decodeURIComponent(new URL(r.url).pathname), import.meta.url);
      if (!existsSync(f) || statSync(f).isDirectory()) return new Response('not found', { status: 404 });
      return new Response(readFileSync(f), { headers: { 'Content-Type': f.pathname.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream' } });
    },
  },
};
const env = (ACCESS) => ({ ...base, ACCESS });
const call = (path, e, Cookie, opts = {}) => worker.fetch(new Request('https://test.example' + path, { ...opts, headers: Cookie ? { Cookie } : {} }), e);
const login = (code, e, next = '/') => call('/login', e, null, { method: 'POST', body: new URLSearchParams({ code, next }) });
let bad = 0;
const check = (name, ok) => { console.log(ok ? 'ok  ' : 'FAIL', name); bad += !ok; };
const FULL = '>Our pricing<';      // a members-only row (the Research Assistant is free on featured games)
const PAGES = ['/', '/nfl.html', '/cfb.html', '/cbb.html', '/nba.html', '/nhl.html', '/legal.html', '/nfl_teams.json', '/nfl_mu.html'];

const signed = await login(CODE, env(), '/nfl.html');
check('right code returns to the page', signed.status === 303 && signed.headers.get('location') === '/nfl.html');
check('never redirects to another site', (await login(CODE, env(), '//example.com')).headers.get('location') === '/');
const member = signed.headers.get('set-cookie').split(';')[0];

for (const m of [undefined, 'test', 'Paid', 'oops']) {
  for (const p of [...PAGES, '/_free/nfl.html', '/preview-free', '/nope']) if ((await call(p, env(m))).status !== 401) check(`${m}: locked ${p}`, false);
  check(`ACCESS=${m}: visitors locked out, members get the full site`, (await (await call('/nfl.html', env(m), member)).text()).includes(FULL));
}
check('locked when not set up, even if open', (await call('/nfl.html', { ASSETS: base.ASSETS, ACCESS: 'open' })).status === 503);
const wrong = await login('nope', env('paid'));
check('wrong code gets no session', wrong.status === 403 && !wrong.headers.get('set-cookie'));

check('open: visitors get the full site', (await (await call('/nfl.html', env('open'))).text()).includes(FULL));

for (const p of PAGES) {
  const r = await call(p, env('paid'));
  const t = await r.text();
  check(`paid: visitor gets the free ${p}`, r.status === 200 && !t.includes(FULL) && !t.includes('class="card strat"') && !t.includes('This is the free version'));
}
check('paid: visitor sees the members-only box', (await (await call('/nfl.html', env('paid'))).text()).includes('members only'));
check('paid: member gets the full site', (await (await call('/nfl.html', env('paid'), member)).text()).includes(FULL));
check('paid: sign-in page opens', (await call('/login', env('paid'))).status === 401);
for (const p of ['/..%2fnfl.html', '/%2e%2e%2fnfl.html', '/x/..%2f..%2fnfl.html', '/..%5cnfl.html', '//nfl.html', '/preview-free', '/nope.json']) {
  const r = await call(p, env('paid'));
  check(`paid: no way around with ${p}`, !(await r.text()).includes(FULL) && r.status !== 303);
}
check('paid: a made-up preview cookie does nothing', !(await (await call('/nfl.html', env('paid'), '__Host-preview=full')).text()).includes(FULL));
const gone = { ...env('paid'), ASSETS: { fetch: (r) => (new URL(r.url).pathname.startsWith('/_free') ? new Response('', { status: 404 }) : base.ASSETS.fetch(r)) } };
check('paid: no free copy means sign-in, never the full site', (await call('/nfl.html', gone)).status === 401);
check('removed member is a visitor', !(await (await call('/nfl.html', { ...env('paid'), INVITES: '{}' }, member)).text()).includes(FULL));

const pv = await call('/preview-free', env(), member);
const both = `${member}; ${pv.headers.get('set-cookie').split(';')[0]}`;
const shown = await (await call('/nfl.html', env(), both)).text();
check('preview shows the free copy with a way back', pv.status === 303 && !shown.includes(FULL) && shown.includes('/preview-full'));
check('preview off', (await call('/preview-full', env(), both)).headers.get('set-cookie').includes('Max-Age=0'));
const at = (t) => Date.parse(t);       // -05:00 = Eastern in December, -04:00 in July
const hc = async (built, now, ok = true) => (await health({ ASSETS: { fetch: async () => (built ? Response.json({ built: at(built) / 1000, ok }) : new Response('', { status: 404 })) } }, 'https://test.example', at(now))).status;
check('health: fresh', await hc('2026-12-07T10:20-05:00', '2026-12-07T11:30-05:00') === 200);
check('health: one missed update', await hc('2026-12-07T10:20-05:00', '2026-12-07T12:05-05:00') === 503);
check('health: quiet overnight', await hc('2026-12-07T00:20-05:00', '2026-12-07T07:30-05:00') === 200);
check('health: first update of the day missed', await hc('2026-12-07T00:20-05:00', '2026-12-07T08:00-05:00') === 503);
check('health: late evening counts', await hc('2026-12-06T22:20-05:00', '2026-12-07T00:30-05:00') === 503);
check('health: summer time', await hc('2026-07-07T00:20-04:00', '2026-07-07T07:30-04:00') === 200 && await hc('2026-07-07T00:20-04:00', '2026-07-07T08:00-04:00') === 503);
check('health: page check failed', await hc('2026-12-07T10:20-05:00', '2026-12-07T10:30-05:00', false) === 503);
check('health: no file', await hc(null, '2026-12-07T10:30-05:00') === 503);
check('health: no sign-in needed, shows nothing else', /^(OK|PROBLEM): [^<]*$/.test(await (await call('/health', env())).text()));
console.log(bad ? `${bad} FAILED` : 'all passed');
process.exitCode = bad ? 1 : 0;
