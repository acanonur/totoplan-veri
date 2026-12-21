"""Static checks of the bulten workflow around the results step (read as text, as the other checks)."""

import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest

from tests.test_cloudflare_worker import workflow


def build_job(wf):
    return wf.split("\n  build:\n", 1)[1].split("\n  deploy:\n", 1)[0]


def steps(wf):
    """The text of each step of the build job."""
    body = build_job(wf).split("\n    steps:\n", 1)[1]
    return [s for s in re.split(r"\n(?=      (?:#[^\n]*\n      )*- )", "\n" + body) if "- " in s]


def step(wf, needle):
    found = [s for s in steps(wf) if needle in s]
    assert len(found) == 1, (needle, len(found))
    return found[0]


FORCE = ("FORCE: ${{ github.event_name == 'workflow_dispatch' && "
         "(inputs.force == true || inputs.force == 'true') && '--force' || '' }}")


class ResultsStepTest(unittest.TestCase):
    def setUp(self):
        self.wf = workflow()

    def test_step_order(self):
        order = [self.wf.index(x) for x in (
            "uses: actions/checkout@v4", "- name: Build bulten.json", "- name: Build results.json",
            "- name: Anything to publish?", "- name: Save the gate state",
            "- name: Commit data and site", "uses: actions/upload-pages-artifact@v3")]
        self.assertEqual(order, sorted(order))

    def test_results_step_is_isolated_and_takes_force(self):
        s = step(self.wf, "name: Build results.json")
        self.assertIn("id: results\n", s)
        self.assertIn("continue-on-error: true\n", s)
        self.assertIn("timeout-minutes: 2\n", s)
        self.assertIn("run: exec python3 run_results.py --state data/state.json --out site $FORCE", s)
        self.assertIn(FORCE, s)
        self.assertIn(FORCE, step(self.wf, "name: Build bulten.json"))
        # only the results step may fail without failing the job
        self.assertEqual(self.wf.count("continue-on-error"), 1)

    def test_publish_is_either_of_the_two(self):
        s = step(self.wf, "name: Anything to publish?")
        self.assertIn("id: pub\n", s)
        self.assertIn("BULLETIN: ${{ steps.run.outputs.changed }}", s)
        self.assertIn("RESULTS: ${{ steps.results.outputs.changed }}", s)
        self.assertIn('[ "$BULLETIN" = "true" ] || [ "$RESULTS" = "true" ]', s)
        self.assertIn('echo "changed=true" >> "$GITHUB_OUTPUT"', s)
        self.assertIn('echo "changed=false" >> "$GITHUB_OUTPUT"', s)

    def test_every_publish_condition_uses_the_new_output(self):
        conditions = re.findall(r"\n\s+if: (.*)", self.wf)
        self.assertEqual(conditions, [
            "steps.pub.outputs.changed != 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "needs.build.outputs.changed == 'true'",
            "github.event_name == 'schedule'"])
        self.assertIn("changed: ${{ steps.pub.outputs.changed }}", build_job(self.wf))
        # the bulletin's own output is only read by the combining step
        self.assertEqual(self.wf.count("steps.run.outputs.changed"), 1)

    def test_checkout_takes_the_branch_tip(self):
        self.assertIn("ref: ${{ github.ref }}", step(self.wf, "uses: actions/checkout@v4"))

    def test_triggers_and_concurrency_are_unchanged(self):
        head = self.wf.split("\njobs:\n", 1)[0]
        self.assertIn("- cron: '7,22,37,52 * * * *'", head)
        self.assertIn("types: [bulten-tick]", head)
        self.assertIn("\n  workflow_dispatch:\n    inputs:\n      force:\n", head)
        self.assertIn("concurrency:\n  group: bulten\n  cancel-in-progress: false\n", head)


def script(wf, needle):
    """The shell text of a step's "run: |" block."""
    return textwrap.dedent(step(wf, needle).split("run: |\n", 1)[1])


@unittest.skipUnless(shutil.which("bash") and shutil.which("sha256sum"), "needs bash and sha256sum")
class FailedDeployTest(unittest.TestCase):
    """The new results.json is in git before the deploy, so what was deployed is recorded
    apart and cached only after a successful deploy."""

    def setUp(self):
        self.wf = workflow()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        os.makedirs(os.path.join(self.tmp, "site", "v1"))

    def write(self, text):
        with open(os.path.join(self.tmp, "site", "v1", "results.json"), "w") as f:
            f.write(text)

    def pub(self):
        out = os.path.join(self.tmp, "out")
        open(out, "w").close()
        env = dict(os.environ, GITHUB_OUTPUT=out, BULLETIN="false", RESULTS="false")
        subprocess.run(["bash", "-e", "-c", script(self.wf, "name: Anything to publish?")],
                       cwd=self.tmp, env=env, check=True)
        with open(out) as f:
            return f.read().strip()

    def record(self):
        """The lines of the commit step that note the file about to be deployed."""
        commit = script(self.wf, "name: Commit data and site")
        lines = [x for x in commit.splitlines() if "gate" in x]
        subprocess.run(["bash", "-e", "-c", "\n".join(lines)], cwd=self.tmp, check=True)

    def test_a_results_file_that_was_not_deployed_is_published_again(self):
        self.assertEqual(self.pub(), "changed=false")  # no file at all
        self.write("one")
        self.assertEqual(self.pub(), "changed=true")
        self.record()
        self.assertEqual(self.pub(), "changed=false")  # record restored: deploy succeeded
        self.write("two")
        self.assertEqual(self.pub(), "changed=true")   # old record: it failed

    def test_the_record_travels_with_the_gate_state(self):
        self.assertEqual(len(re.findall(
            r"path: \|\n\s+data/state\.json\n\s+gate/results\.sha256\n", self.wf)), 4)
        self.assertNotIn("path: data/state.json", self.wf)
        deploy = self.wf.split("\n  deploy:\n", 1)[1].split("\n  keepalive:\n", 1)[0]
        self.assertIn("name: gate-state\n          path: .\n", deploy)
        self.assertIn("git add data site\n", self.wf)  # the record is not committed


if __name__ == "__main__":
    unittest.main()
