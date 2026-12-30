import { createHash } from 'node:crypto';
import worker from './worker.js';
const CODE = 'fake-code';
const base = { SESSION_KEY: 'x'.repeat(40), INVITES: JSON.stringify({ [createHash('sha256').update(CODE).digest('hex')]: 'Test' }),
  ASSETS: { fetch: async (r) => new Response(['/top-plays.html', '/handicappers.html'].includes(new URL(r.url).pathname) ? 'SECRET' : 'page') } };
const call = (path, e, Cookie, opts = {}) => worker.fetch(new Request('https://t.example' + path, { ...opts, headers: Cookie ? { Cookie } : {} }), e);
const r = await call('/login', base, null, { method: 'POST', body: new URLSearchParams({ code: CODE, next: '/' }) });
const ck = r.headers.get('set-cookie').split(';')[0];
let bad = 0;
const t = async (name, path, e, c, want) => { const x = await call(path, e, c); const b = await x.text(); const ok = (b === 'SECRET') === want; bad += !ok; console.log(ok ? 'ok  ' : 'FAIL', name, x.status); };
for (const mode of ['test', 'open', 'paid', 'account']) {
  await t(`${mode}: signed out`, '/top-plays.html', { ...base, ACCESS: mode }, null, false);
  await t(`${mode}: tester not named`, '/top-plays.html', { ...base, ACCESS: mode }, ck, false);
  await t(`${mode}: tester named`, '/top-plays', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Someone, Test' }, ck, true);
  await t(`${mode}: encoded path`, '/%74op-plays.html', { ...base, ACCESS: mode }, ck, false);
  await t(`${mode}: double slash`, '//top-plays.html', { ...base, ACCESS: mode }, null, false);
  await t(`${mode}: handicappers signed out`, '/handicappers', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Test' }, null, false);
  await t(`${mode}: handicappers file signed out`, '/handicappers.html', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Test' }, null, false);
  await t(`${mode}: handicappers encoded`, '/%68andicappers.html', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Test' }, null, false);
  await t(`${mode}: handicappers capitals`, '/HANDICAPPERS.html', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Test' }, null, false);
  await t(`${mode}: handicappers not named`, '/handicappers', { ...base, ACCESS: mode }, ck, false);
  await t(`${mode}: handicappers named`, '/handicappers', { ...base, ACCESS: mode, TOP_PLAYS_VIEWERS: 'Test' }, ck, true);
  await t(`${mode}: bad escape`, '/top-plays%E0.html', { ...base, ACCESS: mode }, null, false);
}
process.exit(bad ? 1 : 0);
