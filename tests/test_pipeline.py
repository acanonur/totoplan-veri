import json
import os
import shutil
import tempfile
import unittest
from datetime import timedelta

from tests.helpers import NOW, FakeClient, load
from totoplan_data import pipeline, state as state_mod, validate
from totoplan_data.http import HttpError
from totoplan_data.sources import odds as odds_src
from totoplan_data.teammap import TeamMap
from totoplan_data.timeutil import iso_z

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TM = TeamMap.load(os.path.join(ROOT, "team_map.json"))


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "site")
        self.arch = os.path.join(self.tmp, "archive")
        self.state = state_mod.empty()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_at(self, now, client=None, force=False, env=None):
        client = client or FakeClient()
        res = pipeline.run_pipeline(client=client, now=now, state=self.state,
                                    out_dir=self.out, archive_dir=self.arch,
                                    teammap=TM, env=env or {}, force=force)
        return res, client

    def test_first_run_builds_a_full_valid_bulletin(self):
        res, client = self.run_at(NOW)
        self.assertEqual(res.exit_code, 0)
        self.assertTrue(res.changed)
        doc = res.doc
        self.assertEqual(validate.validate(doc), [])
        self.assertEqual(len(doc["active_bulletins"]), 1)
        b = doc["active_bulletins"][0]
        self.assertEqual((b["program_no"], b["week"], b["status"], b["is_default"]),
                         (375, 23, "open", True))
        self.assertEqual(b["closes_at"], "2026-12-18T16:55:00Z")
        self.assertEqual(len(b["matches"]), 15)
        for m in b["matches"]:
            self.assertIsNotNone(m["play_pct"], m["no"])
            self.assertEqual(m["prob_src"], "odds")
            self.assertEqual(m["play_pct_sources"], 4)
            self.assertAlmostEqual(sum(m["prob"]), 1.0, delta=0.001)
            self.assertEqual(len(m["value"]), 3)
        # carryover: the last closed round (22) had 56 winners, so nothing rolls over.
        self.assertEqual(b["carryover_try"], 0)
        self.assertGreater(b["estimated_turnover_try"], 1_000_000)
        self.assertIsNotNone(b["percentages_at"])
        self.assertIsNotNone(b["odds_at"])
        # files
        with open(os.path.join(self.out, "v1", "bulten.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), doc)
        self.assertTrue(os.path.exists(os.path.join(self.out, "v1", "index.html")))
        # at most one request per URL
        self.assertTrue(all(n == 1 for n in client.counts.values()), client.counts)

    def test_no_dealer_names_in_published_file(self):
        self.run_at(NOW)
        with open(os.path.join(self.out, "v1", "bulten.json"), encoding="utf-8") as f:
            text = f.read().lower()
        for word in ("nesine", "bilyoner", "misli", "iddaa"):
            self.assertNotIn(word, text)

    def test_published_file_has_no_raw_odds_or_price_fields(self):
        # The Odds API terms forbid redistributing raw odds: only derived probabilities go out.
        self.run_at(NOW, env={"ODDS_API_KEY": "x"})
        with open(os.path.join(self.out, "v1", "bulten.json"), encoding="utf-8") as f:
            doc = json.load(f)

        def keys(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield k
                    yield from keys(v)
            elif isinstance(o, list):
                for v in o:
                    yield from keys(v)
        for k in set(keys(doc)) - {"odds_at"}:    # odds_at is a timestamp, not a price
            self.assertNotRegex(k.lower(), r"odd|price|decimal", k)

    def test_second_run_without_change_is_not_changed_and_skips_odds_download(self):
        self.run_at(NOW)
        later = NOW + timedelta(minutes=20)
        res, client = self.run_at(later)
        self.assertTrue(res.ran)
        self.assertFalse(res.changed)
        self.assertEqual(client.counts[odds_src.URL_IDDAA], 0)   # odds are due only every 3 h

    def test_too_soon_run_does_nothing(self):
        self.run_at(NOW)
        res, client = self.run_at(NOW + timedelta(minutes=5))
        self.assertFalse(res.ran)
        self.assertEqual(sum(client.counts.values()), 0)

    def test_force_overrides_gating(self):
        self.run_at(NOW)
        res, _ = self.run_at(NOW + timedelta(minutes=1), force=True)
        self.assertTrue(res.ran)

    def test_percentage_change_makes_changed(self):
        self.run_at(NOW)
        d = load("dl_iddaa.json")
        d["data"]["events"][0]["homePercentage"] = 40
        d["data"]["events"][0]["awayPercentage"] = 30
        from totoplan_data.sources import dealers
        client = FakeClient(overrides={dealers.URL_IDDAA: d})
        res, _ = self.run_at(NOW + timedelta(minutes=20), client=client)
        self.assertTrue(res.changed)

    def test_forced_run_publishes_even_if_equal(self):
        self.run_at(NOW)
        res, _ = self.run_at(NOW + timedelta(minutes=1), force=True)
        self.assertTrue(res.changed)

    def test_heartbeat_after_six_hours_is_changed_even_if_equal(self):
        self.run_at(NOW)
        res, _ = self.run_at(NOW + timedelta(hours=6, minutes=1))
        self.assertTrue(res.changed)

    def test_info_line_shows_per_source_counts(self):
        res, _ = self.run_at(NOW)
        self.assertIn("round 1550 play percentages from: bilyoner(15),iddaa(15),misli(15),nesine(15)",
                      res.report.infos)

    def test_rejected_events_are_logged_up_to_five(self):
        from totoplan_data.sources import dealers
        d = load("dl_nesine.json")
        for e in d["d"]["matches"][:7]:
            e["bahiskod"] = 0
            e["eventDateEpoch"] += 3600 * 1000
        res, _ = self.run_at(NOW, client=FakeClient(overrides={dealers.URL_NESINE: d}))
        infos = res.report.infos
        for n in range(1, 6):
            self.assertIn("round 1550 nesine event %d: kick-off differs" % n, infos)
        self.assertNotIn("round 1550 nesine event 6: kick-off differs", infos)
        self.assertIn("round 1550 nesine: ... and 2 more", infos)
        self.assertIn("round 1550 play percentages from: bilyoner(15),iddaa(15),misli(15),nesine(8)",
                      infos)

    def test_bad_bilyoner_close_is_only_a_warning(self):
        from totoplan_data.sources import dealers
        d = load("dl_bilyoner_active.json")
        d["gameCycleEntityModel"]["payinEndDate"] = "garbage"
        res, _ = self.run_at(NOW, client=FakeClient(overrides={dealers.URL_BILYONER_ACTIVE: d}))
        self.assertEqual(res.exit_code, 0)
        self.assertTrue(res.changed)
        self.assertTrue(any("source bilyoner parse failed" in w for w in res.report.warnings))
        self.assertIn("round 1550 play percentages from: iddaa(15),misli(15),nesine(15)",
                      res.report.infos)

    def test_one_dealer_failing_still_publishes(self):
        res, _ = self.run_at(NOW, client=FakeClient(fail=["bilyoner.com"]))
        self.assertEqual(res.exit_code, 0)
        b = res.doc["active_bulletins"][0]
        self.assertEqual({m["play_pct_sources"] for m in b["matches"]}, {3})
        self.assertTrue(any("bilyoner" in w for w in res.report.warnings))

    def test_all_dealers_failing_gives_odds_but_no_percentages(self):
        res, _ = self.run_at(NOW, client=FakeClient(
            fail=["iddaa.com/SporToto", "st.nesine.com", "bilyoner.com", "misli.com"]))
        m = res.doc["active_bulletins"][0]["matches"][0]
        self.assertIsNone(m["play_pct"])
        self.assertEqual(m["prob_src"], "odds")
        self.assertIsNone(m["value"])

    def test_odds_failing_leaves_prob_empty(self):
        res, _ = self.run_at(NOW, client=FakeClient(
            fail=["sportsbookv2.iddaa.com"]))
        for m in res.doc["active_bulletins"][0]["matches"]:
            self.assertIsNotNone(m["play_pct"])
            self.assertIsNone(m["prob_src"])
            self.assertIsNone(m["prob"])
            self.assertIsNone(m["value"])
        self.assertIsNone(res.doc["active_bulletins"][0]["odds_at"])

    def test_empty_odds_attempt_still_throttles_the_next_tick(self):
        class Empty(FakeClient):
            def get(self, url, headers=None, max_bytes=None):
                if "the-odds-api" in url:
                    self.counts[url] += 1
                    from totoplan_data.http import Response
                    return Response(200, {"x-requests-remaining": "5"}, b"[]")
                return super().get(url, headers, max_bytes)

        env = {"ODDS_API_KEY": "k"}
        c1 = Empty(fail=["sportsbookv2.iddaa.com"])
        self.run_at(NOW, client=c1, env=env)
        self.assertTrue(self.state["odds_api_low"])
        self.assertIsNone(self.state["last_odds_at"])
        c2 = Empty(fail=["sportsbookv2.iddaa.com"])
        self.run_at(NOW + timedelta(minutes=20), client=c2, env=env)
        self.assertEqual(sum(c2.counts.values()) and
                         sum(n for u, n in c2.counts.items()
                             if "the-odds-api" in u or "sportsbookv2" in u), 0)
        c3 = Empty(fail=["sportsbookv2.iddaa.com"])
        self.run_at(NOW + timedelta(hours=4), client=c3, env=env)   # low quota: 12 h
        self.assertEqual(sum(n for u, n in c3.counts.items()
                             if "the-odds-api" in u or "sportsbookv2" in u), 0)

    def test_iddaa_failure_without_odds_api_key_publishes_no_probability(self):
        res, _ = self.run_at(NOW, client=FakeClient(fail=["sportsbookv2.iddaa.com"]), env={})
        ms = res.doc["active_bulletins"][0]["matches"]
        self.assertTrue(all(m["prob_src"] is None and m["prob"] is None for m in ms))
        self.assertTrue(any("iddaa failed" in w for w in res.report.warnings))

    def test_stored_percentages_survive_a_dealer_outage(self):
        self.run_at(NOW)
        res, _ = self.run_at(NOW + timedelta(minutes=20), client=FakeClient(
            fail=["iddaa.com/SporToto", "st.nesine.com", "bilyoner.com", "misli.com"]))
        m = res.doc["active_bulletins"][0]["matches"][4]
        self.assertIsNotNone(m["play_pct"])
        self.assertEqual(m["play_pct_sources"], 4)

    def test_operator_down_with_old_file_keeps_it(self):
        self.run_at(NOW)
        res, _ = self.run_at(NOW + timedelta(hours=1), client=FakeClient(fail=["webapi.sportoto"]),
                             force=True)
        self.assertEqual(res.exit_code, 0)
        self.assertFalse(res.changed)

    def test_operator_down_without_old_file_fails(self):
        res, _ = self.run_at(NOW, client=FakeClient(fail=["webapi.sportoto"]))
        self.assertEqual(res.exit_code, 1)

    def test_closed_round_stays_for_48h_and_is_archived(self):
        self.run_at(NOW)
        after = NOW + timedelta(days=1, hours=8)          # Dec 18 20:00 UTC, round closed 16:55
        res, _ = self.run_at(after, force=True)
        b = res.doc["active_bulletins"][0]
        self.assertEqual(b["status"], "closed")
        self.assertFalse(b["is_default"])
        self.assertIsNotNone(b["matches"][0]["play_pct"])    # last percentages kept
        self.assertTrue(os.path.exists(os.path.join(self.arch, "375.json")))
        # 49 h after the close it is gone from the feed.
        gone, _ = self.run_at(after + timedelta(hours=46), force=True)
        self.assertEqual(gone.doc["active_bulletins"], [])

    def test_state_has_numbering_offset_and_stays_small(self):
        self.run_at(NOW)
        self.assertEqual(self.state["offset"]["2026/2027"], 352)
        self.assertLess(len(json.dumps(self.state)), 100_000)

    def test_program_number_falls_back_to_the_date_list(self):
        # No logo and no dealer reading: only the iddaa date list knows the number.
        ms = load("op_matches_1549.json")
        for it in ms["object"]:
            it["homeTeamLogoUrl"] = None
        client = FakeClient(overrides={
            __import__("totoplan_data.sources.operator", fromlist=["x"]).URL_MATCHES % 1549: ms})
        res, _ = self.run_at(NOW.replace(day=12, hour=8), client=client)  # round 22 open
        nums = [b["program_no"] for b in res.doc["active_bulletins"]]
        self.assertIn(374, nums)

    def test_duplicate_program_number_drops_the_later_round(self):
        from totoplan_data.sources import operator as op
        ref = load("op_matches_1550.json")
        ms = load("op_matches_1549.json")
        for a, b in zip(ms["object"], ref["object"]):
            a["homeTeamLogoUrl"] = b["homeTeamLogoUrl"]
        client = FakeClient(overrides={op.URL_MATCHES % 1549: ms})
        res, _ = self.run_at(NOW.replace(day=12, hour=8), client=client)
        self.assertEqual(res.exit_code, 0)
        nums = [b["program_no"] for b in res.doc["active_bulletins"]]
        self.assertEqual(len(nums), len(set(nums)))
        self.assertTrue(any("also used by round" in w for w in res.report.warnings))


if __name__ == "__main__":
    unittest.main()
