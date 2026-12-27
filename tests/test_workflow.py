"""Static checks of the bulten workflow around the results step (read as text, as the other checks)."""

import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest

from tests.test_cloudflare_worker import ROOT, workflow


def build_job(wf):
    return wf.split("\n  build:\n", 1)[1].split("\n  deploy:\n", 1)[0]


def steps(wf):
    """The text of each step of the build job."""
    body = build_job(wf).split("\n    steps:\n", 1)[1]
    return [s for s in re.split(r"\n(?=      (?:#[^\n]*\n      )*- )", "\n" + body) if "- " in s]


def all_steps(wf):
    """Every "- " step of every job, without the comments that follow it."""
    out = []
    for part in re.split(r"\n(?=      - )", wf)[1:]:
        lines = part.split("\n")
        body = [lines[0]]
        for line in lines[1:]:
            if not line.startswith("        "):
                break
            body.append(line)
        out.append("\n".join(body))
    return out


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
        # of the Turkish steps only the results step may fail without failing the job
        self.assertEqual([x for x in all_steps(self.wf) if "continue-on-error" in x
                          and "Nordic" not in x], [x for x in all_steps(self.wf)
                                                   if "name: Build results.json" in x])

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
            "steps.pub.outputs.changed != 'true'",   # save the state
            "steps.pub.outputs.changed != 'true'",   # save the Nordic state
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",
            "steps.pub.outputs.changed == 'true'",   # keep the Nordic state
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

    def pub(self, nordic="false", bulletin="false", results="false"):
        out = os.path.join(self.tmp, "out")
        open(out, "w").close()
        env = dict(os.environ, GITHUB_OUTPUT=out, BULLETIN=bulletin, RESULTS=results, NORDIC=nordic)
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

    def nordic(self, country, text):
        folder = os.path.join(self.tmp, "site", country, "v1")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "coupons.json"), "w") as f:
            f.write(text)

    def test_a_nordic_file_that_was_not_deployed_is_published_again(self):
        self.record()                                   # no file of any kind: no error
        self.assertEqual(self.pub(), "changed=false")
        self.assertEqual(self.pub(nordic="true"), "changed=true")
        self.nordic("no", "one")                        # only one country has files
        self.assertEqual(self.pub(), "changed=true")
        self.record()
        self.assertEqual(self.pub(), "changed=false")
        self.nordic("fi", "off")
        self.assertEqual(self.pub(), "changed=true")
        self.record()
        self.assertEqual(self.pub(), "changed=false")

    def test_the_nordic_steps_cannot_stop_the_job(self):
        nordic = [s for s in all_steps(self.wf) if "Nordic" in s.split("\n")[0]]
        self.assertEqual(len(nordic), 6)
        for s in nordic:
            self.assertIn("continue-on-error: true", s)
            self.assertIn("timeout-minutes: 2", s)
            self.assertNotIn("bulten-state-", s)
            self.assertNotIn("data/state.json", s)
        run = step(self.wf, "name: Build the Nordic files")
        self.assertIn("id: nordic\n", run)
        self.assertIn("run: exec python3 run_nordic.py --out site --state data/nordic/state.json $FORCE",
                      run)
        self.assertIn(FORCE, run)
        self.assertLess(self.wf.index("name: Build results.json"),
                        self.wf.index("name: Build the Nordic files"))
        self.assertIn("NORDIC: ${{ steps.nordic.outputs.changed }}",
                      step(self.wf, "name: Anything to publish?"))
        self.assertEqual(len(re.findall(
            r"path: \|\n\s+data/nordic/state\.json\n\s+gate/nordic\.sha256\n", self.wf)), 4)
        self.assertEqual(len(re.findall(r"nordic-state-", self.wf)), 4)

    def test_the_job_has_time_for_every_nordic_step_at_its_limit(self):
        """A job at its own limit is cancelled, and then nothing is deployed."""
        turkish, stop = 8, 10 / 60      # minutes: the job before them; what ending a step may take
        limit = int(re.search(r"\n    timeout-minutes: (\d+)", build_job(self.wf)).group(1))
        self.assertIn("timeout-minutes: %d " % turkish, step(self.wf, "name: Build bulten.json"))
        nordic = [s for s in steps(self.wf) if re.search(r"- name: .*Nordic", s)]
        for other_way in ("changed == 'true'", "changed != 'true'"):
            run = [s for s in nordic if other_way not in s]
            self.assertEqual(len(run), 3)
            need = sum(int(re.search(r"timeout-minutes: (\d+)", s).group(1)) + stop for s in run)
            self.assertGreaterEqual(limit, turkish + need)

    def test_the_nordic_steps_of_the_deploy_job_come_last(self):
        deploy = self.wf.split("\n  deploy:\n", 1)[1].split("\n  keepalive:\n", 1)[0]
        order = [deploy.index(x) for x in (
            "uses: actions/deploy-pages@v4", "- name: Save the gate state after",
            "- name: Fetch the Nordic state", "- name: Save the Nordic state after")]
        self.assertEqual(order, sorted(order))

    def test_nothing_the_nordic_step_leaves_behind_holds_a_turkish_file_back(self):
        """Killed, crashed or half done: no output, a broken file, a folder without files."""
        self.nordic("no", '{"half')
        os.makedirs(os.path.join(self.tmp, "site", "fi", "v1"))
        for nordic in ("", "false", "true", "nonsense"):
            for bulletin, results in (("true", "false"), ("false", "true"), ("true", "")):
                self.assertEqual(self.pub(nordic, bulletin, results), "changed=true")
        self.write("one")
        self.record()
        self.assertEqual(self.pub("", "", ""), "changed=false")
        self.write("two")                       # not deployed yet
        self.assertEqual(self.pub("", "", ""), "changed=true")

    def test_the_record_travels_with_the_gate_state(self):
        self.assertEqual(len(re.findall(
            r"path: \|\n\s+data/state\.json\n\s+gate/results\.sha256\n", self.wf)), 4)
        self.assertNotIn("path: data/state.json", self.wf)
        deploy = self.wf.split("\n  deploy:\n", 1)[1].split("\n  keepalive:\n", 1)[0]
        self.assertIn("name: gate-state\n          path: .\n", deploy)
        self.assertIn("git add data site\n", self.wf)  # the record is not committed


