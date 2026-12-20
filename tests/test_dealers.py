import unittest
from dataclasses import replace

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

    def test_weighted_mean_of_normalised_sources(self):
        raw = {dealers.IDDAA: load("dl_iddaa.json"), dealers.NESINE: load("dl_nesine.json"),
               dealers.BILYONER: load("dl_bilyoner_active.json"),
               dealers.MISLI: load("dl_misli.json")}
        rs = dealers.readings_for_round(raw, load("dl_bilyoner_ratio.json"),
                                        self.matches, self.close)
        self.assertEqual(len(rs), 4)
        out = dealers.combine(rs, self.matches)
        pct, n = out[self.m5]
        self.assertEqual(n, 4)
        # weights iddaa .15, nesine .55, bilyoner .20, misli .10:
        # 88/85/87.4/85 -> 85.93 ; 10/11/9.5/12 -> 10.65 ; 2/4/3.1/3 -> 3.42
        self.assertAlmostEqual(pct[0], 85.93, delta=0.06)
        self.assertAlmostEqual(pct[1], 10.65, delta=0.06)
        self.assertAlmostEqual(pct[2], 3.42, delta=0.06)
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


def _epoch_ms(dt):
    return int(dt.timestamp() * 1000)


def _wk(matches):
    """Synthetic early-week payloads (ids 0/null) for the four sources."""
    nes = {"d": {"pNo": 376, "programStartDate": "2026-12-26T15:25:00+03:00",
                 "gamesStartDate": "2026-12-20T10:00:00+03:00", "matches": [
        {"matchNo": m.no, "bahiskod": 0, "eventDateEpoch": _epoch_ms(m.kickoff_local),
         "eventDate": m.kickoff_local.strftime("%d.%m.%Y"),
         "eventTime": m.kickoff_local.strftime("%H:%M"),
         "homeTeam": m.home, "awayTeam": m.away, "name": m.home + "-" + m.away,
         "percentage1": 50 + m.no, "percentage0": 30, "percentage2": 20 - m.no}
        for m in matches]}}
    bil = {"gameCycleEntityModel": {"gcNo": 376, "payinEndDate": "2026-12-26T15:25:00",
                                    "eventVOs": [
        {"eventNo": m.no, "eventId": None, "substEventNo": None,
         "eventDate": m.kickoff_local.strftime("%Y-%m-%dT%H:%M:%S.000+03:00"),
         "eventDescription": m.home + "-" + m.away} for m in matches]}}
    ratio = {"playRatioList": [{"gcNo": 376, "eventNo": m.no, "count_1": 50 + m.no,
                                "count_0": 30.0, "count_2": 20.0 - m.no} for m in matches]}
    mis = {"data": {"draw": {"drawNumber": 376, "endDate": _epoch_ms(matches[0].kickoff_local),
                             "events": [{"no": m.no, "sgId": None, "date": _epoch_ms(m.kickoff_local),
                                         "name": m.home + " - " + m.away} for m in matches]},
                    "playRatio": {"events": [{"no": m.no, "selections": [
                        {"name": "1", "ratio": 50 + m.no}, {"name": "0", "ratio": 30},
                        {"name": "2", "ratio": 20 - m.no}]} for m in matches]}}}
    return nes, bil, ratio, mis


def _idd(matches):
    """Synthetic iddaa payload (no ids)."""
    return {"data": {"gameCycleNo": 375, "payinEndDate": "2026-12-18T20:00:00", "events": [
        {"eventNo": m.no, "eventName": m.home + "-" + m.away,
         "eventDate": m.kickoff_local.strftime("%Y-%m-%dT%H:%M:%S"),
         "homePercentage": 40 + m.no, "drawPercentage": 30, "awayPercentage": 30 - m.no}
        for m in matches]}}


