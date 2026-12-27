"""Norway: reading a coupon, closing by the clock and the cadence of requests."""

import unittest
from datetime import timedelta

from nordic_data.sources import norsk_tipping
from tests.nordic_fixtures import (BEFORE_DATE, KICK, LIVE_INFO, SALE_STOP, Job, game, live_info,
                               z)
from totoplan_data.http import HttpError
from totoplan_data.report import Report

FRIDAY = SALE_STOP - timedelta(days=1)


def parse(g, day="SATURDAY"):
    report = Report()
    rounds, _, seen = norsk_tipping.parse_live_info(
        {"gameDays": [{"dayType": day, "game": g}]}, FRIDAY, report)
    return rounds, seen, report


class NormaliseTest(unittest.TestCase):
    def test_a_coupon_in_the_common_shape(self):
        rounds, _, _ = parse(game())
        r = rounds[0]
        self.assertEqual({k: r[k] for k in r if k != "matches"}, {
            "game": "tipping", "round_id": 70001, "kind": "saturday", "title": "Lørdagskupongen",
            "week": 9, "opens_at": None, "closes_at": "2027-03-06T14:55:00Z", "row_price": 1,
            "turnover": 201333, "carryover": None, "cancelled": False})
        self.assertEqual(len(r["matches"]), 12)
        self.assertEqual(r["matches"][0], {
            "no": 1, "home": "Arsenal", "away": "Brentford", "home_short": None, "away_short": None,
            "league": "ENG Championship", "kickoff": "2027-03-06T15:00:00Z",
            "play_pct": [45, 27, 28], "expert_pct": [40, 28, 32], "prob": None, "prob_src": None,
            "cancelled": False})

    def test_kind_and_title(self):
        for day, kind, title in (("MIDWEEK", "midweek", "Midtukekupongen"),
                                 ("SUNDAY", "sunday", "Søndagskupongen")):
            r = parse(game(day=day), day)[0][0]
            self.assertEqual((r["kind"], r["title"]), (kind, title))
        # without a day name the full-time game id decides
        r = parse(game(day="MIDWEEK"), None)[0][0]
        self.assertEqual(r["kind"], "midweek")

    def test_the_week_is_that_of_the_oslo_day(self):
        sunday_night = SALE_STOP + timedelta(days=1, hours=8, minutes=35)  # Sun 23:30Z
        self.assertEqual(parse(game(sale_stop=sunday_night))[0][0]["week"], 10)

    def test_percent_sums(self):
        for values, ok in (((33, 33, 31), True), ((34, 34, 35), True), ((33, 32, 31), False),
                           ((34, 35, 35), False), ((101, 0, 0), False), ((-1, 50, 51), False),
                           ((50.0, 25, 25), False), ((True, 50, 49), False), (("50", 25, 25), False)):
            g = game()
            row = dict(zip(("home", "draw", "away"), values))
            g["tips"]["fullTime"]["peoples"][0] = row
            g["tips"]["fullTime"]["expert"][1] = row
            ms = parse(g)[0][0]["matches"]
            self.assertEqual(ms[0]["play_pct"], list(values) if ok else None, values)
            self.assertEqual(ms[1]["expert_pct"], list(values) if ok else None, values)
            self.assertEqual(ms[0]["expert_pct"], [40, 28, 32])

    def test_percentages_of_another_length_are_not_placed(self):
        g = game()
        del g["tips"]["fullTime"]["peoples"][3]
        ms = parse(g)[0][0]["matches"]
        self.assertEqual({repr(m["play_pct"]) for m in ms}, {"None"})

    def test_matches_are_put_in_coupon_order(self):
        g = game()
        g["matches"].reverse()
        self.assertEqual(parse(g)[0][0]["matches"][0]["home"], "Arsenal")

    def test_an_incomplete_coupon_is_skipped_with_a_warning(self):
        def missing(g):
            del g["matches"][11]

        def eleven_and_a_double(g):
            g["matches"][11]["gameEngineSortingNumber"] = 1

        def blank_name(g):
            g["matches"][4]["teams"]["away"]["webName"] = "  "

        def no_kickoff(g):
            del g["matches"][4]["date"]

        def bad_stop(g):
            g["sales"]["fullTime"]["saleStopDate"] = "soon"

        for damage in (missing, eleven_and_a_double, blank_name, no_kickoff, bad_stop):
            g = game()
            damage(g)
            report = Report()
            rounds, _, seen = norsk_tipping.parse_live_info(
                live_info(g, game(70002, "SUNDAY")), FRIDAY, report)
            self.assertEqual([r["round_id"] for r in rounds], [70002], damage.__name__)
            self.assertTrue(report.warnings, damage.__name__)
            self.assertIn(70001, seen)  # it is there, so a stored one is not removed

    def test_an_answer_with_no_usable_coupon_is_a_failure(self):
        g = game()
        del g["matches"][11]
        with self.assertRaises(ValueError):
            parse(g)

    def test_withdrawn_match(self):
        g = game()
        g["matches"][2]["withdraws"]["fullTime"] = True
        self.assertTrue(parse(g)[0][0]["matches"][2]["cancelled"])

    def test_turnover(self):
        for amount, expected in (("74463.00", 74463), ("x", None), ("-5", None), ("nan", None)):
            self.assertEqual(parse(game(turnover=amount))[0][0]["turnover"], expected, amount)

    def test_a_day_without_a_coupon_and_rubbish(self):
        report = Report()
        self.assertEqual(norsk_tipping.parse_live_info(
            {"gameDays": [{"dayType": "SUNDAY"}]}, FRIDAY, report)[0], [])
        for bad in (None, [], {}, {"gameDays": 3}, "<html>"):
            with self.assertRaises(ValueError):
                norsk_tipping.parse_live_info(bad, FRIDAY, report)


class CloseByTheClockTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self)
        self.routes = {LIVE_INFO: live_info(game())}

    def test_open_then_closed_then_only_in_results(self):
        self.assertEqual(self.job.run(FRIDAY, self.routes), 0)
        self.assertEqual((self.job.round()["status"], self.job.round()["is_default"]),
                         ("open", True))
        self.job.run(SALE_STOP - timedelta(seconds=1), self.routes)
        self.assertEqual(self.job.round()["status"], "open")
        # the source no longer lists it (the next one took its place), the clock closes it
        later = {LIVE_INFO: live_info(game(70009, sale_stop=SALE_STOP + timedelta(days=7)))}
        self.job.run(SALE_STOP, later)
        self.assertEqual((self.job.round()["status"], self.job.round()["is_default"]),
                         ("closed", False))
        self.assertTrue(self.job.round(70009)["is_default"])
        self.job.run(SALE_STOP + timedelta(hours=3), later)
        self.assertIsNone(self.job.round())
        self.assertIsNotNone(self.job.round(name="results"))
        self.job.run(SALE_STOP + timedelta(days=35), {LIVE_INFO: live_info()})
        self.assertIsNone(self.job.round(name="results"))  # the 35 day limit

    def test_thirty_five_day_limit_edge(self):
        self.job.run(FRIDAY, self.routes)
        self.job.run(SALE_STOP + timedelta(days=35, seconds=-1), {LIVE_INFO: live_info()})
        self.assertIsNotNone(self.job.round(name="results"))

    def test_the_default_is_the_open_round_that_closes_first(self):
        sunday = game(70002, "SUNDAY", SALE_STOP + timedelta(days=1))
        midweek = game(70003, "MIDWEEK", SALE_STOP - timedelta(hours=2))
        self.job.run(FRIDAY, {LIVE_INFO: live_info(sunday, game(), midweek)})
        rounds = self.job.doc()["rounds"]
        self.assertEqual([r["round_id"] for r in rounds], [70003, 70001, 70002])
        self.assertEqual([r["is_default"] for r in rounds], [True, False, False])

    def test_an_open_round_replaced_by_another_of_its_day_goes_away(self):
        self.job.run(FRIDAY, self.routes)
        self.job.run(FRIDAY + timedelta(hours=1), {LIVE_INFO: live_info(game(70005))})
        self.assertEqual([r["round_id"] for r in self.job.doc()["rounds"]], [70005])
        self.assertIsNone(self.job.round(name="results"))


