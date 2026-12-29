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
// Whop, with a fake Whop answering
let down = false, owns = {};
const asked = [];
globalThis.fetch = async (u, o = {}) => {
  u = new URL(u);
  asked.push(u.host);
  if (down) throw new Error('down');
  if (u.pathname === '/oauth/token') return JSON.parse(o.body).code === 'good' && JSON.parse(o.body).code_verifier ? Response.json({ access_token: 'tok' }) : new Response('', { status: 400 });
  if (u.pathname === '/oauth/userinfo') return Response.json({ sub: 'user_abc', email: 'a~b<i>@x.example' });
  return Response.json({ has_access: !!owns[u.pathname.split('/').pop()] });
};
const wenv = (ACCESS, WHOP_LIVE) => ({ ...env(ACCESS), WHOP_LIVE, WHOP_APP: 'app_1', WHOP_FREE: 'prod_free', WHOP_PAID: 'prod_paid', WHOP_JOIN: 'https://whop.com/checkout/plan_1', WHOP_API_KEY: 'fake' });
const jar = (r) => r.headers.getSetCookie().filter((c) => !c.includes('Max-Age=0')).map((c) => c.split(';')[0]).join('; ');
async function whopIn(e, extra = '', code = 'good', state) {
  const s = await call('/whop/start?next=/nfl.html', e, extra);
  const flow = jar(s);
  return call(`/whop/callback?code=${code}&state=${state || new URL(s.headers.get('location')).searchParams.get('state')}`, e, `${flow}; ${extra}`);
}
const text = async (p, e, c) => (await call(p, e, c)).text();
const live = wenv('account', 'yes');
for (const e of [live, wenv('paid', 'yes')]) {
  check(`${e.ACCESS}: visitor gets the home page, free copy`, (await call('/', e)).status === 200 && !(await text('/', e)).includes('class="card strat"'));
  for (const p of ['/_free/nfl.html', '/brand/../nfl.html', '/brand/..%2fnfl.html', '/index.html/', '/preview-account', '/nope']) {
    const r = await call(p, e);      // account mode: a free page or a sign-in page, never the full one
    if (e.ACCESS === 'account' ? r.status === 200 && (await r.text()).includes(FULL) : r.status !== 401) check(`${e.ACCESS}: visitor locked out of ${p}`, false);
  }
}
// account mode (2026-12-14): visitors browse the free copy of every page; paid mode still asks them to sign in
for (const p of ['/nfl.html', '/nfl_teams.json', '/nfl_mu.html']) {
  const r = await call(p, live);
  check(`account: visitor gets the free copy of ${p}`, r.status === 200 && !(await r.text()).includes(FULL));
  if ((await call(p, wenv('paid', 'yes'))).status !== 401) check(`paid: visitor locked out of ${p}`, false);
}
for (const [p, to] of [['/nfl', '/nfl.html'], ['/NFL/', '/nfl.html'], ['/cbb?x=1', '/cbb.html?x=1'], ['/featured', '/featured.html'], ['/links', '/links.html']]) {
  const r = await call(p, live);
  check(`short address ${p}`, r.status === 301 && r.headers.get('location') === to);
}
check('short addresses: only the listed pages', (await call('/top-plays', live)).status === 404 && (await call('/nope', live)).status === 401 && ![301, 302].includes((await call('//nfl', live)).status));
check('sign-up page mentions the newsletter', (await text('/login', live)).includes('email newsletter'));
check('account: locked parts say join free', (await text('/nfl.html', live)).includes('.mo-paid{display:none}'));
check('account mode without Whop: still locked', (await call('/nfl.html', env('account'))).status === 401);
check('practice accounts cannot open the real site', (await call('/whop/start', wenv('account'))).status === 404);
check('no Whop routes in test mode', (await call('/whop/start', wenv('test', 'yes'))).status === 404);
owns = { prod_free: 1 };
const inFree = await whopIn(live);
const free = jar(inFree);
check('Whop sign-in returns to the page', inFree.status === 303 && inFree.headers.get('location') === '/nfl.html' && asked.every((h) => h === 'api.whop.com'));
check('account: visitors get the join pop-up, members do not', (await text('/nfl.html', live)).includes('id="apjoin"') && !(await text('/nfl.html', live, free)).includes('id="apjoin"') && !(await text('/nfl.html', wenv('paid', 'yes'))).includes('id="apjoin"'));
check('account: free member gets the full site', (await text('/nfl.html', live, free)).includes(FULL));
const freeView = await call('/nfl.html', wenv('paid', 'yes'), free);
check('paid: free member gets the free copy', freeView.status === 200 && !(await freeView.text()).includes(FULL));
check('a changed cookie is refused', !(await text('/nfl.html', live, free.replace('~free~', '~paid~'))).includes(FULL));
check('a Whop cookie does nothing in test mode', (await call('/nfl.html', wenv('test', 'yes'), free)).status === 401);
check('wrong state or code gets no session', !jar(await whopIn(live, '', 'good', 'x')) && !jar(await whopIn(live, '', 'bad')));
owns = { prod_paid: 1 };
const paid = jar(await whopIn(wenv('paid', 'yes')));
check('paid: paid member gets the full site', (await text('/nfl.html', wenv('paid', 'yes'), paid)).includes(FULL));
const clock = Date.now;
const later = async (h, f) => { Date.now = () => clock() + h * 36e5; try { return await f(); } finally { Date.now = clock; } };
owns = {};
check('canceled member loses access within the hour', await later(1.1, async () => (await call('/nfl.html', wenv('paid', 'yes'), paid)).status === 401));
down = true;
check('Whop down: members stay in for a day, not longer', await later(5, async () => (await text('/nfl.html', wenv('paid', 'yes'), paid)).includes(FULL))
  && await later(25, async () => (await call('/nfl.html', wenv('paid', 'yes'), paid)).status === 401));
