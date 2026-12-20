"""Static checks that the optional Cloudflare Worker (cloudflare/worker.js) fits the pipeline.

The Worker is plain JavaScript and is not run here. These tests read its source and compare it
with schedule.py and the bulten workflow, so a change on one side cannot silently break the other.
"""

import os
import re
import unittest

from totoplan_data import schedule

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
        self.assertIn('crons = ["*/15 * * * *"]', read("cloudflare", "wrangler.toml"))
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


if __name__ == "__main__":
    unittest.main()
