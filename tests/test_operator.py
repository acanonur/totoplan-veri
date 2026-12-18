import unittest
from datetime import timedelta

from tests.helpers import NOW, load, op_matches
from totoplan_data.sources import operator
from totoplan_data.timeutil import iso_z


class OperatorTest(unittest.TestCase):
    def test_years_newest_first(self):
        years = operator.parse_years(load("op_years.json"))
        self.assertEqual(years[0], "2026/2027")
        self.assertEqual(years[1], "2025/2026")

    def test_years_to_query_depends_on_season_end(self):
        years = ["2026/2027", "2025/2026"]
        dec = NOW
        jul = NOW.replace(month=7)
        self.assertEqual(operator.years_to_query(years, dec), ["2026/2027"])
        self.assertEqual(operator.years_to_query(years, jul), ["2026/2027", "2025/2026"])

    def test_rounds_week_title_and_utc_close(self):
        rounds = operator.parse_rounds(load("op_rounds_2026.json"))
        last = rounds[-1]
        self.assertEqual(last.id, 1550)
        self.assertEqual(last.week, 23)
        self.assertEqual(last.title, "23. Oyun Programı")
        self.assertEqual(last.season, "2026-2027")
        # 19:55 Turkey time is 16:55 UTC.
        self.assertEqual(iso_z(last.close_local), "2026-12-18T16:55:00Z")
        self.assertEqual(rounds, sorted(rounds, key=lambda r: r.close_local))

    def test_week_parsing(self):
        self.assertEqual(operator.parse_week("17. Hafta"), 17)
        self.assertEqual(operator.parse_week("23. Oyun Programı"), 23)
        self.assertIsNone(operator.parse_week("Özel Program"))

    def test_select_rounds_keeps_open_and_last_48h(self):
        rounds = operator.parse_rounds(load("op_rounds_2026.json"))
        sel = operator.select_rounds(rounds, NOW)
        self.assertEqual([r.id for r in sel], [1550])
        # 36 h after the Dec 11 close, that round is still kept.
        later = rounds[-2].closes_at + timedelta(hours=36)
        self.assertEqual([r.id for r in operator.select_rounds(rounds, later)], [1549, 1550])

    def test_matches_order_and_times(self):
        ms = op_matches(1550)
        self.assertEqual(len(ms), 15)
        self.assertEqual([m.no for m in ms], list(range(1, 16)))
        self.assertEqual(ms[0].ext_id, 3387115)
        self.assertEqual(ms[0].home, "Amed Sportif Faaliyetler")
        self.assertEqual(iso_z(ms[0].kickoff), "2026-12-18T17:00:00Z")  # 20:00 local
        self.assertEqual(ms[0].league, "Süper Lig")
        self.assertEqual(ms[9].league, "Bundesliga")
        self.assertEqual(ms[11].league, "Premier League")
        self.assertEqual(ms[13].league, "Serie A")

    def test_unknown_tournament_gives_no_league(self):
        ms = op_matches(1550)
        ms[0].tournament_id = 9999
        self.assertIsNone(ms[0].league)

    def test_program_number_from_logo(self):
        self.assertEqual(operator.program_no_from_logo(
            "https://webapi.sportoto.gov.tr/TeamsLogo/375/1_53.png"), 375)
        self.assertIsNone(operator.program_no_from_logo(""))
        self.assertEqual(operator.agreed_program_no(op_matches(1550)), 375)
        ms = op_matches(1550)
        ms[3].logo_program_no = 376
        self.assertIsNone(operator.agreed_program_no(ms))

    def test_close_is_five_minutes_before_first_kickoff(self):
        rounds = {r.id: r for r in operator.parse_rounds(load("op_rounds_2026.json"))}
        self.assertIsNone(operator.check_close(rounds[1550], op_matches(1550)))
        rounds[1550].close_local += timedelta(minutes=30)
        self.assertIn("first kick-off", operator.check_close(rounds[1550], op_matches(1550)))

    def test_results(self):
        res = load("op_results.json")
        r = operator.parse_result(res["1549"])
        self.assertEqual(r.tiers[15], (56, 3008700.48))
        self.assertEqual(r.tiers[12], (101015, 330.38))
        self.assertIsNone(operator.parse_result(res["1550"]))  # open round: null

    def test_all_zero_result_is_not_settled(self):
        obj = {w + k: 0 for w in ("fifteen", "fourteen", "thirteen", "twelve")
               for k in ("WinCount", "WinPrize")}
        obj["gameRoundCloseDate"] = "2026-03-01T20:00:00"
        self.assertIsNone(operator.parse_result({"isSucceed": True, "object": obj}))

    def test_wrapper_failure_is_an_error(self):
        with self.assertRaises(operator.OperatorError):
            operator.unwrap({"isSucceed": False, "object": None})
        with self.assertRaises(operator.OperatorError):
            operator.unwrap([])

    def test_result_ids_are_zero_so_we_map_by_request(self):
        res = load("op_results.json")
        self.assertEqual(res["1549"]["object"]["gameRoundId"], 0)  # why we map by request Id


if __name__ == "__main__":
    unittest.main()