class OrderJoinTest(unittest.TestCase):
    def setUp(self):
        self.matches = op_matches(1550)
        self.nes, self.bil, self.ratio, self.mis = _wk(self.matches)
        self.idd = _idd(self.matches)

    def parse_all(self):
        return [dealers.parse_nesine(self.nes, self.matches),
                dealers.parse_bilyoner(self.bil, self.ratio, self.matches),
                dealers.parse_misli(self.mis, self.matches)]

    def test_all_join_by_order_when_ids_are_empty(self):
        for r in self.parse_all():
            self.assertEqual(len(r.pct), 15, r.source)
            self.assertEqual(r.notes, [])
        self.assertEqual(self.parse_all()[0].pct[self.matches[2].ext_id], (53, 30, 17))

    def test_iddaa_note_for_other_kickoff(self):
        d = load("dl_iddaa.json")
        d["data"]["events"][0]["eventDate"] = "2026-12-18T21:00:00"
        r = dealers.parse_iddaa(d, self.matches)
        self.assertEqual(r.notes, ["iddaa event 1: kick-off differs"])

    def test_kickoff_differs_is_skipped(self):
        self.nes["d"]["matches"][0]["eventDateEpoch"] += 3600 * 1000
        self.bil["gameCycleEntityModel"]["eventVOs"][0]["eventDate"] = "2026-12-01T10:00:00.000+03:00"
        self.mis["data"]["draw"]["events"][0]["date"] += 3600 * 1000
        for r in self.parse_all():
            self.assertEqual(len(r.pct), 14, r.source)
            self.assertEqual(r.notes, ["%s event 1: kick-off differs" % r.source])

    def test_nesine_falls_back_to_date_and_time(self):
        for e in self.nes["d"]["matches"]:
            del e["eventDateEpoch"]
        self.assertEqual(len(dealers.parse_nesine(self.nes, self.matches).pct), 15)

    def all_sources(self):
        """Parse the four sources from the current synthetic payloads."""
        return self.parse_all() + [dealers.parse_iddaa(self.idd, self.matches)]

    def test_no_kickoff_is_rejected_in_every_source(self):
        for e in self.nes["d"]["matches"]:
            e["eventDateEpoch"] = None
            e["eventDate"] = None
        for e in self.bil["gameCycleEntityModel"]["eventVOs"]:
            e["eventDate"] = None
        for e in self.mis["data"]["draw"]["events"]:
            e["date"] = None
        for e in self.idd["data"]["events"]:
            e["eventDate"] = None
        for r in self.all_sources():
            self.assertEqual(r.pct, {}, r.source)
            self.assertEqual(len(r.notes), 15, r.source)

    def swap_first_two_names(self):
        a, b = self.nes["d"]["matches"][:2]
        for k in ("homeTeam", "awayTeam", "name"):
            a[k], b[k] = b[k], a[k]
        for rows, key in ((self.bil["gameCycleEntityModel"]["eventVOs"], "eventDescription"),
                          (self.mis["data"]["draw"]["events"], "name"),
                          (self.idd["data"]["events"], "eventName")):
            rows[0][key], rows[1][key] = rows[1][key], rows[0][key]

    def test_swapped_matches_with_same_kickoff_are_skipped(self):
        self.assertEqual(self.matches[0].kickoff_local, self.matches[1].kickoff_local)
        self.swap_first_two_names()
        for r in self.all_sources():
            self.assertEqual(len(r.pct), 13, r.source)
            self.assertEqual(r.notes, ["%s event 1: teams differ" % r.source,
                                       "%s event 2: teams differ" % r.source])

    def test_swapped_matches_that_share_a_word_are_skipped(self):
        ms = [replace(self.matches[0], home="Manchester City", away="Everton"),
              replace(self.matches[1], home="Fulham", away="Manchester United")] + self.matches[2:]
        self.nes, self.bil, self.ratio, self.mis = _wk(ms)
        self.idd = _idd(ms)
        self.matches = ms
        for r in self.all_sources():  # the right order joins
            self.assertEqual(len(r.pct), 15, r.source)
        self.swap_first_two_names()
        for r in self.all_sources():
            self.assertEqual(len(r.pct), 13, r.source)
            self.assertEqual(len(r.notes), 2, r.source)

    def test_spelling_variants_still_join(self):
        m1 = self.matches[0]
        ev = self.nes["d"]["matches"]
        ev[0].update(homeTeam="Rams " + m1.home.upper() + " FK", awayTeam="X " + m1.away, name="")
        ev[1].update(homeTeam="Kasimpasa", awayTeam="Fenerbahce", name="")  # ASCII for the Turkish letters
        ev[2].update(homeTeam="Nobody Here", awayTeam="Ikas Eyupspor", name="")  # only one side shares
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertEqual(len(r.pct), 15)
        self.assertEqual(r.notes, [])

    def test_generic_words_do_not_count(self):
        self.assertEqual(dealers._words("FC United Spor Sportif Club"), set())
        self.assertEqual(dealers._words("Başakşehir FK"), {"basaksehir"})
        self.assertEqual(dealers._words("Göztepe A.Ş."), {"goztepe"})
        self.assertEqual(dealers._words("Kasımpaşa"), {"kasimpasa"})  # dotless ı
        self.assertEqual(dealers._words("İSTANBUL Başakşehir"), {"istanbul", "basaksehir"})

    def test_a_tie_with_a_same_kickoff_rival_is_rejected(self):
        ms = [replace(self.matches[0], home="Alpha Rovers", away="Beta"),
              replace(self.matches[1], home="Alpha Wanderers", away="Gamma")] + self.matches[2:]
        self.nes, _, _, _ = _wk(ms)
        self.nes["d"]["matches"][0].update(homeTeam="Alpha Town", awayTeam="", name="")
        r = dealers.parse_nesine(self.nes, ms)
        self.assertNotIn(ms[0].ext_id, r.pct)  # 'alpha' fits match 2 as well as match 1
        self.assertEqual(r.notes, ["nesine event 1: teams differ"])

    def test_unrelated_names_at_a_unique_kickoff_are_rejected(self):
        i = next(i for i, m in enumerate(self.matches)
                 if sum(o.kickoff_local == m.kickoff_local for o in self.matches) == 1)
        self.nes["d"]["matches"][i].update(homeTeam="Nobody", awayTeam="Somebody", name="")
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertNotIn(self.matches[i].ext_id, r.pct)
        self.assertEqual(r.notes, ["nesine event %d: teams differ" % self.matches[i].no])

    def test_nesine_uses_the_event_name_without_team_fields(self):
        m1, m2 = self.matches[0], self.matches[1]
        ev = self.nes["d"]["matches"]
        ev[0].update(homeTeam=None, awayTeam="", name=m1.home + "-" + m1.away)
        ev[1].update(homeTeam=None, awayTeam=None, name=m1.home + "-" + m1.away)  # match 1's name
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertIn(m1.ext_id, r.pct)
        self.assertNotIn(m2.ext_id, r.pct)
        self.assertEqual(r.notes, ["nesine event 2: teams differ"])

    def test_known_id_wins_at_another_order(self):
        e = self.nes["d"]["matches"][0]  # keeps matchNo 1, kick-off and names of match 1
        e["bahiskod"] = self.matches[5].ext_id
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertEqual(r.pct[self.matches[5].ext_id], (51, 30, 19))  # not overwritten by event 6
        self.assertNotIn(self.matches[0].ext_id, r.pct)
        self.assertEqual(r.notes, ["nesine event 6: match already joined"])

    def test_unknown_id_is_rejected_not_joined_by_order(self):
        self.nes["d"]["matches"][0]["bahiskod"] = 424242
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertNotIn(self.matches[0].ext_id, r.pct)
        self.assertEqual(r.notes, ["nesine event 1: unknown id"])

    def test_weighted_mean_of_four_order_joined_sources(self):
        self.nes["d"]["matches"][0].update(percentage1=60, percentage0=30, percentage2=10)
        self.ratio["playRatioList"][0].update(count_1=50, count_0=30.0, count_2=20.0)
        self.mis["data"]["playRatio"]["events"][0]["selections"] = [
            {"name": "1", "ratio": 40}, {"name": "0", "ratio": 30}, {"name": "2", "ratio": 30}]
        self.idd["data"]["events"][0].update(homePercentage=50, drawPercentage=20, awayPercentage=30)
        out = dealers.combine(self.all_sources(), self.matches)
        pct, n = out[self.matches[0].ext_id]
        self.assertEqual(n, 4)
        # iddaa .15 [50,20,30], nesine .55 [60,30,10], bilyoner .20 [50,30,20], misli .10 [40,30,30]
        self.assertEqual(pct, (54.5, 28.5, 17.0))

    def test_misli_play_ratio_of_another_draw_is_ignored(self):
        self.mis["data"]["playRatio"]["drawNumber"] = 375
        r = dealers.parse_misli(self.mis, self.matches)
        self.assertEqual(r.pct, {})
        self.assertEqual(r.notes, ["misli play ratio is for draw 375"])

    def test_event_without_a_match_is_noted(self):
        self.nes["d"]["matches"][0]["matchNo"] = 16
        r = dealers.parse_nesine(self.nes, self.matches)
        self.assertEqual(r.notes, ["nesine event 16: no such match"])

    def test_bad_field_types_drop_the_event_not_the_run(self):
        e = self.nes["d"]["matches"]
        e[0]["eventDateEpoch"] = "1797613200000"
        e[1]["eventDateEpoch"] = 0  # counts as missing: falls back to date + time
        e[2].update(eventDateEpoch=None, eventTime=5)
        e[3]["homeTeam"] = {"x": 1}
        self.bil["gameCycleEntityModel"]["eventVOs"][0]["eventDescription"] = 5
        self.mis["data"]["draw"]["events"][0]["date"] = "oops"
        self.mis["data"]["draw"]["events"][1]["name"] = ["a"]
        self.idd["data"]["events"][0]["eventName"] = 7
        for r in self.all_sources():
            self.assertGreaterEqual(len(r.pct), 12, r.source)
        self.assertIn(self.matches[1].ext_id, dealers.parse_nesine(self.nes, self.matches).pct)

    def test_a_crashing_parser_is_only_a_warning(self):
        warnings = []
        raw = {dealers.NESINE: {"d": {"programStartDate": "2026-12-26T15:25:00+03:00",
                                      "matches": ["junk"]}}}
        self.assertEqual(dealers.readings_for_round(raw, None, self.matches, None, warnings), [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("source nesine parse failed", warnings[0])


class CombineWeightsTest(unittest.TestCase):
    """combine() with synthetic readings."""

    class M:
        ext_id = 7

    def rd(self, source, triple):
        return dealers.Reading(source, None, None, {7: triple} if triple else {})

    def combine(self, *readings):
        return dealers.combine(list(readings), [self.M()]).get(7)

    def test_weights_sum_to_one_and_cover_all_sources(self):
        self.assertAlmostEqual(sum(dealers.VOLUME_WEIGHTS.values()), 1.0)
        class Offline:
            def get_json(self, url):
                raise OSError("offline")

        read = set(dealers.fetch_active(Offline(), []))
        self.assertEqual(set(dealers.VOLUME_WEIGHTS), read)
        self.assertEqual(dealers.DEFAULT_WEIGHT, min(dealers.VOLUME_WEIGHTS.values()))

    def test_equal_triples_give_the_same_triple(self):
        out = self.combine(self.rd("nesine", (50, 30, 20)), self.rd("misli", (50, 30, 20)),
                           self.rd("iddaa", (50, 30, 20)))
        self.assertEqual(out, ((50.0, 30.0, 20.0), 3))

    def test_two_sources_by_hand(self):
        out = self.combine(self.rd("nesine", (60, 30, 10)), self.rd("misli", (20, 40, 40)))
        # (0.55*60+0.10*20)/0.65 = 53.846 ; (16.5+4)/0.65 = 31.538 ; (5.5+4)/0.65 = 14.615
        self.assertEqual(out, ((53.8, 31.5, 14.6), 2))

    def test_missing_source_is_renormalised(self):
        a = self.combine(self.rd("nesine", (60, 30, 10)), self.rd("bilyoner", (40, 40, 20)),
                         self.rd("misli", None))
        # (0.55*60+0.20*40)/0.75 = 54.667 ; (16.5+8)/0.75 = 32.667 ; (5.5+4)/0.75 = 12.667
        self.assertEqual(a, ((54.7, 32.7, 12.7), 2))

    def test_unknown_source_gets_smallest_weight(self):
        out = self.combine(self.rd("nesine", (60, 30, 10)), self.rd("zzz", (20, 40, 40)))
        same = self.combine(self.rd("nesine", (60, 30, 10)), self.rd("misli", (20, 40, 40)))
        self.assertEqual(out, same)


if __name__ == "__main__":
    unittest.main()
