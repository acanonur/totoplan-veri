"""Static checks that the optional Cloudflare Worker (cloudflare/worker.js) fits the pipeline.

Most tests read its source and compare it with schedule.py and the bulten workflow, so a change on
one side cannot silently break the other. The rule functions also run in node (skipped without node).
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from nordic_data import schedule as nordic_schedule
from totoplan_data import schedule
from totoplan_data.timeutil import iso_z, parse_z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def workflow():
    # The data repo keeps the workflow in .github/workflows, the template in the app repo in github/workflows.
    for folder in (".github", "github"):
        path = os.path.join(ROOT, folder, "workflows", "bulten.yml")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return f.read()
    raise AssertionError("bulten.yml not found")


class WorkerMatchesScheduleTest(unittest.TestCase):
    def setUp(self):
        self.js = read("cloudflare", "worker.js")

    def hours(self, name):
        m = re.search(name + r"\s*=\s*(\d+)\s*\*\s*3600\s*\*\s*1000", self.js)
        self.assertIsNotNone(m, name)
        return int(m.group(1))

    def test_hot_window_is_the_same(self):
        self.assertEqual(self.hours("HOT_BEFORE_MS") * 3600, schedule.HOT_BEFORE.total_seconds())
        self.assertEqual(self.hours("HOT_AFTER_MS") * 3600, schedule.HOT_AFTER.total_seconds())

    def test_daily_run_hour_is_the_same(self):
        m = re.search(r"h === (\d+) && first15", self.js)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), schedule.DAILY_UTC[0])

    def test_cron_and_cold_cadence_match_the_intervals(self):
        self.assertIn('crons = ["*/5 * * * *"]', read("cloudflare", "wrangler.toml"))
        # outside live windows only the first 5 minutes of a quarter hour count: every 15 minutes
        self.assertIn("if (now.getUTCMinutes() % 15 >= 5) return false;", self.js)
        self.assertEqual(schedule.HOT, 15 * 60)
        self.assertIn("h % 2 === 0 && first15", self.js)
        self.assertEqual(schedule.COLD, 2 * 3600)


class WorkerStartsTheWorkflowTest(unittest.TestCase):
    def test_worker_dispatches_this_workflow_unforced(self):
        js = read("cloudflare", "worker.js")
        self.assertIn('const WORKFLOW = "bulten.yml";', js)
        self.assertIn("/actions/workflows/${WORKFLOW}/dispatches", js)
        self.assertIn('const REF = "main";', js)
        self.assertRegex(js, r'inputs:\s*\{\s*force:\s*"false"\s*\}')

    def test_workflow_takes_force_and_forces_by_default(self):
        wf = workflow()
        m = re.search(r"\n  workflow_dispatch:\n    inputs:\n      force:\n((?:        .*\n)+)", wf)
        self.assertIsNotNone(m, "workflow_dispatch must declare the input force")
        self.assertIn("type: boolean", m.group(1))
        self.assertIn("default: true", m.group(1))
        self.assertIn("(inputs.force == true || inputs.force == 'true') && '--force'", wf)

    def test_worker_needs_no_public_url(self):
        toml = read("cloudflare", "wrangler.toml")
        self.assertIn("workers_dev = false", toml)
        self.assertNotIn("async fetch(", read("cloudflare", "worker.js"))


NODE = shutil.which("node")

# Runs one snippet against a copy of worker.js (.mjs, so that node reads it as a module).
PRELUDE = """
import * as w from "./worker.mjs";
const input = JSON.parse(process.argv[2]);
const out = (x) => console.log(JSON.stringify(x));
"""

# The scheduled handler with a fake fetch: input.files maps a path to a document, or to the text
# of the answer (anything else: 404).
SCHEDULED = """
const seen = [], posts = [];
globalThis.fetch = async (url, opts) => {
  if (opts && opts.method === "POST") { posts.push([url, opts.body]); return { status: 204 }; }
  const u = new URL(url);
  seen.push(u.origin + u.pathname);
  const doc = input.files[u.origin + u.pathname];
  if (typeof doc === "string") return { ok: true, json: async () => JSON.parse(doc) };
  return doc ? { ok: true, json: async () => doc } : { ok: false, status: 404 };
};
const results = [];
for (const at of input.times) {
  const before = posts.length;
  await w.default.scheduled({ scheduledTime: Date.parse(at) }, input.env, {});
  results.push(posts.length > before);
}
out({ sent: results, seen: [...new Set(seen)], bodies: [...new Set(posts.map((p) => p[1]))] });
"""

# The rule of the Worker before live windows, at its */15 cron (from the old worker.js).
BASE = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
CLOSE = "2026-12-26T12:25:00Z"


def old_due(closes, now):
    first15 = now.minute < 15
    if now.hour == 7 and first15:
        return True
    if schedule.interval_seconds(now, closes) == schedule.HOT:
        return True
    return now.hour % 2 == 0 and first15


@unittest.skipUnless(NODE, "node is not installed")
class WorkerRulesRunInNodeTest(unittest.TestCase):
    def node(self, script, data):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, "cloudflare", "worker.js"), os.path.join(tmp, "worker.mjs"))
            with open(os.path.join(tmp, "t.mjs"), "w", encoding="utf-8") as f:
                f.write(PRELUDE + script)
            r = subprocess.run([NODE, os.path.join(tmp, "t.mjs"), json.dumps(data)],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def due(self, closes, times, windows=()):
        return self.node(
            "out(input.times.map((t) => w.tickDue(input.closes, new Date(t), input.windows)));",
            {"closes": closes, "windows": list(windows), "times": [iso_z(t) for t in times]})

    def test_old_rules_give_the_same_ticks_at_15_and_5_minute_crons(self):
        closes = [datetime(2026, 12, 26, 12, 25, tzinfo=timezone.utc)]
        quarters = [BASE + timedelta(minutes=15 * i) for i in range(4 * 72)]
        expected = [old_due(closes, t) for t in quarters]
        self.assertIn(True, expected)
        self.assertIn(False, expected)
        self.assertEqual(self.due([CLOSE], quarters), expected)
        fives = [BASE + timedelta(minutes=5 * i) for i in range(12 * 72)]
        got = self.due([CLOSE], fives)
        self.assertEqual(got[::3], expected)
        self.assertFalse(any(got[1::3]) or any(got[2::3]))

    def test_every_tick_inside_a_live_window_edges_included(self):
        day = BASE.replace(hour=13)  # cold: no close near
        window = [{"from": "2026-12-25T13:20:00Z", "to": "2026-12-25T13:40:00Z"}]
        times = [day + timedelta(minutes=m) for m in (15, 20, 25, 35, 40, 45)]
        self.assertEqual(self.due([], times, window), [False, True, True, True, True, False])
        # a cron still at */15 gets its quarter ticks inside the window
        self.assertEqual(self.due([], [day + timedelta(minutes=30)], window), [True])

    def test_unreadable_bulletin_keeps_the_15_minute_ticks(self):
        day = BASE.replace(hour=13)
        times = [day + timedelta(minutes=m) for m in (0, 5, 10, 15)]
        self.assertEqual(self.due(None, times), [True, False, False, True])

    def test_results_address(self):
        base = {"BULTEN_URL": "https://example.test/repo/v1/bulten.json"}
        script = "out([w.resultsUrl(input.a), w.resultsUrl(input.b)]);"
        got = self.node(script, {"a": base,
                                 "b": dict(base, RESULTS_URL="https://other.test/r.json")})
        self.assertEqual(got, ["https://example.test/repo/v1/results.json",
                               "https://other.test/r.json"])

    def scheduled(self, files, times):
        env = {"BULTEN_URL": "https://example.test/v1/bulten.json", "GITHUB_REPO": "o/r",
               "GITHUB_TOKEN": "x"}
        return self.node(SCHEDULED, {"env": env, "files": files, "times": times})

    def test_scheduled_reads_both_files_and_sends_live_ticks(self):
        files = {"https://example.test/v1/bulten.json": {"active_bulletins": []},
                 "https://example.test/v1/results.json": {"live_windows": [
                     {"from": "2026-12-25T13:00:00Z", "to": "2026-12-25T14:00:00Z"}]}}
        times = ["2026-12-25T13:05:00Z", "2026-12-25T15:05:00Z", "2026-12-25T14:05:00Z"]
        got = self.scheduled(files, times)
        self.assertEqual(got["sent"], [True, False, False])
        # the two Norwegian files are looked for too; here they are not there
        self.assertEqual(sorted(got["seen"]), sorted(list(files) + [
            "https://example.test/no/v1/coupons.json", "https://example.test/no/v1/results.json"]))
        self.assertEqual([json.loads(b) for b in got["bodies"]],
                         [{"ref": "main", "inputs": {"force": "false"}}])

    def test_a_file_that_never_answers_does_not_hold_back_the_tick(self):
        hang = """
