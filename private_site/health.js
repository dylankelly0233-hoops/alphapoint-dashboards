/**
 * The alarm. The site rebuilds at :17 from 7 AM to 1 AM Eastern, so from 8 AM to 1 AM a copy older than 100 minutes means
 * a missed or failed update (or this copy stopped deploying). Also fails when the last build's page check failed.
 */
const STALE_MIN = 100;
export async function health(env, origin, now = Date.now()) {
  const say = (ok, text) => new Response(text, { status: ok ? 200 : 503, headers: { 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex', 'Content-Type': 'text/plain; charset=utf-8' } });
  let h;
  try { h = await (await env.ASSETS.fetch(new Request(origin + '/health.json'))).json(); } catch { h = null; }
  if (!h || !(h.built > 0)) return say(false, 'PROBLEM: the last update left no health file');
  const age = Math.round((now / 1000 - h.built) / 60);
  const hour = Number(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: 'numeric', hourCycle: 'h23' }).format(now));
  if (age > STALE_MIN && (hour >= 8 || hour < 1)) return say(false, `PROBLEM: the site last updated ${age} minutes ago`);
  if (!h.ok) return say(false, 'PROBLEM: the last update failed its page check');
  return say(true, `OK: updated ${age} minutes ago`);
}