down = false;
const none = await whopIn(live);
check('signed in but not joined: asked to join', none.status === 401 && (await none.clone().text()).includes('One last step'));
owns = { prod_free: 1 };
check('joining opens the site right away', (await text('/nfl.html', live, jar(none))).includes(FULL));
const trial = `${member}; ${jar(await call('/preview-account', wenv(), member))}`;
check('trial: a tester is treated as a visitor', !(await text('/nfl.html', wenv(), trial)).includes(FULL) && (await text('/', wenv(), trial)).includes('you are a visitor'));
asked.length = 0;
const practice = jar(await whopIn(wenv(), trial));
check('trial: practice sign-in works, on the practice site only', (await text('/nfl.html', wenv(), `${trial}; ${practice}`)).includes('you are a free member') && asked.every((h) => h === 'sandbox-api.whop.com'));
check('a practice login is no good on the real site', !(await text('/nfl.html', live, practice)).includes(FULL));
const strip = async (p, e, c) => (/aria-label="Account".*?<\/div>/s.exec(await text(p, e, c)) || [''])[0];
// open mode (2026-12-21): the whole site without an account; joining is a quiet option
const open = wenv('open', 'yes');
for (const p of PAGES) if ((await call(p, open)).status !== 200) check(`open: visitor can read ${p}`, false);
check('open: visitor gets the full page, no pop-up', (await text('/nfl.html', open)).includes(FULL) && !(await text('/nfl.html', open)).includes('id="apjoin"') && (await text('/', open)).includes('class="card strat"'));
check('open: one quiet Sign up link', /signup-header" href="\/login">Sign up</.test(await strip('/', open)) && !/Join free/.test(await strip('/', open)));
const offer = await call('/login', open);
check('open: sign-up page is an offer, not a wall', offer.status === 200 && /no account needed.*checkout\/plan_1.*No thanks/s.test(await offer.text()));
check('open: a member keeps their account and is sent home from /login', /Free member/.test(await strip('/nfl.html', open, free)) && (await call('/login', open, free)).status === 303);
owns = { prod_free: 1 };
check('open: signing in works', (await whopIn(open)).status === 303);
check('open: Top Plays stays private', (await call('/top-plays.html', { ...open, TOP_PLAYS_VIEWERS: 'x' })).status === 404 && (await call('/Top_Plays.html'.replace('_', '-'), open)).status === 404);
check('open: search engines may list pages, sign-up page not', !(await call('/nfl.html', open)).headers.get('X-Robots-Tag') && !!(await call('/login', open)).headers.get('X-Robots-Tag'));
check('strip: visitor can sign in or join', /Sign in.*Join free/s.test(await strip('/', live)));
check('strip: member sees who they are and can sign out', /Free member.*whop\/logout/s.test(await strip('/nfl.html', live, free)) && /Full member/.test(await strip('/nfl.html', wenv('paid', 'yes'), paid)));
check('strip: shows the email, safely', (await strip('/nfl.html', live, free)).includes('a~b&#60;i&#62;@x.example'));
check('strip: guest signs out of the invite', /Invited guest.*"\/logout"/s.test(await strip('/nfl.html', live, member)));
check('strip: signing out works', (await call('/whop/logout', live, free)).headers.get('set-cookie').startsWith('__Host-whop=;'));
check('strip: the rest of the page is unchanged', (await text('/nfl.html', live, free)).replace(await strip('/nfl.html', live, free), '').replace('<div role="navigation" ', '') === readFileSync(new URL('./public/nfl.html', import.meta.url), 'utf8'));
check('strip: not on the private test site or inside a matchup', !(await strip('/nfl.html', wenv(), member)) && !(await strip('/nfl_mu.html', live, free)));
check('trial: way back', (await text('/nfl.html', wenv(), member)).includes(FULL));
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
const site = (paths) => ({ ACCESS: 'account', ASSETS: { fetch: async (r) => { const p = new URL(r.url).pathname; return p === '/health.json' ? Response.json({ built: at('2026-12-17T16:20-05:00') / 1000, ok: true }) : new Response('', { status: paths.includes(p) ? 200 : 404 }); } } });
const all = ['index', 'featured', 'nfl', 'cfb', 'cbb', 'nba', 'nhl'].flatMap((p) => [`/${p}.html`, `/_free/${p}.html`]);
const hv = async (paths, mode = 'account') => { const r = await health({ ...site(paths), ACCESS: mode }, 'https://test.example', at('2026-12-17T16:30-05:00')); return [r.status, await r.text()]; };
check('health: free pages all there', (await hv(all))[0] === 200);
check('health: no free copy at all', (await hv(all.filter((p) => !p.startsWith('/_free'))))[1] === 'PROBLEM: visitors get the sign-up page instead of the free home, featured, nfl, cfb, cbb, nba, nhl pages');
check('health: one free page missing', (await hv(all.filter((p) => p !== '/_free/nhl.html')))[1] === 'PROBLEM: visitors get the sign-up page instead of the free nhl page');
check('health: test mode needs no free copy', (await hv(all.filter((p) => !p.startsWith('/_free')), 'test'))[0] === 200);
check('health: no sign-in needed, shows nothing else', /^(OK|PROBLEM): [^<]*$/.test(await (await call('/health', env())).text()));
console.log(bad ? `${bad} FAILED` : 'all passed');
process.exitCode = bad ? 1 : 0;
