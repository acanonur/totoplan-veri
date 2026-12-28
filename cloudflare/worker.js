// Optional precise trigger for the bulten workflow (free Cloudflare Worker).
//
// GitHub's own cron is best effort (runs can start late or not at all). This
// worker wakes up every 5 minutes, reads the published bulten.json and
// results.json, decides whether a tick is due, and if so starts the workflow
// .github/workflows/bulten.yml with workflow_dispatch and force=false, so
// run.py's own gate still decides what the bulletin does. It does not need any
// state. GitHub's schedule stays on as a fallback.
//
// Rule:
//   - inside a live window of results.json (a match is due): every cron tick
//   - otherwise only the tick in the first 5 minutes of a quarter hour counts,
//     with the same rule as totoplan_data/schedule.py:
//       - from 36 h before a close until 3 h after it: every 15 minutes
//       - otherwise every 2 hours (even UTC hours, first quarter)
//       - once a day at 07:00-07:15 UTC (10:00 Turkey time, new programme)
// A cron that is still */15 keeps working: live matches then get a tick every
// 15 minutes.
//
// results.json is read from the folder of BULTEN_URL; the optional variable
// RESULTS_URL overrides it. If it cannot be read, no live ticks are sent.
//
// Norway (run_nordic.py in the same workflow): no/v1/coupons.json and
// no/v1/results.json, one folder above that of BULTEN_URL. While its data is on:
// a tick every hour, every quarter in the 3 h before a close, and every cron
// tick inside its live windows. If they cannot be read, nothing changes.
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
const NORDIC_BEFORE_MS = 3 * 3600 * 1000;    // nordic_data/schedule.py LAST_HOURS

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

export function inWindow(windows, nowMs) {
  return windows.some((w) => w && nowMs >= Date.parse(w.from) && nowMs <= Date.parse(w.to));
}

// closesAt is null when bulten.json cannot be read: then every quarter hour is due.
// nordic: the close times of the Norwegian coupons, or null when that data is off or unreadable.
export function tickDue(closesAt, now, windows = [], nordic = null) {
  const nowMs = now.getTime();
  if (inWindow(windows, nowMs)) return true;    // live matches: every cron tick
  if (now.getUTCMinutes() % 15 >= 5) return false;
  if (closesAt === null) return true;           // run.py gates again
  const h = now.getUTCHours();
  const first15 = now.getUTCMinutes() < 15;
  if (h === 7 && first15) return true;          // daily programme-open run
  if (isHot(closesAt, nowMs)) return true;      // every quarter hour
  if (h % 2 === 0 && first15) return true;      // cold: every 2 hours
  if (nordic === null) return false;
  return first15 || nordic.some((c) => {        // Norway: hourly, more before a close
    const d = Date.parse(c) - nowMs;
    return d > 0 && d <= NORDIC_BEFORE_MS;
  });
}

export function resultsUrl(env) {
  return env.RESULTS_URL || new URL("results.json", env.BULTEN_URL).toString();
}

export function nordicUrl(env, name) {
  return new URL("../no/v1/" + name, env.BULTEN_URL).toString();
}

async function readJson(address, nowMs) {
  // Cache-busting: Pages is behind a CDN that may hold a file for ~10 minutes.
  const url = new URL(address);
  url.searchParams.set("t", String(nowMs));
  const r = await fetch(url.toString(), {
    headers: { "User-Agent": "TotoPlanTick/1.0", "Cache-Control": "no-cache" },
    // a file that never answers must not hold back the tick
    signal: AbortSignal.timeout(10000),
  });
  if (!r.ok) throw new Error("status " + r.status);
  return r.json();
}

async function readCloses(env, nowMs) {
  try {
    const doc = await readJson(env.BULTEN_URL, nowMs);
    return (doc.active_bulletins || []).map((b) => b.closes_at).filter(Boolean);
  } catch (e) {
    return null;
  }
}

async function readWindows(env, nowMs) {
  try {
    const doc = await readJson(resultsUrl(env), nowMs);
    return Array.isArray(doc.live_windows) ? doc.live_windows : [];
  } catch (e) {
    return [];
  }
}

async function readNordicCloses(env, nowMs) {
  try {
    const doc = await readJson(nordicUrl(env, "coupons.json"), nowMs);
    return doc.data === "on" ? doc.rounds.map((r) => r.closes_at).filter(Boolean) : null;
  } catch (e) {
    return null;
  }
}

async function readNordicWindows(env, nowMs) {
  try {
    const doc = await readJson(nordicUrl(env, "results.json"), nowMs);
    return doc.data === "on" && Array.isArray(doc.live_windows) ? doc.live_windows : [];
  } catch (e) {
    return [];
  }
}

export default {
  async scheduled(event, env, ctx) {
    const now = new Date(event.scheduledTime);
    const [closes, windows, nordic, nordicWindows] = await Promise.all([
      readCloses(env, now.getTime()),
      readWindows(env, now.getTime()),
      readNordicCloses(env, now.getTime()),
      readNordicWindows(env, now.getTime()),
    ]);
    if (!tickDue(closes, now, windows.concat(nordicWindows), nordic)) return;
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
