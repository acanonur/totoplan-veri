import copy
import os
import unittest
from datetime import datetime, timezone

from tests.helpers import NOW, load, op_matches
from totoplan_data import build, validate
from totoplan_data.sources import operator
from totoplan_data.teammap import TeamMap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TM = TeamMap.load(os.path.join(ROOT, "team_map.json"))


def make_bulletin(**kw):
    rnd = operator.parse_rounds(load("op_rounds_2026.json"))[-1]
    ms = op_matches(1550)
    pct = {m.ext_id: ((50.0, 30.0, 20.0), 3) for m in ms}
    odds = {m.ext_id: {"prob": [0.6, 0.25, 0.15], "src": "odds"} for m in ms}
    args = dict(pct_by_ext=pct, pct_at="2026-12-17T11:00:00Z", odds_by_ext=odds,
                odds_at="2026-12-17T09:00:00Z", turnover=100000000, carryover=0.0,
                opens_at=None)
    args.update(kw)
    return build.build_bulletin(rnd, ms, 375, TM, **args)


class BuildTest(unittest.TestCase):
    def test_value_is_prob_over_play_share(self):
        self.assertEqual(build.compute_value([0.6, 0.25, 0.15], (50.0, 30.0, 20.0)),
                         [1.2, 0.83, 0.75])

    def test_value_survives_zero_percent(self):
        v = build.compute_value([0.5, 0.3, 0.2], (100.0, 0.0, 0.0))
        self.assertTrue(all(x == x and x < 1e6 for x in v))

    def test_without_odds_there_is_no_probability(self):
        # The play percentages are not odds: no crowd estimate is published as prob.
        b = make_bulletin(odds_by_ext={})
        m = b["matches"][0]
        self.assertEqual(m["play_pct"], [50.0, 30.0, 20.0])
        self.assertIsNone(m["prob"])
        self.assertIsNone(m["prob_src"])
        self.assertIsNone(m["value"])
        self.assertIsNone(b["odds_at"])

    def test_zero_play_share_without_odds_stays_valid(self):
        b = make_bulletin(odds_by_ext={}, pct_by_ext={
            m.ext_id: ((50.0, 0.0, 50.0), 3) for m in op_matches(1550)})
        for m in b["matches"]:
            self.assertIsNone(m["prob"])
            self.assertIsNone(m["value"])
        doc = build.build_document(build.finalize([b], NOW), NOW, 900)
        self.assertEqual(validate.validate(doc), [])

    def test_odds_give_prob_and_value(self):
        m = make_bulletin()["matches"][0]
        self.assertEqual(m["prob_src"], "odds")
        self.assertEqual(m["prob"], [0.6, 0.25, 0.15])
        self.assertEqual(m["play_pct_sources"], 3)

    def test_no_percentages_no_probability(self):
        b = make_bulletin(pct_by_ext={}, odds_by_ext={}, pct_at=None)
        m = b["matches"][0]
        self.assertIsNone(m["play_pct"])
        self.assertIsNone(m["prob"])
        self.assertIsNone(m["value"])

    def test_fields_of_the_schema(self):
        b = make_bulletin()
        self.assertEqual(b["id"], "sportoto-375")
        self.assertEqual(b["week"], 23)
        self.assertEqual(b["closes_at"], "2026-12-18T16:55:00Z")
        m = b["matches"][0]
        self.assertEqual(m["kickoff"], "2026-12-18T17:00:00Z")
        self.assertEqual(m["home_short"], "Amed")
        self.assertEqual(m["league"], "Süper Lig")
        self.assertFalse(m["cancelled"])

    def test_finalize_sorts_defaults_and_closes(self):
        a, b = make_bulletin(), make_bulletin()
        a["program_no"], a["id"], a["closes_at"] = 374, "sportoto-374", "2026-12-11T16:55:00Z"
        b["program_no"], b["id"] = 375, "sportoto-375"
        c = copy.deepcopy(b)
        c["program_no"], c["id"], c["closes_at"] = 376, "sportoto-376", "2026-12-22T16:55:00Z"
        out = build.finalize([c, b, a], NOW)
        self.assertEqual([x["program_no"] for x in out], [374, 375, 376])
        self.assertEqual([x["status"] for x in out], ["closed", "open", "open"])
        self.assertEqual([x["is_default"] for x in out], [False, True, False])

    def test_finalize_caps_at_four_dropping_oldest_closed(self):
        bs = []
        for i in range(6):
            b = make_bulletin()
            b["program_no"], b["id"] = 370 + i, "sportoto-%d" % (370 + i)
            b["closes_at"] = "2026-12-%02dT10:00:00Z" % (10 + i * 2)
            bs.append(b)
        out = build.finalize(bs, datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
        self.assertEqual(len(out), 4)
        self.assertEqual([x["status"] for x in out], ["closed", "closed", "open", "open"])
        self.assertEqual(out[0]["program_no"], 372)   # the two oldest closed ones are gone

    def test_hash_ignores_generated_at_only(self):
        b = make_bulletin()
        d1 = build.build_document([b], NOW, 900)
        d2 = build.build_document([b], NOW.replace(hour=13), 900)
        self.assertNotEqual(d1["generated_at"], d2["generated_at"])
        self.assertEqual(build.content_hash(d1), build.content_hash(d2))
        b2 = copy.deepcopy(b)
        b2["matches"][0]["play_pct"] = [51.0, 29.0, 20.0]
        self.assertNotEqual(build.content_hash(d1),
                            build.content_hash(build.build_document([b2], NOW, 900)))

    def test_document_is_valid_and_compact(self):
        doc = build.build_document(build.finalize([make_bulletin()], NOW), NOW, 900)
        self.assertEqual(validate.validate(doc), [])
        text = build.dumps(doc)
        self.assertNotIn(", ", text.replace("Faaliyetler, ", ""))   # compact separators
        self.assertIn("Süper Lig", text)                            # not escaped
        self.assertLess(len(text.encode("utf-8")), 60_000)

    def test_no_dealer_or_bookmaker_names_in_the_feed(self):
        text = build.dumps(build.build_document(build.finalize([make_bulletin()], NOW), NOW, 900)).lower()
        for word in ("nesine", "bilyoner", "misli", "iddaa", "birebin", "oley", "pinnacle"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
