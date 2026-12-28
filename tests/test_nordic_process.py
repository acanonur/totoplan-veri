"""run_nordic.py as a guest in the job that publishes the Turkish files: it ends in time whatever
a source does, prints nothing the job could take for a command, leaves nothing that could not be
pushed, and always says what it did."""

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import timedelta
from unittest import mock

import run_nordic
from nordic_data import config, run
from tests.nordic_fixtures import (BEFORE_DATE, KICK, LIVE_INFO, SALE_STOP, Job, game, live_info,
                                   set_score, z)
from totoplan_data.http import Client, HttpError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRIDAY = SALE_STOP - timedelta(days=1)
BAD = "##[add-mask]true\n::add-mask::true\r::set-output name=changed::x"


class TimeTest(unittest.TestCase):
    def setUp(self):
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.asked = []

        def hang(client, url, headers=None, max_bytes=None):
            self.asked.append(url)
            self.release.wait(60)

        self.hang = hang

    def test_a_host_that_never_answers_is_left_when_the_time_is_up(self):
        started = time.monotonic()
        with mock.patch.object(Client, "get", self.hang):
            client = run_nordic.TimedClient(0.2)
            with self.assertRaisesRegex(HttpError, "no answer"):
                client.get_json("https://example.test/1")
            with self.assertRaisesRegex(HttpError, "not asked"):
                client.get_json("https://example.test/2")
        self.assertEqual(self.asked, ["https://example.test/1"])
        self.assertLess(time.monotonic() - started, 10)

    def test_answers_and_errors_come_through(self):
        def get(client, url, headers=None, max_bytes=None):
            if "bad" in url:
                raise HttpError("HTTP 500 from example.test")
            return (url, headers, max_bytes)

        with mock.patch.object(Client, "get", get):
            client = run_nordic.TimedClient(30, max_per_host=3)
            self.assertEqual(client.get("https://example.test/a", {"A": "b"}, 5),
                             ("https://example.test/a", {"A": "b"}, 5))
            with self.assertRaisesRegex(HttpError, "HTTP 500"):
                client.get("https://example.test/bad")
        self.assertEqual(client.max_per_host, 3)

    def test_all_countries_together_stay_well_inside_the_step(self):
        self.assertLessEqual(run_nordic.REQUESTS_S * len(config.SOURCES), 60)   # the step: 120
        self.assertLessEqual(run_nordic.TIMEOUT_S, run_nordic.REQUESTS_S)

    def test_a_try_without_an_answer_is_remembered(self):
        """Else every tick would wait for the dead host again."""
        job = Job(self)
        argv = ["--out", job.out, "--state", job.state, "--config", job.config, "--now"]
        with mock.patch.object(Client, "get", self.hang), \
                mock.patch.object(run_nordic, "REQUESTS_S", 0.2), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_nordic.main(argv + [z(FRIDAY)]), 0)
            self.assertEqual(len(self.asked), 1)
            self.assertEqual(run_nordic.main(argv + [z(FRIDAY + timedelta(minutes=5))]), 0)
            self.assertEqual(len(self.asked), 1)
            self.assertEqual(run_nordic.main(argv + [z(FRIDAY + timedelta(minutes=15))]), 0)
            self.assertEqual(len(self.asked), 2)

    def test_the_process_ends_although_a_request_still_hangs(self):
        job = Job(self)
        output = os.path.join(job.root, "github_output")
        code = ("import sys, time, run_nordic\n"
                "from totoplan_data.http import Client\n"
                "Client.get = lambda *a, **k: time.sleep(300)\n"
                "run_nordic.REQUESTS_S = 0.5\n"
                "sys.exit(run_nordic.main(sys.argv[1:]))\n")
        r = subprocess.run([sys.executable, "-c", code, "--out", job.out, "--state", job.state,
                            "--config", job.config, "--now", z(FRIDAY)],
                           cwd=ROOT, env=dict(os.environ, GITHUB_OUTPUT=output),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no answer", r.stdout)
        with open(output, encoding="utf-8") as f:
            self.assertEqual(f.read(), "changed=true\n")


class LogTest(unittest.TestCase):
    """The job reads "::name::" at the start of a line and "##[name]" anywhere as a command."""

    def assertHarmless(self, log):
        for line in log.splitlines():
            self.assertNotRegex(line, r"^\s*::|##\[")
            self.assertLessEqual(len(line), run_nordic.MAX_CHARS + 3)

    def test_plain(self):
        for text in (BAD, "a ##[error]x", "###[group]", " ::warning::x", "\n:::add-mask:::x",
                     "\u2028::add-mask::true", "x" * 5000, "\ud800"):
            line = run_nordic.plain(text)
            self.assertEqual(len(line.splitlines()), 1, text)
            self.assertHarmless(line)
            line.encode("utf-8")        # a lone surrogate would stop print()
        usual = "WARNING: request failed: https://example.test/a: 12:30, Lørdagskupongen (3 %)"
        self.assertEqual(run_nordic.plain(usual), usual)

    def test_a_text_of_the_source_is_not_a_command(self):
        g = set_score(game(), 1, 1, 0, status={"gameEngineId": 77, "value": BAD,
                                               "description": {"mainText": BAD}})
        job = Job(self)
        job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        job.run(KICK + timedelta(minutes=20), {LIVE_INFO: live_info(g), BEFORE_DATE: g})
        self.assertIn("add-mask", job.log)      # it is still told, in a harmless form
        self.assertHarmless(job.log)
        job.run(KICK + timedelta(minutes=40), {LIVE_INFO: HttpError(BAD), BEFORE_DATE: g})
        self.assertIn("set-output", job.log)
        self.assertHarmless(job.log)

    def test_a_fault_is_told_without_commands_and_the_other_country_goes_on(self):
        job, real = Job(self), run.run_country

        def broken(country, *args):
            if country == "no":
                raise KeyError(BAD) from ValueError("one\n" + BAD)
            return real(country, *args)

        with mock.patch.object(run, "run_country", broken):
            self.assertEqual(job.run(FRIDAY), 2)
        self.assertIn("Traceback", job.log)
        self.assertIn("WARNING: no: the run failed", job.log)
        self.assertHarmless(job.log)
        self.assertEqual(job.doc("fi")["data"], "off")

    def test_the_log_has_an_end(self):
        job = Job(self)

        def chatty(country, entry, st, client, now, out, manual, force, report):
            for i in range(5000):
                report.warn("%s %d" % (country, i))
            return 0, False

        with mock.patch.object(run, "run_country", chatty):
            job.run(FRIDAY)
        self.assertLess(len(job.log.splitlines()), run_nordic.MAX_LINES + 10)
        self.assertIn("... and %d more lines" % (10000 - run_nordic.MAX_LINES), job.log)
        self.assertIn("result: changed=False, exit=0", job.log)


class SizeTest(unittest.TestCase):
    def test_a_huge_state_is_not_kept(self):
        """GitHub refuses a push with a file above 100 MB, and the Turkish files are in that push."""
        job, real = Job(self), run.run_country
        self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(game())}), 0)
        with open(job.state, encoding="utf-8") as f:
            first = f.read()
        self.assertLess(len(first) * 40, run_nordic.MAX_STATE)      # 5 weeks: about 20 coupons

        def flood(country, entry, st, *args):
            result = real(country, entry, st, *args)
            st["countries"][country]["more"] = ["x" * 1000] * (run_nordic.MAX_STATE // 1000)
            return result

        with mock.patch.object(run, "run_country", flood):
            self.assertEqual(job.run(FRIDAY + timedelta(minutes=5)), 2)
        self.assertIn("WARNING: the state is far too big", job.log)
        with open(job.state, encoding="utf-8") as f:
            self.assertEqual(f.read(), first)
        self.assertEqual(job.run(FRIDAY + timedelta(minutes=10)), 0)


class OutputTest(unittest.TestCase):
    def test_changed_is_told_to_the_job_also_with_exit_code_2(self):
        job = Job(self)
        output = os.path.join(job.root, "github_output")

        def told():
            with open(output, encoding="utf-8") as f:
                return re.findall(r"changed=(\w+)\n", f.read())

        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": output}):
            self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(game())}), 0)
            self.assertEqual(told(), ["true"])
            self.assertEqual(job.run(FRIDAY + timedelta(minutes=5)), 0)
            self.assertEqual(told(), ["true", "false"])
            with open(job.config, "w", encoding="utf-8") as f:
                f.write('{"no": {"data": off}}')
            self.assertEqual(job.run(FRIDAY + timedelta(minutes=10)), 2)
            self.assertEqual(told(), ["true", "false", "true"])     # both are off now
            self.assertEqual(job.run(FRIDAY + timedelta(minutes=15)), 2)
            self.assertEqual(told(), ["true", "false", "true", "false"])

    def test_isolated_mode_with_the_committed_code(self):
        """python3 -I run_nordic.py finds its modules; both countries off: no network."""
        with tempfile.TemporaryDirectory() as tmp:
            conf = os.path.join(tmp, "config.json")
            with open(conf, "w", encoding="utf-8") as f:
                f.write("{}")
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "run_nordic.py"),
                                "--out", os.path.join(tmp, "site"), "--state",
                                os.path.join(tmp, "state.json"), "--config", conf],
                               cwd=tmp, env={k: v for k, v in os.environ.items()
                                             if k != "GITHUB_OUTPUT"},
                               capture_output=True, text=True, timeout=60)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertIn("result: changed=True, exit=0", r.stdout)
            self.assertTrue(os.path.exists(os.path.join(tmp, "site", "no", "v1", "coupons.json")))


if __name__ == "__main__":
    unittest.main()
