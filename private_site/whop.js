/**
 * Sign in with Whop (worker.js decides what each level sees). Off until these are set (ids in wrangler.jsonc, secrets in Cloudflare):
 *   WHOP_APP      the Whop app's client id (app_...); its redirect address must be <site>/whop/callback
 *   WHOP_FREE     product id (prod_...) of the free membership     WHOP_PAID  product id of the paid one
 *   WHOP_JOIN     the free membership's checkout link, set on Whop to send people to <site>/whop/start afterwards
 *   WHOP_API_KEY  secret: account API key, used only here to ask what a person has access to
 *   WHOP_SECRET   secret: the app's client secret (a 'confidential' app needs it)
 *   WHOP_LIVE     'yes' = real Whop. Anything else = the practice site, whose accounts count only in a tester's preview.
 * The member's own cookie holds their Whop user id, level and email (shown at the top of the page), signed. Nothing is
 * stored on our side, and no Whop token is kept. Access is checked again every hour.
 */
const COOKIE = '__Host-whop';
const FLOW = '__Host-whopflow';
const DAY = 864e5;
const RECHECK = DAY / 24;
const DAYS = 30;
const enc = new TextEncoder();
const b64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/[+/=]/g, (c) => ({ '+': '-', '/': '_', '=': '' })[c]);
const random = () => b64(crypto.getRandomValues(new Uint8Array(32)));
const api = (env) => (env.WHOP_LIVE === 'yes' ? 'https://api.whop.com' : 'https://sandbox-api.whop.com');
const attrs = 'Path=/; HttpOnly; Secure; SameSite=Lax';

/** A call to Whop -> its JSON. Throws '<step> <status> <Whop's error words>', never anything secret. */
async function call(step, url, headers, body) {
  const r = await fetch(url, { method: body ? 'POST' : 'GET', headers: { 'User-Agent': 'site-login/1.0', Accept: 'application/json', ...headers }, body, signal: AbortSignal.timeout(8000) });
  const text = await r.text();
  let j = null;
  try { j = JSON.parse(text); } catch { /* not JSON */ }
  if (r.ok && j) return j;
  const e = j && (j.error_description || (j.error && j.error.message) || j.error || j.message);
  throw new Error(`${step} ${r.status} ${typeof e === 'string' ? e.replace(/[^\w .,:'-]|\w{20,}/g, ' ').slice(0, 160) : ''}`.trim());
}

export const whopReady = (env) => /^app_\w+$/.test(env.WHOP_APP || '') && /^prod_\w+$/.test(env.WHOP_FREE || '')
  && /^prod_\w+$/.test(env.WHOP_PAID || '') && /^https:\/\/(sandbox\.)?whop\.com\/[\w\-\/?=&%.]*$/.test(env.WHOP_JOIN || '') && !!env.WHOP_API_KEY;
export const whopOut = `${COOKIE}=; Max-Age=0; ${attrs}`;

export const readCookie = (request, name) => {
  const raw = (request.headers.get('Cookie') || '').split(/;\s*/).find((c) => c.startsWith(name + '='));
  return raw ? raw.slice(name.length + 1) : '';
};

// practice and real logins are signed differently, so a practice one is worthless once WHOP_LIVE is on
async function sign(env, body) {
  const key = await crypto.subtle.importKey('raw', enc.encode(env.SESSION_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return b64(await crypto.subtle.sign('HMAC', key, enc.encode(`whop ${api(env)} ${body}`)));
}

async function makeCookie(env, user, level, exp, email) {
  const body = `${user}~${level}~${Date.now()}~${exp}~${encodeURIComponent(email).replace(/~/g, '%7E')}`;
  return `${COOKIE}=${body}~${await sign(env, body)}; Max-Age=${Math.max(0, Math.round((exp - Date.now()) / 1000))}; ${attrs}`;
}

async function has(env, user, product) {
  const r = await call('access check', `${api(env)}/api/v1/users/${user}/access/${product}`, { Authorization: `Bearer ${env.WHOP_API_KEY.trim()}` });
  return r.has_access === true;
}

const levelOf = async (env, user) => ((await has(env, user, env.WHOP_PAID)) ? 'paid' : (await has(env, user, env.WHOP_FREE)) ? 'free' : 'none');

/** {level: 'paid' | 'free' | 'none', email, cookie?: refreshed Set-Cookie} or null when not signed in with Whop. */
export async function whopMember(request, env) {
  const raw = readCookie(request, COOKIE);
  const m = /^((user_\w+)~(paid|free|none)~(\d+)~(\d+)~([^~]*))~([\w-]{43})$/.exec(raw);
  if (!m || Number(m[5]) < Date.now() || (await sign(env, m[1])) !== m[7]) return null;
  const email = decodeURIComponent(m[6]);
  const age = Date.now() - Number(m[4]);
  if (m[3] !== 'none' && age < RECHECK) return { level: m[3], email };      // 'none' is asked again each time: they may have just joined
  try {
    const level = await levelOf(env, m[2]);
    return { level, email, cookie: await makeCookie(env, m[2], level, Number(m[5]), email) };
  } catch (e) {
    console.log(`Whop: ${e.message}`);
    return age < DAY ? { level: m[3], email } : null;                       // Whop down: the last answer holds for a day
  }
}

/** Send the visitor to Whop. next: a path worker.js has already checked. */
export async function whopStart(url, env, next, headers) {
  const state = random(), verifier = random();
  const q = new URLSearchParams({
    response_type: 'code', client_id: env.WHOP_APP, redirect_uri: `${url.origin}/whop/callback`, scope: 'openid email',
    state, nonce: random(), code_challenge: b64(await crypto.subtle.digest('SHA-256', enc.encode(verifier))), code_challenge_method: 'S256',
  });
  return new Response(null, { status: 303, headers: { ...headers, Location: `${api(env)}/oauth/authorize?${q}`, 'Set-Cookie': `${FLOW}=${state}~${verifier}~${next}; Max-Age=900; ${attrs}` } });
}

/** Back from Whop: {cookies, level, next}, or {why} if the sign-in did not check out. */
export async function whopCallback(request, url, env) {
  const [state, verifier, next] = readCookie(request, FLOW).split('~');
  const code = url.searchParams.get('code');
  if (!code) return { why: 'Whop sent no code' };
  if (!state || !verifier || url.searchParams.get('state') !== state) return { why: 'not the sign-in this browser started last' };
  try {
    const t = await call('token', `${api(env)}/oauth/token`, { 'Content-Type': 'application/json' }, JSON.stringify({
      grant_type: 'authorization_code', code, redirect_uri: `${url.origin}/whop/callback`, client_id: env.WHOP_APP, code_verifier: verifier,
      ...(env.WHOP_SECRET && { client_secret: env.WHOP_SECRET.trim() }),
    }));
    const { sub: user, email } = await call('userinfo', `${api(env)}/oauth/userinfo`, { Authorization: `Bearer ${t.access_token}` });
    if (!/^user_\w+$/.test(user || '')) throw new Error('no user id');
    const level = await levelOf(env, user);
    return { level, next, cookies: [await makeCookie(env, user, level, Date.now() + DAYS * DAY, typeof email === 'string' ? email.slice(0, 254) : ''), `${FLOW}=; Max-Age=0; ${attrs}`] };
  } catch (e) {
    console.log(`Whop: ${e.message}`);
    return { why: e.message };
  }
}