@unittest.skipUnless(all(shutil.which(x) for x in ("bash", "sha256sum", "git")),
                     "needs bash, sha256sum and git")
class NordicRunInTheShellTest(unittest.TestCase):
    """The shell text of the steps for real, in a clone of a repository on this disk. The Nordic
    code is the real one with both countries off, so nothing goes to the network."""

    def setUp(self):
        self.wf = workflow()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.work = tmp.name, os.path.join(tmp.name, "work")
        self.out = os.path.join(tmp.name, "out")
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GITHUB_OUTPUT=self.out, FORCE="", BULLETIN="false", RESULTS="false",
                        NORDIC="false")
        self.sh("git init -q --bare -b main origin.git && git clone -q origin.git work && cd work"
                " && git checkout -q -B main", self.root)
        for name in ("run_nordic.py", ".gitignore"):
            shutil.copy(os.path.join(ROOT, name), self.work)
        for name in ("nordic_data", "totoplan_data"):
            shutil.copytree(os.path.join(ROOT, name), os.path.join(self.work, name),
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.put("nordic/config.json", '{"no": {"data": "off"}, "fi": {"data": "off"}}')
        self.put("site/v1/bulten.json", "bulletin 1")
        self.put("site/v1/results.json", "results 1")
        self.put("data/state.json", "state 1")
        self.sh("git add -A && git -c user.name=t -c user.email=t@example.test commit -q -m start"
                " && git push -q origin main")

    def sh(self, text, folder=None, **env):
        r = subprocess.run(["bash", "-e", "-c", text], cwd=folder or self.work,
                           env=dict(self.env, **env), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def put(self, path, text):
        path = os.path.join(self.work, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def build(self):
        """What the job hands on from the Nordic step."""
        open(self.out, "w").close()
        self.sh(step(self.wf, "name: Build the Nordic files").split("run: ", 1)[1].split("\n")[0])
        with open(self.out, encoding="utf-8") as f:
            return f.read().strip().split("=")[1]

    def publish(self, **env):
        open(self.out, "w").close()
        self.sh(script(self.wf, "name: Anything to publish?"), **env)
        with open(self.out, encoding="utf-8") as f:
            return f.read().strip() == "changed=true"

    def commit(self):
        """The files of the commit, which must have reached the other repository."""
        before = self.sh("git rev-list --count HEAD")
        self.sh(script(self.wf, "name: Commit data and site"))
        self.assertEqual(self.sh("git rev-parse HEAD"),
                         self.sh("git ls-remote origin refs/heads/main | cut -f 1"))
        if self.sh("git rev-list --count HEAD") == before:
            return []
        self.assertRegex(self.sh("git log -1 --format=%s"), r"^bulten: update 2\d{3}-")
        return self.sh("git show --format= --name-only HEAD").split()

    def test_first_run_then_nothing_then_a_turkish_change(self):
        self.sh("mkdir gate && sha256sum < site/v1/results.json > gate/results.sha256")
        self.assertFalse(self.publish())                    # as before the Nordic steps
        self.assertEqual(self.build(), "true")              # no state, no files, no record
        self.assertTrue(self.publish(NORDIC="true"))
        self.put("data/state.json", "state 2")              # the Turkish gate moved on meanwhile
        self.assertEqual([f for f in self.commit() if f != "data/nordic/state.json"], [
            "data/state.json", "site/fi/v1/coupons.json", "site/fi/v1/results.json",
            "site/no/v1/coupons.json", "site/no/v1/results.json"])
        self.assertEqual(self.sh("cat gate/results.sha256"),
                         self.sh("sha256sum < site/v1/results.json"))
        self.assertEqual(self.build(), "false")
        self.assertFalse(self.publish(NORDIC="false"))
        self.put("site/v1/bulten.json", "bulletin 2")
        self.assertTrue(self.publish(BULLETIN="true"))
        self.assertEqual(self.commit(), ["site/v1/bulten.json"])

    def test_the_turkish_files_go_out_whatever_the_nordic_step_left(self):
        """The commit step has no way to go on after an error, so nothing here may be one."""
        self.put("site/v1/results.json", "results 2")
        self.assertEqual(self.commit(), ["site/v1/results.json"])       # the step never ran
        self.put("site/v1/results.json", "results 3")
        self.put("site/no/v1/coupons.json.tmp", '{"half')               # stopped while it wrote
        self.put("data/nordic/state.json.tmp", '{"half')
        os.makedirs(os.path.join(self.work, "site", "fi", "v1", "coupons.json"))
        self.assertEqual(self.commit(), ["site/v1/results.json"])
        self.assertEqual(self.commit(), [])                             # nothing new: no commit


if __name__ == "__main__":
    unittest.main()