class CadenceTest(unittest.TestCase):
    """Which ticks send a request."""

    def setUp(self):
        self.job = Job(self)
        g = game()
        self.routes = {LIVE_INFO: live_info(g), BEFORE_DATE: game(60000)}

    def requests(self, now, routes=None):
        self.assertEqual(self.job.run(now, routes or self.routes), 0, self.job.log)
        return len(self.job.client.urls)

    def test_hourly_and_every_quarter_in_the_last_three_hours(self):
        start = SALE_STOP - timedelta(hours=5)
        self.assertEqual(self.requests(start), 1)
        for minutes, n in ((5, 0), (30, 0), (55, 0), (60, 1), (90, 0), (120, 1)):
            self.assertEqual(self.requests(start + timedelta(minutes=minutes)), n, minutes)
        hot = SALE_STOP - timedelta(hours=3)        # = start + 120 min
        for minutes, n in ((5, 0), (10, 0), (15, 1), (25, 0), (30, 1)):
            self.assertEqual(self.requests(hot + timedelta(minutes=minutes)), n, minutes)

    def test_force(self):
        self.requests(FRIDAY)
        self.job.run(FRIDAY + timedelta(minutes=1), self.routes, force=True)
        self.assertEqual(len(self.job.client.urls), 1)

    def test_every_tick_while_live(self):
        self.requests(FRIDAY)
        for minutes in (-5, 0, 5, 10, 90):
            self.assertGreaterEqual(self.requests(KICK + timedelta(minutes=minutes)), 1, minutes)
            self.assertLessEqual(len(self.job.client.urls), 3)
        self.assertTrue(any(BEFORE_DATE in u for u in self.job.client.urls))

    def test_after_the_last_kickoff_done_and_give_up(self):
        self.requests(FRIDAY)
        gone = {LIVE_INFO: live_info(), BEFORE_DATE: game(60000)}
        self.requests(SALE_STOP, gone)          # live-info says the round is no longer in it
        last = SALE_STOP + timedelta(minutes=155)

        def asked(at):
            self.assertEqual(self.job.run(at, gone), 0, self.job.log)
            return sum(BEFORE_DATE in u for u in self.job.client.urls)

        t = last + timedelta(hours=5)
        self.assertEqual(asked(t), 1)
        self.assertEqual(asked(t + timedelta(minutes=30)), 0)
        self.assertEqual(asked(t + timedelta(minutes=60)), 1)
        t = last + timedelta(hours=50)
        self.assertEqual(asked(t), 1)
        self.assertEqual(asked(t + timedelta(hours=5)), 0)
        self.assertEqual(asked(t + timedelta(hours=6)), 1)
        self.assertEqual(asked(last + timedelta(days=14, minutes=1)), 0)
        self.job.run(last + timedelta(days=14, minutes=2), gone, force=True)
        self.assertFalse(any(BEFORE_DATE in u for u in self.job.client.urls))

    def test_nothing_more_once_done(self):
        self.requests(FRIDAY)
        done = game(status="DONE")
        self.requests(KICK, {LIVE_INFO: live_info(), BEFORE_DATE: done})
        self.job.run(KICK + timedelta(minutes=5), {LIVE_INFO: live_info()}, force=True)
        self.assertFalse(any(BEFORE_DATE in u for u in self.job.client.urls))

    def test_the_date_asked_is_one_second_after_the_sale_stop(self):
        self.requests(FRIDAY)
        self.requests(KICK, {BEFORE_DATE: game(60000), LIVE_INFO: live_info()})
        self.assertIn("?date=2027-03-06T14:55:01.000Z",
                      [u for u in self.job.client.urls if BEFORE_DATE in u][0])
        self.assertTrue(all("PoolGamesSportInfo" in u for u in self.job.client.urls))

    def test_at_most_three_requests_with_many_rounds_in_play(self):
        games = [game(70001 + i, day, SALE_STOP + timedelta(minutes=i))
                 for i, day in enumerate(("SATURDAY", "SUNDAY", "MIDWEEK"))]
        self.requests(FRIDAY, {LIVE_INFO: live_info(*games)})
        asked = set()
        for i in range(4):
            self.assertLessEqual(self.requests(KICK + timedelta(minutes=10 + 5 * i), {
                LIVE_INFO: live_info(), BEFORE_DATE: game(60000)}), 3)
            asked.update(u for u in self.job.client.urls if BEFORE_DATE in u)
        self.assertEqual(len(asked), 3)     # every round gets its turn


class FailingSourceTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self)
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        self.before = self.job.doc()

    def test_old_values_stay(self):
        half = live_info(game())
        half["gameDays"][0]["game"]["matches"] = []
        for i, bad in enumerate((HttpError("HTTP 500"), TimeoutError("timed out"),
                                 ValueError("odd"), "<html>busy</html>", {"gameDays": None},
                                 [1], half)):
            now = FRIDAY + timedelta(hours=2 + i)
            self.assertEqual(self.job.run(now, {LIVE_INFO: bad}), 0, repr(bad))
            self.assertEqual(self.job.doc()["rounds"], self.before["rounds"], repr(bad))
            self.assertIn("WARNING", self.job.log)

    def test_no_heartbeat_while_the_source_fails(self):
        self.job.run(FRIDAY + timedelta(hours=7), {LIVE_INFO: HttpError("down")})
        self.assertEqual(self.job.doc()["generated_at"], self.before["generated_at"])

    def test_a_failure_is_retried_after_a_quarter(self):
        self.job.run(FRIDAY + timedelta(hours=2), {LIVE_INFO: HttpError("down")})
        self.job.run(FRIDAY + timedelta(hours=2, minutes=5), {LIVE_INFO: HttpError("down")})
        self.assertEqual(self.job.client.urls, [])
        self.job.run(FRIDAY + timedelta(hours=2, minutes=15), {LIVE_INFO: live_info(game())})
        self.assertEqual(len(self.job.client.urls), 1)

    def test_the_other_country_is_not_affected(self):
        self.job.configure({"no": {"data": "on", "source": "norsk_tipping"},
                            "fi": {"data": "on", "source": "manual"}})
        self.job.manual("fi", {"rounds": []})
        self.assertEqual(self.job.run(FRIDAY + timedelta(hours=2),
                                      {LIVE_INFO: RuntimeError("boom")}), 0)
        self.assertEqual(self.job.doc("fi")["data"], "on")
        self.assertEqual(self.job.doc()["rounds"], self.before["rounds"])


class HeartbeatAndStabilityTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self)
        self.routes = {LIVE_INFO: live_info(game(sale_stop=SALE_STOP + timedelta(days=3)))}
        self.job.run(FRIDAY, self.routes)

    def test_output_is_stable_when_only_the_clock_moves(self):
        first = self.job.text(), self.job.text(name="results")
        for hours in (1, 2, 3, 4, 5):
            self.job.run(FRIDAY + timedelta(hours=hours), self.routes)
            self.assertEqual((self.job.text(), self.job.text(name="results")), first)

    def test_heartbeat_after_six_hours(self):
        now = FRIDAY + timedelta(hours=6)
        self.job.run(now, self.routes)
        self.assertEqual(self.job.doc()["generated_at"], z(now))
        self.assertEqual(self.job.doc(name="results")["generated_at"], z(now))

    def test_next_check(self):
        self.assertEqual(self.job.doc()["next_check_after_s"], 900)
        self.job.run(SALE_STOP + timedelta(days=3, hours=-2), self.routes)
        self.assertEqual(self.job.doc()["next_check_after_s"], 300)

    def test_github_output(self):
        import os
        import tempfile
        from unittest import mock
        with tempfile.NamedTemporaryFile("r") as out, \
                mock.patch.dict(os.environ, {"GITHUB_OUTPUT": out.name}):
            self.job.run(FRIDAY + timedelta(hours=1), self.routes)
            self.job.run(FRIDAY + timedelta(hours=7), self.routes)
            self.assertEqual(out.read().split(), ["changed=false", "changed=true"])


if __name__ == "__main__":
    unittest.main()