const limits = [];
AbortSignal.timeout = (ms) => {
  limits.push(ms);
  const c = new AbortController(); setTimeout(() => c.abort(), 20); return c.signal;
};
let sent = false;
globalThis.fetch = (url, opts) => {
  if (opts && opts.method === "POST") { sent = true; return Promise.resolve({ status: 204 }); }
  if (url.includes(input.hangs)) {
    return new Promise((_, reject) => {
      if (opts.signal) opts.signal.addEventListener("abort", () => reject(new Error("aborted")));
      setTimeout(() => reject(new Error("never answered")), 5000).unref();
    });
  }
  return Promise.resolve({ ok: true, json: async () => ({ active_bulletins: [] }) });
};
const env = { BULTEN_URL: "https://example.test/v1/bulten.json", GITHUB_REPO: "o/r", GITHUB_TOKEN: "x" };
await w.default.scheduled({ scheduledTime: Date.parse("2026-12-25T12:00:00Z") }, env, {});
out({ sent, limits });
"""
        for part in ("test/v1/bulten.json", "test/v1/results.json", "no/v1/coupons.json",
                     "no/v1/results.json", ".json"):        # the last one: all four
            with self.subTest(hangs=part):
                self.assertEqual(self.node(hang, {"hangs": part}),
                                 {"sent": True, "limits": [10000] * 4})

    def norway(self, coupons, results, times):
        files = {"https://example.test/v1/bulten.json": {"active_bulletins": []}}
        if coupons is not None:
            files["https://example.test/no/v1/coupons.json"] = coupons
        if results is not None:
            files["https://example.test/no/v1/results.json"] = results
        return self.scheduled(files, times)["sent"]

    def test_norway_hourly_before_a_close_and_live(self):
        coupons = {"data": "on", "rounds": [{"closes_at": "2026-12-25T17:00:00Z"}]}
        results = {"data": "on", "live_windows": [
            {"from": "2026-12-25T19:00:00Z", "to": "2026-12-25T20:00:00Z"}]}
        # 11:00 and 13:00, odd hours: only for Norway; 14:00: an even hour, as before; 14:15: a
        # quarter in the 3 h before the close; 17:15: after it; 19:05: a live match
        times = ["2026-12-25T11:00:00Z", "2026-12-25T11:15:00Z", "2026-12-25T13:00:00Z",
                 "2026-12-25T14:00:00Z", "2026-12-25T14:15:00Z", "2026-12-25T14:20:00Z",
                 "2026-12-25T17:15:00Z", "2026-12-25T19:05:00Z"]
        self.assertEqual(self.norway(coupons, results, times),
                         [True, False, True, True, True, False, False, True])

    def test_norway_off_or_unreadable_changes_nothing(self):
        times = ["2026-12-25T11:00:00Z", "2026-12-25T13:05:00Z", "2026-12-25T14:00:00Z",
                 "2026-12-25T14:15:00Z"]
        expected = [False, False, True, False]
        self.assertEqual(self.norway(None, None, times), expected)
        off = {"data": "off", "rounds": [{"closes_at": "2026-12-25T17:00:00Z"}],
               "live_windows": [{"from": "2026-12-25T11:00:00Z", "to": "2026-12-25T15:00:00Z"}]}
        self.assertEqual(self.norway(off, off, times), expected)
        for junk in ({"data": "on", "rounds": 5}, {"data": "on"}, [1], "{ broken", "<html>", "null",
                     {"data": "on", "rounds": [None], "live_windows": [None, 5, {"from": "x"}]}):
            self.assertEqual(self.norway(junk, junk, times), expected, junk)

    def test_a_repository_without_norway_gets_the_same_ticks_as_before(self):
        """The Worker is installed by hand, so it may be newer than the files it reads."""
        times = [BASE + timedelta(minutes=5 * i) for i in range(12 * 72)]
        live = "2026-12-26T12:25:00Z", "2026-12-26T18:30:00Z"
        files = {"https://example.test/v1/bulten.json": {"active_bulletins": [{"closes_at": CLOSE}]},
                 "https://example.test/v1/results.json": {
                     "live_windows": [{"from": live[0], "to": live[1]}]}}
        expected = [live[0] <= iso_z(t) <= live[1] or (t.minute % 15 < 5 and old_due(
            [parse_z(CLOSE)], t)) for t in times]
        self.assertIn(False, expected)
        self.assertEqual(self.scheduled(files, [iso_z(t) for t in times])["sent"], expected)

    def test_the_ticks_of_a_normal_week_stay_few(self):
        """Two Turkish and three Norwegian rounds, Monday to Sunday (GitHub: a run each)."""
        monday = datetime(2027, 1, 11, tzinfo=timezone.utc)

        def at(day, hour, minute=0):
            return iso_z(monday + timedelta(days=day, hours=hour, minutes=minute))

        def windows(*spans):            # first kick-off - 5 min to last kick-off + 3 h
            return [{"from": at(*a), "to": at(*b)} for a, b in spans]

        count = """
