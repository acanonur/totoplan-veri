// Optional precise trigger for the bulten workflow (free Cloudflare Worker).
//
// GitHub's own cron is best effort (runs can start late or not at all). This
// worker wakes up every 15 minutes, reads the published bulten.json, decides
// with the same rule as run.py whether a tick is due, and if so starts the
// workflow .github/workflows/bulten.yml with workflow_dispatch and
// force=false, so run.py's own gate still decides what to do. It does not
// need any state. GitHub's schedule stays on as a fallback.
//
// Rule (same as totoplan_data/schedule.py):
//   - from 36 h before a close until 3 h after it: every 15 minutes
//   - otherwise every 2 hours (even UTC hours, first quarter)
//   - once a day at 07:00-07:15 UTC (10:00 Turkey time, new programme)
//
// Secret: GITHUB_TOKEN (fine-grained PAT, only this repo, repository
// permission "Actions: Read and write", which workflow_dispatch needs; it
// cannot change any file in the repo). Set it with
//   npx wrangler secret put GITHUB_TOKEN
// or in the Cloudflare dashboard (Settings -> Variables and Secrets).
// The token is never logged. A missing or rejected token makes the scheduled
// run fail, so it shows as an error in the Cloudflare dashboard.

const HOT_BEFORE_MS = 36 * 3600 * 1000;
const HOT_AFTER_MS = 3 * 3600 * 1000;

// The workflow file and branch the tick starts (tests/test_cloudflare_worker.py checks them).
const WORKFLOW = "bulten.yml";
const REF = "main";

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
    if (!env.GITHUB_TOKEN) {
      throw new Error("the secret GITHUB_TOKEN is not set");
    }
    const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${WORKFLOW}/dispatches`;
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "TotoPlanTick/1.0",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: REF, inputs: { force: "false" } }),
    });
    if (res.status !== 204) {
      // 401: token wrong or expired; 403/404: token lacks "Actions: Read and write" on this repo.
      throw new Error("workflow dispatch failed with status " + res.status);
    }
  },
};
