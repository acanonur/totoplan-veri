// Optional precise trigger for the bulten workflow (free Cloudflare Worker).
//
// GitHub's own cron is best effort (runs can start late). This worker wakes up
// every 15 minutes, reads the published bulten.json, decides with the same
// rule as run.py whether a tick is due, and if so sends a repository_dispatch
// event "bulten-tick" to the data repo. It does not need any state.
//
// Rule (same as data-pipeline/totoplan_data/schedule.py):
//   - from 36 h before a close until 3 h after it: every 15 minutes
//   - otherwise every 2 hours (even UTC hours, first quarter)
//   - once a day at 07:00-07:15 UTC (10:00 Turkey time, new programme)
//
// Secret: GITHUB_TOKEN (fine-grained PAT, only this repo, repository permission
// "Contents: Read and write", which repository_dispatch needs). Set it with
//   npx wrangler secret put GITHUB_TOKEN
// The token is never logged.

const HOT_BEFORE_MS = 36 * 3600 * 1000;
const HOT_AFTER_MS = 3 * 3600 * 1000;

export function isHot(closesAt, nowMs) {
  for (const c of closesAt) {
    const d = Date.parse(c) - nowMs;
    if (d >= -HOT_AFTER_MS && d <= HOT_BEFORE_MS) return true;
  }
  return false;
}

export function tickDue(closesAt, now) {
  const nowMs = now.getTime();
  const h = now.getUTCHours();
  const first15 = now.getUTCMinutes() < 15;
  if (h === 7 && first15) return true;          // daily programme-open run
  if (isHot(closesAt, nowMs)) return true;      // every cron tick (15 min)
  return h % 2 === 0 && first15;                // cold: every 2 hours
}

async function readCloses(env, nowMs) {
  try {
    // Cache-busting: Pages is behind a CDN that may hold a file for ~10 minutes.
    const url = new URL(env.BULTEN_URL);
    url.searchParams.set("t", String(nowMs));
    const r = await fetch(url.toString(), {
      headers: { "User-Agent": "TotoPlanTick/1.0", "Cache-Control": "no-cache" },
    });
    if (!r.ok) return null;
    const doc = await r.json();
    return (doc.active_bulletins || []).map((b) => b.closes_at).filter(Boolean);
  } catch (e) {
    return null;
  }
}

export default {
  async scheduled(event, env, ctx) {
    const now = new Date(event.scheduledTime);
    const closes = await readCloses(env, now.getTime());
    // If the file cannot be read, send the tick anyway: run.py gates again.
    if (closes !== null && !tickDue(closes, now)) return;
    const res = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/dispatches`, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "TotoPlanTick/1.0",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ event_type: "bulten-tick" }),
    });
    if (res.status !== 204) {
      console.log("dispatch failed with status " + res.status);
    }
  },
};
