"""The results step with files and a fake client, and its entry point."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from tests import results_data as d
from tests.helpers import FakeClient, NOW
from totoplan_data import pipeline, results, results_run, results_validate, state as state_mod
from totoplan_data.sources import livescore, operator
from totoplan_data.teammap import TeamMap
from totoplan_data.timeutil import iso_z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import run_results  # noqa: E402

KICK = d.KICK
OP = operator.URL_MATCHES % d.ROUND
DAY = livescore.URL_DAY % "2026-12-26"
NEXT = livescore.URL_DAY % "2026-12-27"


def minutes(n):
    return KICK + timedelta(minutes=n)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.state = os.path.join(self.tmp, "data", "state.json")
        self.out = os.path.join(self.tmp, "site")
        self.path = os.path.join(self.out, "v1", "results.json")
        state_mod.save(self.state, d.state())

    def step(self, now, routes=None, fail=(), **kw):
        client = FakeClient(fail=fail, overrides=routes or {})
        res = results_run.run_results(
            client=client, now=now, state_path=self.state, out_dir=self.out, **kw)
        return res, client

    def read(self, path=None):
        with open(path or self.path, "rb") as f:
            return f.read()

    def matches(self):
        return json.loads(self.read())["programs"][0]["matches"]


class StepTest(Base):
    def test_a_match_day_from_upcoming_to_final(self):
        res, client = self.step(KICK - timedelta(days=1))
        self.assertEqual((res.changed, res.exit_code, sum(client.counts.values())), (True, 0, 0))
        res, _ = self.step(KICK - timedelta(hours=20))
        self.assertEqual((res.changed, res.message), (False, "no change"))

        live = d.live_payload(d.event(1), d.event(2, "POSTPONED", "ERT", None))
        res, client = self.step(minutes(30), {DAY: live, NEXT: d.live_payload()})
        self.assertEqual(dict(client.counts), {DAY: 1, NEXT: 1})
        self.assertEqual([m["status"] for m in self.matches()[:3]], ["LIVE", "NS", "NS"])

        ended = d.live_payload(*[d.event(n, "PLAYED", "MS", (0, 0)) for n in range(1, 16)])
        res, client = self.step(minutes(110), {DAY: ended, OP: d.op_payload({1: (1, 1, 0)})})
        self.assertEqual(dict(client.counts), {OP: 1, DAY: 1})
        first, second = self.matches()[:2]
        self.assertEqual((first["result"], first["official"]), ("1", True))
        self.assertEqual((second["result"], second["official"]), ("0", False))

        signs = d.op_payload({n: (0, 1, 1) for n in range(1, 16)})
        res, client = self.step(minutes(200), {OP: signs, DAY: ended})
        self.assertEqual(dict(client.counts), {OP: 1})
        doc = json.loads(self.read())
        self.assertEqual((doc["programs"][0]["state"], doc["live_windows"]), ("final", []))
        self.assertEqual(results_validate.validate(doc), [])

    def test_the_day_after_is_asked_only_for_a_missing_match(self):
        all_listed = d.live_payload(*[d.event(n) for n in range(1, 16)])
        _, client = self.step(minutes(30), {DAY: all_listed})
        self.assertEqual(dict(client.counts), {DAY: 1})

    def test_moved_to_the_next_days_list(self):
        later = d.live_payload(*[d.event(n) for n in range(1, 16)])
        self.step(minutes(30), {DAY: d.live_payload(), NEXT: later})
        self.assertEqual(self.matches()[0]["status"], "LIVE")

    def test_at_most_four_days_and_six_rounds(self):
        st = state_mod.empty()
        for i in range(8):
            d.state(kick=KICK - timedelta(days=3 * i), number=400 - i, round_id=900 - i,
                    state_doc=st)
        state_mod.save(self.state, st)
        _, client = self.step(minutes(120))
        live = [u for u in client.counts if "live-score" in u]
        rounds = [u for u in client.counts if "GetGameMatches" in u]
        self.assertEqual((len(live), len(rounds)), (4, 6))
        self.assertIn(DAY, live)

    def test_each_source_may_fail_alone_or_together(self):
        live = d.live_payload(*[d.event(n) for n in range(1, 16)])
        ops = d.op_payload({1: (2, 0, 1)})
        res, _ = self.step(minutes(120), {DAY: live}, fail=("GetGameMatches",))
        self.assertEqual((res.exit_code, self.matches()[0]["status"]), (0, "LIVE"))
        res, _ = self.step(minutes(125), {OP: ops}, fail=("live-score",))
        self.assertEqual((self.matches()[0]["result"], self.matches()[1]["status"]), ("2", "LIVE"))
        before = self.matches()
        res, _ = self.step(minutes(130), fail=("sportoto", "bilyoner"))
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(self.matches(), before)
        self.assertTrue(res.report.warnings)

    def test_garbage_answers_keep_the_old_values(self):
        self.step(minutes(30), {DAY: d.live_payload(d.event(1)), NEXT: d.live_payload()})
        before = self.matches()
        for op in ({"isSucceed": True, "object": [{}]}, {"isSucceed": True, "object": [{}] * 15}):
            res, _ = self.step(minutes(120), {DAY: {"error": 1}, OP: op})
            self.assertEqual((res.exit_code, self.matches()), (0, before))

    def test_without_ids_the_operator_gives_them(self):
        state_mod.save(self.state, d.state(ids=False))
        # another kick-off, so only the ids from the operator can join them
        live = d.live_payload(*[d.event(n, kick=minutes(5)) for n in range(1, 16)])
        self.step(minutes(30), {OP: d.op_payload(), DAY: live})
        self.assertEqual({m["status"] for m in self.matches()}, {"LIVE"})

    def test_unknown_ids_join_by_kickoff_and_words(self):
        state_mod.save(self.state, d.state(ids=False, round_id=None))
        live = d.live_payload(d.event(1, ext_id=1))
        self.step(minutes(30), {DAY: live, NEXT: d.live_payload()})
        self.assertEqual([m["status"] for m in self.matches()[:2]], ["LIVE", "NS"])

    def test_moved_kickoff_from_the_operator(self):
        later = KICK + timedelta(days=1)
        state_mod.save(self.state, d.state(ids=False))
        self.step(KICK - timedelta(days=1), {OP: d.op_payload(kick=later)})
        self.assertEqual(self.matches()[0]["kickoff"], iso_z(later))


class PublishTest(Base):
    def test_unchanged_is_not_rewritten_and_force_is(self):
        early = KICK - timedelta(days=1)
        self.step(early)
        first = self.read()
        self.assertFalse(self.step(early + timedelta(hours=1))[0].changed)
        self.assertEqual(self.read(), first)
        res, client = self.step(early + timedelta(hours=1), {OP: d.op_payload()}, force=True)
        self.assertEqual((res.changed, dict(client.counts)), (True, {OP: 1}))
        self.assertNotEqual(self.read(), first)

    def test_format_and_only_results_json_in_the_site(self):
        v1 = os.path.join(self.out, "v1")
        os.makedirs(v1)
        others = [os.path.join(self.out, "index.html"), os.path.join(v1, "bulten.json"),
                  os.path.join(v1, "index.html")]
        for i, p in enumerate(others):
            with open(p, "wb") as f:
                f.write(b"keep %d \n" % i)
        state_before = self.read(self.state)
        self.step(minutes(120), {OP: d.op_payload()}, force=True)
        self.assertEqual([self.read(p) for p in others], [b"keep %d \n" % i for i in range(3)])
        self.assertEqual(self.read(self.state), state_before)
        self.assertEqual(sorted(os.listdir(v1)), ["bulten.json", "index.html", "results.json"])
        text = self.read().decode("utf-8")
        self.assertEqual(text, json.dumps(json.loads(text), ensure_ascii=False,
                                          separators=(",", ":")))

    def test_an_invalid_old_file_counts_as_missing(self):
        os.makedirs(os.path.dirname(self.path))
        for junk in (b"{broken", b'{"schema_version": 1}', b"[1]"):
            with open(self.path, "wb") as f:
                f.write(junk)
            res, _ = self.step(KICK - timedelta(days=1))
            self.assertTrue(res.changed)
            self.assertIn("not usable", res.report.warnings[0])

    def test_an_invalid_new_document_keeps_the_old_file(self):
        self.step(KICK - timedelta(days=1))
        before = self.read()
        with mock.patch.object(results, "program_state", return_value="bad"):
            res, _ = self.step(minutes(10), force=True, routes={OP: d.op_payload()})
        self.assertEqual((res.exit_code, res.changed), (2, False))
        self.assertEqual(self.read(), before)

    def test_a_failed_write_leaves_the_old_file_and_no_temp(self):
        self.step(KICK - timedelta(days=1))
        before = self.read()
        with mock.patch.object(results_run.os, "replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.step(minutes(10), force=True)
        self.assertEqual(self.read(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["results.json"])

    def test_an_unreadable_state_carries_the_previous_file(self):
        self.step(KICK - timedelta(days=1))
        with open(self.state, "w") as f:
            f.write("{broken")
        res, _ = self.step(KICK - timedelta(hours=1), force=True)
        self.assertEqual([p["program_no"] for p in res.doc["programs"]], [d.NUMBER])
        self.assertIn("state is unreadable", res.report.warnings[0])


class PipelineStoresIdsTest(unittest.TestCase):
    def test_ext_ids_are_stored_in_programme_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = state_mod.empty()
            client = FakeClient()
            res = pipeline.run_pipeline(
                client=client, now=NOW, state=st, out_dir=os.path.join(tmp, "site"),
                archive_dir=None, teammap=TeamMap.load(os.path.join(ROOT, "team_map.json")))
        self.assertEqual(res.exit_code, 0)
        expected = [m.ext_id for m in operator.fetch_matches(client, 1550)]
        self.assertEqual(st["programs"]["375"]["ext"], expected)


class EntryPointTest(Base):
    def main(self, *extra, client=None):
        gh = os.path.join(self.tmp, "gh")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": gh}):
            with contextlib.redirect_stdout(out):
                code = run_results.main(
                    ["--state", self.state, "--out", self.out] + list(extra),
                    client=client or FakeClient())
        with open(gh) as f:
            return code, out.getvalue(), f.read().split()[-1]

    def test_output_lines_and_github_output(self):
        now = iso_z(KICK - timedelta(days=1))
        code, text, changed = self.main("--now", now)
        self.assertEqual((code, changed), (0, "changed=true"))
        self.assertIn("results: published (changed=True, exit=0)", text)
        self.assertIn("requests: ", text)
        code, text, changed = self.main("--now", now)
        self.assertEqual((code, changed), (0, "changed=false"))
        self.assertIn("results: no change (changed=False, exit=0)", text)

    def test_runs_isolated_from_another_directory(self):
        r = subprocess.run([sys.executable, "-I", "-B", os.path.join(ROOT, "run_results.py"), "--help"],
                           cwd=tempfile.gettempdir(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        for flag in ("--state", "--out", "--force", "--now", "--max-requests-per-host"):
            self.assertIn(flag, r.stdout)


if __name__ == "__main__":
    unittest.main()
