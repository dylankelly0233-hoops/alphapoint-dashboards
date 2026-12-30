/**
 * Login gate for the private test site. Nothing from public/ is served without a valid session.
 * Testers sign in with a personal invite code. Everyone else signs in with Whop, once it is set up (see whop.js).
 * Secrets: SESSION_KEY  random string that signs the login cookie
 *          INVITES      {"sha256 of code": "tester name"}; remove a tester and their login stops working
 * The switch: variable ACCESS in the Cloudflare dashboard (kept across deploys by keep_vars)
 *   test  everyone needs to sign in; full site (also when ACCESS is missing or misspelled)
 *   open  no sign-in; everyone gets the full site. Joining is optional: a quiet Sign up link and the /login page (once Whop
 *         is set up), no pop-up and no locked boxes (Dylan, 2026-12-21: open until we charge)
 *   account  visitors get the free copy's home page; any account, free or paid, opens the full site
 *   paid  free accounts get the free copy (_free/, made by free_copy.py), paid members the full site. Visitors get its home
 *         page, or all of the free copy while Whop is not set up
 * /health needs no sign-in: 200 when the site is updating, 503 when it is not (the alarm, see health()).
 * Testers: /preview-free shows the free copy in any mode; /preview-account and /preview-paid act out those two modes,
 * Whop sign-in included (practice accounts count only here); /preview-full goes back.
 */
import { health } from './health.js';
import { readCookie, whopCallback, whopMember, whopOut, whopReady, whopStart } from './whop.js';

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

const CSS = `
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f172a;font:16px/1.5 system-ui,sans-serif;color:#0f172a}
form{background:#fff;padding:28px;border-radius:12px;width:min(340px,calc(100vw - 72px))}
h1{font-size:20px;margin:0 0 4px}p{margin:0 0 16px;color:#475569;font-size:14px}.err{color:#b91c1c}
label{font-weight:600;font-size:14px}input,button{box-sizing:border-box;width:100%;font:inherit;padding:10px 12px;border-radius:8px;margin-top:6px}
input{border:1px solid #64748b}button{border:0;background:#0f766e;color:#fff;font-weight:600;margin-top:14px;cursor:pointer}
small{display:block;margin-top:16px;color:#475569}`;

