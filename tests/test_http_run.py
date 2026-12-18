import contextlib
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import FakeClient, NOW
from totoplan_data import http, state as state_mod
from totoplan_data.timeutil import iso_z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import run  # noqa: E402


class HttpTest(unittest.TestCase):
    def test_gzip_is_decoded_even_without_header(self):
        raw = gzip.compress(b'{"a": 1}')
        self.assertEqual(http._decompress(raw, None, 1000), b'{"a": 1}')
        self.assertEqual(http._decompress(b'{"a": 1}', None, 1000), b'{"a": 1}')

    def test_decompressed_size_cap(self):
        raw = gzip.compress(b"x" * 10000)
        with self.assertRaises(http.HttpError):
            http._decompress(raw, "gzip", 100)

    def test_json_with_bom_and_bad_json(self):
        self.assertEqual(http.Response(200, {}, b'\xef\xbb\xbf{"a":1}').json(), {"a": 1})
        with self.assertRaises(http.HttpError):
            http.Response(200, {}, b"<html>").json()

    def test_only_https_and_honest_user_agent(self):
        c = http.Client()
        with self.assertRaises(http.HttpError):
            c.get("http://example.com/x")
        self.assertTrue(http.USER_AGENT.startswith("TotoPlanData/1.0"))
        self.assertEqual(http.TIMEOUT_S, 15)

    def test_budget_per_host(self):
        c = http.Client(max_per_host=0)
        with self.assertRaises(http.HttpError):
            c.get("https://example.invalid/x")


class RunTest(unittest.TestCase):
    def test_main_writes_outputs_and_github_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            gh = os.path.join(tmp, "gh_out")
            os.environ["GITHUB_OUTPUT"] = gh
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    code = run.main(["--state", os.path.join(tmp, "data", "state.json"),
                                     "--out", os.path.join(tmp, "site"),
                                     "--archive", os.path.join(tmp, "data", "archive"),
                                     "--now", iso_z(NOW)], client=FakeClient())
            finally:
                del os.environ["GITHUB_OUTPUT"]
            self.assertEqual(code, 0)
            with open(gh) as f:
                self.assertEqual(f.read().strip(), "changed=true")
            self.assertTrue(os.path.exists(os.path.join(tmp, "site", "v1", "bulten.json")))
            st = state_mod.load(os.path.join(tmp, "data", "state.json"))
            self.assertEqual(st["last_publish_at"], iso_z(NOW))
            # A second call right away is skipped and reports changed=false.
            os.environ["GITHUB_OUTPUT"] = gh
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    code = run.main(["--state", os.path.join(tmp, "data", "state.json"),
                                     "--out", os.path.join(tmp, "site"),
                                     "--now", iso_z(NOW)], client=FakeClient())
            finally:
                del os.environ["GITHUB_OUTPUT"]
            self.assertEqual(code, 0)
            with open(gh) as f:
                self.assertTrue(f.read().strip().endswith("changed=false"))

    def test_run_py_works_isolated_from_another_directory(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "run.py"), "--help"],
                           cwd=tempfile.gettempdir(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--force", r.stdout)

    def test_state_roundtrip_and_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.json")
            self.assertEqual(state_mod.load(p), state_mod.empty())
            st = state_mod.empty()
            st["last_odds_at"] = "2026-12-17T09:00:00Z"
            state_mod.save(p, st)
            self.assertEqual(state_mod.load(p)["last_odds_at"], "2026-12-17T09:00:00Z")
            with open(p, "w") as f:
                f.write("{broken")
            self.assertEqual(state_mod.load(p), state_mod.empty())


if __name__ == "__main__":
    unittest.main()
