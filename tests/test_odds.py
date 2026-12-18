import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from tests.helpers import FakeClient, load, op_matches
from totoplan_data.report import Report
from totoplan_data.sources import odds
from totoplan_data.teammap import TeamMap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MarginTest(unittest.TestCase):
    def test_no_margin_is_unchanged(self):
        p = odds.power_probs((2.0, 4.0, 4.0))
        for got, want in zip(p, (0.5, 0.25, 0.25)):
            self.assertAlmostEqual(got, want, places=9)

    def test_symmetric_line(self):
        p = odds.power_probs((2.7, 2.7, 2.7))
        for x in p:
            self.assertAlmostEqual(x, 1 / 3, places=9)

    def test_hand_computed_values(self):
        # Solved separately with 40-digit decimals (bisection on k).
        p = odds.power_probs((1.07, 6.77, 11.2))
        for got, want in zip(p, (0.906765, 0.062879, 0.030356)):
            self.assertAlmostEqual(got, want, places=5)
        p = odds.power_probs((2.47, 3.05, 2.28))
        for got, want in zip(p, (0.347281, 0.271355, 0.381365)):
            self.assertAlmostEqual(got, want, places=5)

    def test_sum_is_one_and_longshot_loses_more_than_proportional(self):
        line = (1.3, 4.5, 9.0)
        p = odds.power_probs(line)
        self.assertAlmostEqual(sum(p), 1.0, places=9)
        inv = [1 / o for o in line]
        prop = [x / sum(inv) for x in inv]
        self.assertGreater(p[0], prop[0])   # favourite
        self.assertLess(p[2], prop[2])      # longshot

    def test_line_hygiene(self):
        self.assertTrue(odds.line_ok((2.0, 3.4, 3.8)))
        self.assertFalse(odds.line_ok((1.0, 8.79, 17.15)))     # placeholder 1.00
        self.assertFalse(odds.line_ok((1.01, 8.0, 17.0)))      # <= 1.01
        self.assertFalse(odds.line_ok((3.0, 6.0, 7.0)))        # overround below 1.00
        self.assertFalse(odds.line_ok((1.5, 2.0, 2.0)))        # overround above 1.40
        self.assertFalse(odds.line_ok((2.0, None, 3.0)))


class ProvidersTest(unittest.TestCase):
    def test_iddaa_event_id_equals_external_match_id(self):
        events = odds.parse_iddaa(load("odds_iddaa.json"))
        ids = {e.event_id for e in events}
        for m in op_matches(1550):
            self.assertIn(m.ext_id, ids)

    def test_iddaa_prices_use_odd_and_order_1_0_2(self):
        ev = {e.event_id: e for e in odds.parse_iddaa(load("odds_iddaa.json"))}
        self.assertEqual(ev[3392719].prices_1x2, (1.07, 6.77, 11.2))
        self.assertEqual(ev[3392719].home, "Galatasaray")

    def test_odds_api_consensus_is_fair_and_hides_raw_prices(self):
        evs = odds.parse_odds_api(load("odds_api_sample.json"))
        self.assertEqual(len(evs), 1)            # the 1.01 line is rejected
        e = evs[0]
        self.assertIsNone(e.event_id)
        self.assertAlmostEqual(odds.overround(e.prices_1x2), 1.0, places=6)
        self.assertGreater(1 / e.prices_1x2[0], 0.55)   # Liverpool favourite

    def test_fill_by_id_with_no_name_matching(self):
        ctx = Report()
        found = odds.fill_probs(FakeClient(), op_matches(1550),
                                [odds.IddaaSportsbook()],
                                TeamMap(), ctx)
        self.assertEqual(len(found), 15)
        self.assertTrue(all(v[1] == "iddaa" for v in found.values()))
        p, _ = found[3392719]
        self.assertAlmostEqual(sum(p), 1.0, delta=0.001)
        self.assertAlmostEqual(p[0], 0.9068, places=3)

    def test_degenerate_line_is_skipped(self):
        ev = odds.parse_iddaa(load("odds_iddaa.json"))
        bad = [e for e in ev if e.event_id == 1][0]
        self.assertFalse(odds.line_ok(bad.prices_1x2))

    def test_without_odds_api_key_iddaa_failure_leaves_matches_unfilled(self):
        # No backup source is left: the pipeline then falls back to the play percentages.
        ctx = Report()
        found = odds.fill_probs(FakeClient(fail=["sportsbookv2.iddaa.com"]), op_matches(1550),
                                odds.provider_list({}), TeamMap(), ctx)
        self.assertEqual(found, {})
        self.assertTrue(any("iddaa failed" in w for w in ctx.warnings))

    def test_odds_api_fills_only_what_is_missing_using_names(self):
        tm = TeamMap.load(os.path.join(ROOT, "team_map.json"))
        client = FakeClient(
            fail=["sportsbookv2.iddaa.com"],
            overrides={})
        sample = load("odds_api_sample.json")
        client.routes = dict(client.routes)

        class Api(odds.TheOddsApi):
            def fetch(self, c, matches, ctx):
                return odds.parse_odds_api(sample)

        ms = [m for m in op_matches(1550) if m.home == "Liverpool"]
        found = odds.fill_probs(client, ms, [odds.IddaaSportsbook(), Api("KEY")], tm, Report())
        self.assertEqual(list(found.values())[0][1], "oddsapi")

    def test_provider_list_adds_odds_api_only_with_key(self):
        self.assertEqual([p.name for p in odds.provider_list({})], ["iddaa"])
        names = [p.name for p in odds.provider_list({"ODDS_API_KEY": "x"})]
        self.assertEqual(names, ["iddaa", "oddsapi"])


if __name__ == "__main__":
    unittest.main()
