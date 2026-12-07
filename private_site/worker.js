/**
 * Login gate for the private test site. Nothing from public/ is served without a valid session.
 * Testers sign in with a personal invite code. This is the piece Whop sign-in replaces later (see session()).
 * Secrets: SESSION_KEY  random string that signs the login cookie
 *          INVITES      {"sha256 of code": "tester name"}; remove a tester and their login stops working
 * The switch: variable ACCESS in the Cloudflare dashboard (kept across deploys by keep_vars)
 *   test  everyone needs to sign in; full site (also when ACCESS is missing or misspelled)
 *   open  no sign-in; everyone gets the full site
 *   paid  visitors get the free copy (_free/, made by free_copy.py); members sign in for the full site
 * /health needs no sign-in: 200 when the site is updating, 503 when it is not (the alarm, see health()).
 * Signed in, /preview-free shows the free copy in any mode and /preview-full goes back.
 */
import { health } from './health.js';

const DAYS = 30;
const COOKIE = '__Host-session';
const PREVIEW = '__Host-preview';
const enc = new TextEncoder();
const hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, '0')).join('');
const unhex = (s) => new Uint8Array((s.match(/../g) || []).map((x) => parseInt(x, 16)));

const key = (env) => crypto.subtle.importKey('raw', enc.encode(env.SESSION_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);

/** The signed-in tester's invite id, or null. */
async function session(request, env, invites) {
  const raw = (request.headers.get('Cookie') || '').split(/;\s*/).find((c) => c.startsWith(COOKIE + '='));
  const [id, exp, sig] = raw ? raw.slice(COOKIE.length + 1).split('.') : [];
  if (!id || !/^\d+$/.test(exp || '') || !/^[0-9a-f]{64}$/.test(sig || '')) return null;
  const ok = await crypto.subtle.verify('HMAC', await key(env), unhex(sig), enc.encode(`${id}.${exp}`));
  return ok && Number(exp) > Date.now() && Object.hasOwn(invites, id) ? id : null;
}

const safe = (p) => (/^\/(?![\/\\])[\w\-.\/]*$/.test(p || '') && !/^\/(login|logout)$/.test(p) ? p : '/');

const HEADERS = { 'Cache-Control': 'private, no-store', 'X-Robots-Tag': 'noindex, nofollow', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin' };

function loginPage(next, wrong) {
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f172a;font:16px/1.5 system-ui,sans-serif;color:#0f172a}
form{background:#fff;padding:28px;border-radius:12px;width:min(340px,calc(100vw - 72px))}
h1{font-size:20px;margin:0 0 4px}p{margin:0 0 16px;color:#475569;font-size:14px}.err{color:#b91c1c}
label{font-weight:600;font-size:14px}input,button{box-sizing:border-box;width:100%;font:inherit;padding:10px 12px;border-radius:8px;margin-top:6px}
input{border:1px solid #64748b}button{border:0;background:#0f766e;color:#fff;font-weight:600;margin-top:14px;cursor:pointer}
small{display:block;margin-top:16px;color:#475569}</style></head><body>
<form method="post" action="/login"><h1>Private test</h1>
<p${wrong ? ' class="err" role="alert"' : ''}>${wrong ? 'That code did not work. Check it and try again.' : 'Enter the invite code you were sent.'}</p>
<label for="c">Invite code</label><input id="c" name="code" autocomplete="off" autocapitalize="none" spellcheck="false" required autofocus>
<input type="hidden" name="next" value="${next}"><button>Sign in</button>
<small>Research and entertainment only. 21+. Gambling problem? Call or text 1-800-GAMBLER.</small></form></body></html>`,
  { status: wrong ? 403 : 401, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

const go = (to, cookie) => new Response(null, { status: 303, headers: { ...HEADERS, Location: to, 'Set-Cookie': cookie } });
const setCookie = (v, age) => `${COOKIE}=${v}; Path=/; Max-Age=${age}; HttpOnly; Secure; SameSite=Lax`;

/** A page from the free copy, or null if there is none. Plain paths only, so nothing can climb out of _free/. */
async function freePage(url, request, env) {
  const path = url.pathname === '/' ? '/index.html' : url.pathname;
  if (!/^\/[\w\-.\/]*$/.test(path) || path.includes('..') || path.includes('//')) return null;
  const r = await env.ASSETS.fetch(new Request(`${url.origin}/_free${path}`, { method: request.method }));
  return r.status === 200 ? r : null;
}

const BAR = '<div style="position:fixed;left:0;right:0;bottom:0;z-index:99999;background:#0f766e;color:#fff;padding:10px;text-align:center;font:14px system-ui">'
  + 'This is the free version. <a style="color:#fff;font-weight:700" href="/preview-full">Back to the full site</a></div>';

export default {
  async fetch(request, env) {
    let invites;
    try { invites = JSON.parse(env.INVITES); } catch { invites = null; }
    if (!invites || !env.SESSION_KEY || env.SESSION_KEY.length < 32) {       // not set up: stay locked
      return new Response('Not set up yet.', { status: 503, headers: HEADERS });
    }
    const url = new URL(request.url);
    if (url.pathname === '/health') return health(env, url.origin);
    if (url.pathname === '/logout') return go('/', setCookie('', 0));
    if (url.pathname === '/login' && request.method === 'POST') {
      const form = await request.formData().catch(() => new FormData());
      const id = hex(await crypto.subtle.digest('SHA-256', enc.encode(String(form.get('code') || '').trim().toLowerCase())));
      const next = safe(String(form.get('next') || '/'));
      if (!Object.hasOwn(invites, id)) return loginPage(next, true);
      const body = `${id}.${Date.now() + DAYS * 864e5}`;
      return go(next, setCookie(`${body}.${hex(await crypto.subtle.sign('HMAC', await key(env), enc.encode(body)))}`, DAYS * 86400));
    }
    const mode = ['open', 'paid'].includes(env.ACCESS) ? env.ACCESS : 'test';
    const member = await session(request, env, invites);
    if (url.pathname === '/login') return member ? Response.redirect(url.origin + '/', 303) : loginPage('/', false);
    if (member && url.pathname === '/preview-free') return go('/', `${PREVIEW}=free; Path=/; HttpOnly; Secure; SameSite=Lax`);
    if (member && url.pathname === '/preview-full') return go('/', `${PREVIEW}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`);
    if (!member && mode === 'test') return loginPage(safe(url.pathname), false);
    const preview = member && (request.headers.get('Cookie') || '').split(/;\s*/).includes(PREVIEW + '=free');
    if (preview || (!member && mode === 'paid')) {
      const page = await freePage(url, request, env);
      if (!page && preview) return new Response('Not in the free version. Go to /preview-full for the full site.', { status: 404, headers: HEADERS });
      if (!page) return loginPage(safe(url.pathname), false);      // no free copy of this: never fall back to the full one
      const html = (page.headers.get('Content-Type') || '').includes('text/html');
      const r = preview && html && url.pathname.indexOf('_mu.html') < 0
        ? new Response((await page.text()).replace('</body>', () => BAR + '</body>'), { headers: { 'Content-Type': 'text/html; charset=utf-8' } })
        : new Response(page.body, page);
      for (const [k, v] of Object.entries(HEADERS)) if (preview || k !== 'X-Robots-Tag') r.headers.set(k, v);
      return r;
    }
    if (url.pathname === '/') url.pathname = '/index.html';
    const page = await env.ASSETS.fetch(new Request(url, request));
    const r = new Response(page.body, page);
    for (const [k, v] of Object.entries(HEADERS)) if (member || k !== 'X-Robots-Tag') r.headers.set(k, v);
    return r;
  },
};
