import unittest

from tests.helpers import NOW, load, op_matches
from totoplan_data.sources import dealers
from totoplan_data.sources.operator import parse_rounds


def m5(readings):
    return readings


class DealersTest(unittest.TestCase):
    def setUp(self):
        self.matches = op_matches(1550)
        self.m5 = self.matches[4].ext_id  # Galatasaray - Alanyaspor
        self.close = parse_rounds(load("op_rounds_2026.json"))[-1].close_local

    def test_iddaa_joins_by_event_no(self):
        r = dealers.parse_iddaa(load("dl_iddaa.json"), self.matches)
        self.assertEqual(r.program_no, 375)
        self.assertEqual(r.close_local, self.close)
        self.assertEqual(len(r.pct), 15)
        self.assertEqual(r.pct[self.m5], (88, 10, 2))

    def test_iddaa_skips_event_with_other_kickoff(self):
        d = load("dl_iddaa.json")
        d["data"]["events"][0]["eventDate"] = "2026-12-18T21:00:00"
        r = dealers.parse_iddaa(d, self.matches)
        self.assertNotIn(self.matches[0].ext_id, r.pct)
        self.assertEqual(len(r.pct), 14)

    def test_nesine_joins_by_bahiskod(self):
        r = dealers.parse_nesine(load("dl_nesine.json"), self.matches)
        self.assertEqual(r.program_no, 375)
        self.assertEqual(r.close_local, self.close)
        self.assertEqual(r.pct[self.m5], (85, 11, 4))

    def test_bilyoner_joins_event_id(self):
        r = dealers.parse_bilyoner(load("dl_bilyoner_active.json"),
                                   load("dl_bilyoner_ratio.json"), self.matches)
        self.assertEqual(r.program_no, 375)
        self.assertEqual(r.close_local, self.close)
        self.assertEqual(r.pct[self.m5], (87.4, 9.5, 3.1))

    def test_bilyoner_without_ratio_has_no_percentages(self):
        r = dealers.parse_bilyoner(load("dl_bilyoner_active.json"), None, self.matches)
        self.assertEqual(r.pct, {})

    def test_misli_uses_play_ratio_when_present(self):
        r = dealers.parse_misli(load("dl_misli.json"), self.matches)
        self.assertEqual(r.pct[self.m5], (85, 12, 3))
        d = load("dl_misli.json")
        del d["data"]["playRatio"]
        self.assertEqual(dealers.parse_misli(d, self.matches).pct, {})

    def test_mean_of_normalised_sources(self):
        raw = {dealers.IDDAA: load("dl_iddaa.json"), dealers.NESINE: load("dl_nesine.json"),
               dealers.BILYONER: load("dl_bilyoner_active.json"),
               dealers.MISLI: load("dl_misli.json")}
        rs = dealers.readings_for_round(raw, load("dl_bilyoner_ratio.json"),
                                        self.matches, self.close)
        self.assertEqual(len(rs), 4)
        out = dealers.combine(rs, self.matches)
        pct, n = out[self.m5]
        self.assertEqual(n, 4)
        # mean of 88 / 85 / 87.4 / 85 = 86.35 ; 10 / 11 / 9.5 / 12 = 10.625 ; 2 / 4 / 3.1 / 3 = 3.025
        self.assertAlmostEqual(pct[0], 86.35, delta=0.06)
        self.assertAlmostEqual(pct[1], 10.6, delta=0.06)
        self.assertAlmostEqual(pct[2], 3.0, delta=0.06)
        self.assertAlmostEqual(sum(pct), 100.0, delta=0.11)
        self.assertEqual(len(out), 15)

    def test_reading_of_another_programme_is_ignored(self):
        raw = {dealers.IDDAA: load("dl_iddaa.json")}
        other = self.close.replace(day=25)
        self.assertEqual(dealers.readings_for_round(raw, None, self.matches, other), [])

    def test_normalise_rejects_bad_triples(self):
        self.assertIsNone(dealers.normalise_triple((None, 10, 90)))
        self.assertIsNone(dealers.normalise_triple((50, 50, 50)))      # sums to 150
        self.assertIsNone(dealers.normalise_triple((-5, 50, 55)))
        t = dealers.normalise_triple((49, 30, 22))                     # sums to 101
        self.assertAlmostEqual(sum(t), 100.0)

    def test_dates_fallback_maps_close_to_number(self):
        class C:
            def get_json(self, url):
                return load("dl_iddaa_dates.json")
        d = dealers.fetch_iddaa_dates(C())
        from totoplan_data.timeutil import parse_local
        self.assertEqual(d[parse_local("2026-12-11T19:55:00")], 374)

    def test_failing_source_is_only_a_warning(self):
        from tests.helpers import FakeClient
        warnings = []
        raw = dealers.fetch_active(FakeClient(fail=["nesine.com"]), warnings)
        self.assertIsNone(raw[dealers.NESINE])
        self.assertIsNotNone(raw[dealers.IDDAA])
        self.assertEqual(len(warnings), 1)


if __name__ == "__main__":
    unittest.main()