function loginPage(next, wrong) {
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in</title><style>${CSS}</style></head><body>
<form method="post" action="/login"><h1>Private test</h1>
<p${wrong ? ' class="err" role="alert"' : ''}>${wrong ? 'That code did not work. Check it and try again.' : 'Enter the invite code you were sent.'}</p>
<label for="c">Invite code</label><input id="c" name="code" autocomplete="off" autocapitalize="none" spellcheck="false" required autofocus>
<input type="hidden" name="next" value="${next}"><button>Sign in</button>
<small>Research and entertainment only. 21+. Gambling problem? Call or text 1-800-GAMBLER.</small></form></body></html>`,
  { status: wrong ? 403 : 401, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

const WHY = {
  none: ['One last step', 'You are signed in with Whop, but you have not joined yet. It is free.'],
  free: ['Members only', 'This part is for paid members.'],
  failed: ['That did not work', 'The sign-in did not go through. Please try again.'],
};

/** Sign in or sign up with Whop. level: '', 'none', 'free' or 'failed'. In open mode nothing is locked, so it is only an offer. */
function joinPage(next, env, level, trial, why = '') {
  const open = env.ACCESS === 'open' && !trial;
  const [title, text] = (open && level !== 'failed' && ['Get the newsletter by email',
    'Everything on the site is free to read right now, no account needed. Signing up just gets you our free email newsletter: what we tested, how the strategies are doing on real games, and what changed on the site.']) || WHY[level] || ['Get the full research on every game, free', 'Ratings, line moves, injuries and the Research Assistant for every game, in one place. Make smarter decisions without spending hours piecing it together. All you need is an email.'];
  const button = 'style="display:block;box-sizing:border-box;text-align:center;text-decoration:none;font-weight:600;padding:10px 12px;border-radius:8px;margin-top:10px;';
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title><style>${CSS}</style>${trial ? '' : umami(env, level)}</head><body><form method="post" action="/login"><h1>${title}</h1><p>${text}</p>${trial && why ? `<p>Trial note: ${why.replace(/[<>&]/g, ' ')}</p>` : ''}
${level === 'free' ? '' : `<a ${button}background:#0f766e;color:#fff" data-umami-event="signup-create" href="${env.WHOP_JOIN.replace(/&/g, '&amp;')}">${open ? 'Sign up free' : 'Create a free account'}</a>
<a ${button}border:1px solid #0f766e;color:#0f766e" data-umami-event="signup-signin" href="/whop/start?next=${next}">Sign in with Whop</a>`}
${open ? '<p style="margin:14px 0 0;font-size:14px">Sign-up is handled by Whop, our membership provider. All you need is an email, and you can unsubscribe anytime.</p>' : level === 'free' ? '' : '<p style="margin:14px 0 0;font-size:14px">Joining also signs you up for our free weekly email newsletter: how our strategies are doing on real games, new ideas we are testing, and site updates. Unsubscribe anytime.</p>'}
<a ${button}color:#475569" href="${open ? next : '/'}">${open ? 'No thanks, back to the site' : 'Back to the home page'}</a>
${trial ? '' : `<details style="margin-top:12px;font-size:14px"><summary>Have an invite code?</summary>
<input name="code" aria-label="Invite code" autocomplete="off" autocapitalize="none" spellcheck="false" required><input type="hidden" name="next" value="${next}"><button>Use code</button></details>`}
<small>Research and entertainment only. 21+. Gambling problem? Call or text 1-800-GAMBLER.</small></form>${trial ? trialBar('', level) : ''}</body></html>`,
  { status: level === 'failed' ? 400 : open ? 200 : 401, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

const go = (to, cookie) => new Response(null, { status: 303, headers: { ...HEADERS, Location: to, ...(cookie && { 'Set-Cookie': cookie }) } });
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

/** The join nudge for visitors browsing in account mode (Dylan, 2026-12-14): after 4 pages or 3 minutes on the site,
 * a small box they can close. Closed: back in 3 days; after 3 closes, not for 30 days. Counts live in their browser. */
const NUDGE = `<div id="apjoin" role="dialog" aria-label="Join AlphaPoint" hidden style="position:fixed;right:16px;bottom:16px;z-index:99998;
max-width:min(360px,calc(100vw - 32px));box-sizing:border-box;background:#fff;color:#0f172a;border-radius:12px;padding:18px 18px 14px;
box-shadow:0 10px 30px rgba(0,0,0,.35);font:15px/1.45 system-ui,sans-serif">
<button type="button" aria-label="Close" style="position:absolute;top:6px;right:8px;border:0;background:none;font-size:22px;line-height:1;
color:#475569;cursor:pointer;padding:6px">&times;</button>
<b style="display:block;font-size:17px;margin:0 22px 6px 0">Enjoying the research?</b>
Create a free account to unlock the Research Assistant and strategies on every game, and get our free weekly newsletter: how our strategies are doing on real games, new ideas we are testing, and site updates.
<a href="/login" style="display:block;text-align:center;margin-top:12px;padding:10px;border-radius:8px;background:#0f766e;color:#fff;
font-weight:600;text-decoration:none">Join free</a></div>
<script>(function(){try{var L=localStorage,k='apjoin',d=JSON.parse(L.getItem(k)||'{}'),now=Date.now();
d.pages=(d.pages||0)+1;d.start=d.start||now;if(!d.t)d.t=0;L.setItem(k,JSON.stringify(d));
if(now<(d.until||0))return;var box=document.getElementById(k),shown=false;
function show(){if(shown)return;shown=true;box.hidden=false;}
box.querySelector('button').onclick=function(){box.hidden=true;var e=JSON.parse(L.getItem(k)||'{}');e.closed=(e.closed||0)+1;
e.until=Date.now()+(e.closed>=3?30:3)*864e5;if(e.closed>=3)e.closed=0;e.pages=0;e.t=0;L.setItem(k,JSON.stringify(e));};
var seen=d.t,tick=setInterval(function(){var e=JSON.parse(L.getItem(k)||'{}');if(document.hidden)return;e.t=(e.t||0)+5;
L.setItem(k,JSON.stringify(e));if(e.t>=180){clearInterval(tick);show();}},5000);
if(d.pages>=4||seen>=180)setTimeout(show,1500);}catch(e){}})();</script>`;

const LEVEL = { paid: 'a paid member', free: 'a free member', none: 'signed in, not joined' };
const trialBar = (mode, level) => BAR.replace('This is the free version.', () => `Trial${mode ? (mode === 'paid' ? ' (after you start charging)' : ' (free accounts)') : ''}: you are ${LEVEL[level] || 'a visitor'}.`);

/** The account strip at the top of every page: sign in / join, or who you are and sign out. */
function accountStrip(env, member, level, email) {
  const link = 'style="color:#fff;text-decoration:underline;text-underline-offset:3px;padding:6px 0"';
  const out = `<a ${link} href="${member ? '/logout' : '/whop/logout'}">Sign out</a>`;
  const who = { paid: 'Full member', free: 'Free member' }[level] || (member ? 'Invited guest' : '');
  const mail = email ? `<span style="min-width:0;overflow:hidden;text-overflow:ellipsis">${email.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`)}</span>` : '';
  const items = who ? `${mail}<span>${who}</span>${out}`
    : env.ACCESS === 'open' && level !== 'none' ? `<a ${link} data-umami-event="signup-header" href="/login">Sign up</a>`
    : level === 'none' ? `${mail}<a ${link} href="/login">Finish joining</a>${out}`
      : `<a ${link} href="/whop/start">Sign in</a><a style="background:#1a5fd0;color:#fff;font-weight:700;text-decoration:none;padding:6px 14px;border-radius:6px" href="${env.WHOP_JOIN.replace(/&/g, '&amp;')}">Join free</a>`;
  return `<div role="navigation" aria-label="Account" style="background:#0b1a2e"><nav style="display:flex;justify-content:flex-end;align-items:center;gap:18px;box-sizing:border-box;max-width:1280px;margin:0 auto;white-space:nowrap;color:#c5d0de;padding:6px 16px;font:14px/1.4 system-ui,sans-serif">${items}</nav></div>`;
}

// What anyone can open without an account: home (from the free copy), the legal page, the links page, icons
const HOME = /^\/(index\.html|legal\.html|links\.html|robots\.txt|sitemap\.xml|brand\/[\w\-.]+)?$/;

// Short addresses people type (Dylan, 2026-12-17): /nfl, /NFL or /nfl/ forwards to /nfl.html, which decides who sees what
const SHORT = /^\/(nfl|cfb|cbb|nba|nhl|golf|mlb|featured|legal|links)\/?$/i;

export default {
  async fetch(request, env) {
    let invites;
    try { invites = JSON.parse(env.INVITES); } catch { invites = null; }
    if (!invites || !env.SESSION_KEY || env.SESSION_KEY.length < 32) {       // not set up: stay locked
      return new Response('Not set up yet.', { status: 503, headers: HEADERS });
    }
    const url = new URL(request.url);
    if (url.pathname === '/health') return health(env, url.origin);
    // Own domain (Dylan, 2026-12-14): once CANONICAL_HOST is set (e.g. alphapointsports.com), every other address
    // (the workers.dev one, www.) forwards there with the same path; /health above still answers on any address.
    if (env.CANONICAL_HOST && url.hostname !== env.CANONICAL_HOST) {
      return new Response(null, { status: 301, headers: { Location: `https://${env.CANONICAL_HOST}${url.pathname}${url.search}` } });
    }
    // http:// answered with a second copy of every page until 2026-12-28: send it to https, for safety and so searches see one site
    if (env.CANONICAL_HOST && url.protocol === 'http:') {
      return new Response(null, { status: 301, headers: { Location: `https://${env.CANONICAL_HOST}${url.pathname}${url.search}` } });
    }
    const short = SHORT.exec(url.pathname);
    if (short) return new Response(null, { status: 301, headers: { ...HEADERS, Location: `/${short[1].toLowerCase()}.html${url.search}` } });
    if (url.pathname === '/logout') return go('/', setCookie('', 0));
    if (url.pathname === '/login' && request.method === 'POST') {
      const form = await request.formData().catch(() => new FormData());
      const id = hex(await crypto.subtle.digest('SHA-256', enc.encode(String(form.get('code') || '').trim().toLowerCase())));
      const next = safe(String(form.get('next') || '/'));
      if (!Object.hasOwn(invites, id)) return loginPage(next, true);
      const body = `${id}.${Date.now() + DAYS * 864e5}`;
      return go(next, setCookie(`${body}.${hex(await crypto.subtle.sign('HMAC', await key(env), enc.encode(body)))}`, DAYS * 86400));
    }
    const tester = await session(request, env, invites);
    // Private Top Plays (top_plays.py) and Handicappers (desk_block.py): only testers named in TOP_PLAYS_VIEWERS (comma list of tester names), in every
    // ACCESS mode; anyone else, signed in or not, gets a plain 404. Any path mentioning it goes through this gate.
    let plain = url.pathname;
    try { plain = decodeURIComponent(plain); } catch { /* malformed: test the raw path */ }
    const locked = /top-?plays|handicappers/i.exec(plain.replace(/[^\w\-.\/]/g, ''));
    if (locked) {
      const names = String(env.TOP_PLAYS_VIEWERS || '').split(',').map((s) => s.trim()).filter(Boolean);
      if (!tester || !names.includes(invites[tester])) return new Response('Not found', { status: 404, headers: HEADERS });
      const a = await env.ASSETS.fetch(new Request(new URL(/^h/i.test(locked[0]) ? '/handicappers.html' : '/top-plays.html', url), request));
      return new Response(a.body, { status: a.status, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
    }
    const clear = `${PREVIEW}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`;
    const to = /^\/preview-(free|account|paid)$/.exec(url.pathname);
    if (tester && to) return go('/', `${PREVIEW}=${to[1]}; Path=/; HttpOnly; Secure; SameSite=Lax`);
    if (tester && url.pathname === '/preview-full') return go('/', clear);

    // A tester previewing 'account' or 'paid' is treated exactly like a visitor in that mode
    const seen = tester ? readCookie(request, PREVIEW) : '';
    const trial = seen === 'account' || seen === 'paid';
    const mode = trial ? seen : ['open', 'account', 'paid'].includes(env.ACCESS) ? env.ACCESS : 'test';
    const member = trial ? null : tester;
    const whop = whopReady(env) && (trial || (env.WHOP_LIVE === 'yes' && (mode === 'open' || mode === 'account' || mode === 'paid')));
    if (url.pathname.startsWith('/whop/')) {
      if (!whop) return new Response('Not found', { status: 404, headers: HEADERS });
      if (url.pathname === '/whop/start') return whopStart(url, env, safe(url.searchParams.get('next')), HEADERS);
      if (url.pathname === '/whop/logout') return go('/', whopOut);
      const done = url.pathname === '/whop/callback' ? await whopCallback(request, url, env) : { why: 'no such page' };
      if (!done.level) return joinPage('/', env, 'failed', trial, done.why);
      const r = done.level === 'none' ? joinPage(safe(done.next), env, 'none', trial) : new Response(null, { status: 303, headers: { ...HEADERS, Location: safe(done.next) } });
      for (const c of done.cookies) r.headers.append('Set-Cookie', c);
      return r;
    }
    const w = whop ? await whopMember(request, env) : null;
    const r = await serve(request, env, url, { mode, member, whop, level: w ? w.level : '', email: w ? w.email : '', trial, preview: seen === 'free' });
    if (w && w.cookie) r.headers.append('Set-Cookie', w.cookie);
    return r;
  },
};

/** Umami visitor counts (Dylan, 2026-12-20): no cookies, one script on every page. The tag only says visitor / free / paid,
 * never who. Off until UMAMI_ID (wrangler.jsonc) holds the site id from Umami. */
function umami(env, level) {
  if (!/^[0-9a-f-]{36}$/.test(env.UMAMI_ID || '')) return '';
  const tag = level === 'paid' ? 'paid' : level === 'free' ? 'free' : 'visitor';
  return `<script defer src="https://cloud.umami.is/script.js" data-website-id="${env.UMAMI_ID}" data-tag="${tag}"></script>`;
}

async function serve(request, env, url, { mode, member, whop, level, email, trial, preview }) {
  const ask = (next) => (whop ? joinPage(next, env, level, trial) : loginPage(next, false));
  const full = member || mode === 'open' || level === 'paid' || (mode === 'account' && level === 'free');
  const top = whop ? accountStrip(env, member, level, email) : '';
  if (url.pathname === '/login') return full && (member || level || !whop) ? go('/') : ask('/');
  if (!full && mode === 'test') return loginPage(safe(url.pathname), false);
  if (preview || !full) {
    // without an account: the home page only, once there are accounts to sign up for. Except in account mode with Whop
    // (Dylan, 2026-12-14): visitors browse the whole free copy, and a free account unlocks the members-only parts.
    const browse = mode === 'account' && whop;
    if (!full && level !== 'free' && (whop || mode === 'account') && !browse && !HOME.test(url.pathname)) return ask(safe(url.pathname));
    const page = await freePage(url, request, env);
    if (!page && preview) return new Response('Not in the free version. Go to /preview-full for the full site.', { status: 404, headers: HEADERS });
    if (!page) return ask(safe(url.pathname));      // no free copy of this: never fall back to the full one
    // the free copy's boxes carry both wordings (free_copy.box): 'join free' while accounts are free, 'members only' after
    const say = `<style>${mode === 'account' ? '.mo-paid' : '.mo-acct'}{display:none}</style>`;
    const nudge = browse && !full && !level ? NUDGE : '';      // visitors only: not free members, not signed-in-not-joined
    return finish(page, url, say + top + nudge + (preview ? BAR : trial ? trialBar(mode, level) : '') + umami(env, level), preview || trial);
  }
  if (url.pathname === '/') url.pathname = '/index.html';
  return finish(await env.ASSETS.fetch(new Request(url, request)), url, top + (trial ? trialBar(mode, level) : '') + umami(env, level), member || level || trial);
}

/** Puts html right after <body>. Only the start of the page is searched; the rest streams through untouched. */
function afterBody(html) {
  let held = new Uint8Array(0), done = false;
  return new TransformStream({
    transform(chunk, out) {
      if (done) return out.enqueue(chunk);
      const b = new Uint8Array(held.length + chunk.length);
      b.set(held);
      b.set(chunk, held.length);
      const m = /<body[^>]*>/.exec(new TextDecoder('latin1').decode(b));      // one character per byte
      if (!m) { held = b; return undefined; }
      done = true;
      const i = m.index + m[0].length;
      out.enqueue(b.slice(0, i));
      out.enqueue(enc.encode(html));
      out.enqueue(b.slice(i));
      return undefined;
    },
    flush(out) { if (!done) out.enqueue(held); },
  });
}

/** The page with our headers. extra: the account strip and a tester's bar. hidden: keep it out of search engines. */
async function finish(page, url, extra, hidden) {
  const html = page.status === 200 && (page.headers.get('Content-Type') || '').includes('text/html');
  const r = extra && html && page.body && url.pathname.indexOf('_mu.html') < 0
    ? new Response(page.body.pipeThrough(afterBody(extra)), { headers: { 'Content-Type': 'text/html; charset=utf-8' } })
    : new Response(page.body, page);
  for (const [k, v] of Object.entries(HEADERS)) if (hidden || k !== 'X-Robots-Tag') r.headers.set(k, v);
  // the shared look and scripts of the game pages (game_pages.py): the address changes when they do, so browsers may keep them
  if (page.status === 200 && !html && /^\/theme\.(css|js)$/.test(url.pathname) && url.searchParams.get('v')) r.headers.set('Cache-Control', 'public, max-age=31536000, immutable');
  return r;
}