const days = (nordic, windows) => {
  const n = [0, 0, 0, 0, 0, 0, 0];
  input.times.forEach((t, i) => {
    if (w.tickDue(input.closes, new Date(t), windows, nordic)) n[Math.floor(i / 288)]++;
  });
  return n;
};
out([days(null, input.windows), days(input.nordic, input.windows.concat(input.live))]);
"""
        before, now = self.node(count, {
            "times": [iso_z(monday + timedelta(minutes=5 * i)) for i in range(12 * 24 * 7)],
            "closes": [at(1, 19, 25), at(5, 12, 25)],
            "windows": windows(((1, 19, 25), (1, 23, 45)), ((2, 19, 25), (2, 23, 15)),
                               ((5, 12, 25), (5, 23)), ((6, 13, 55), (6, 22))),
            "nordic": [at(2, 19, 25), at(5, 14, 55), at(6, 13, 55)],
            "live": windows(((2, 19, 25), (2, 23, 15)), ((5, 14, 55), (5, 20, 30)),
                            ((6, 13, 55), (6, 23)))})
        self.assertTrue(all(a <= b <= a + 40 for a, b in zip(before, now)), (before, now))
        self.assertLess(max(now), 200, now)             # every 5 minutes would be 288
        self.assertLess(sum(now), 1.2 * sum(before), (before, now))

    def test_norway_close_window_matches_the_job(self):
        m = re.search(r"NORDIC_BEFORE_MS = (\d+) \* 3600 \* 1000", read("cloudflare", "worker.js"))
        self.assertEqual(int(m.group(1)) * 3600, nordic_schedule.LAST_HOURS.total_seconds())

    def test_scheduled_with_unreadable_files(self):
        bulletin = "https://example.test/v1/bulten.json"
        results = "https://example.test/v1/results.json"
        window = {"live_windows": [{"from": "2026-12-25T13:00:00Z", "to": "2026-12-25T14:00:00Z"}]}
        times = ["2026-12-25T13:05:00Z", "2026-12-25T13:15:00Z"]
        # no results.json: no live ticks, the old cold rule decides
        got = self.scheduled({bulletin: {"active_bulletins": []}}, times)
        self.assertEqual(got["sent"], [False, False])
        # no bulten.json: the quarter ticks as before
        self.assertEqual(self.scheduled({}, times)["sent"], [False, True])
        self.assertEqual(self.scheduled({results: window}, times)["sent"], [True, True])


if __name__ == "__main__":
    unittest.main()
