"""Norway: reading a coupon, closing by the clock and the cadence of requests."""

import unittest
from datetime import datetime, timedelta
from unittest import mock

from nordic_data.sources import norsk_tipping
from tests.nordic_fixtures import (BEFORE_DATE, KICK, LIVE_INFO, SALE_STOP, Job, finished, game,
                               live_info, local, set_score, z)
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

    def test_new_year_and_summer_time(self):
        for sale_stop, closes, week in (
                ("2027-01-02T15:55:00+01:00", "2027-01-02T14:55:00Z", 53),
                ("2027-01-03T14:55:00+01:00", "2027-01-03T13:55:00Z", 53),
                ("2027-01-04T00:25:00+01:00", "2027-01-03T23:25:00Z", 1),
                ("2027-06-19T15:55:00+02:00", "2027-06-19T13:55:00Z", 24),
                ("2027-03-28T14:55:00+02:00", "2027-03-28T12:55:00Z", 12)):    # the clock changed
            g = game()
            g["sales"]["fullTime"]["saleStopDate"] = sale_stop
            r = parse(g)[0][0]
            self.assertEqual((r["closes_at"], r["week"]), (closes, week))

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

    def test_percentages_belong_to_the_place_in_the_answer(self):
        """Row 1 is that of the match that stands first, whatever its number is."""
        g = game()
        g["matches"].reverse()
        g["tips"]["fullTime"]["peoples"][0] = {"home": 10, "draw": 20, "away": 70}
        ms = parse(g)[0][0]["matches"]
        self.assertEqual((ms[11]["play_pct"], ms[0]["play_pct"]), ([10, 20, 70], [45, 27, 28]))

    def test_names_are_plain_text(self):
        for sent, shown in (("Ar\x00se\x07nal", "Arsenal"), ("<b>Arsenal</b>", "Arsenal"),
                            ("Arse\u202enal", "Arsenal"), ("Ars\ud800enal", "Arsenal"),
                            ("\ufeffArse\u200bnal\x7f\x9f", "Arsenal"),
                            ("Ars\nenal", "Ars enal"),
                            (" Bod\u00f8/Glimt ", "Bod\u00f8/Glimt"),
                            ("<script>", None),
                            ("a < b", "a b"), ("\u200b\u200b", None), ("A" * 500, "A" * 60),
                            (["Arsenal"], None), (7, None)):
            g = game()
            g["matches"][0]["teams"]["home"]["webName"] = sent
            job = Job(self)
            other = game(70002, "SUNDAY", SALE_STOP + timedelta(days=1))
            self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(g, other)}), 0, job.log)
            r = job.round()
            self.assertEqual(r["matches"][0]["home"] if r else None, shown, repr(sent))
            self.assertIsNotNone(job.round(70002), repr(sent))

    def test_a_time_in_an_impossible_year(self):
        for text in ("0001-01-01T00:00:00+01:00", "0999-01-01T00:00:00Z",
                     "1970-01-01T00:00:00Z", "2400-01-01T00:00:00Z",
                     "9999-12-31T23:59:59-01:00", "2027-03-06T16:00:00", 0, None):
            kick, stop = game(), game()
            kick["matches"][3]["date"] = text
            stop["sales"]["fullTime"]["saleStopDate"] = text
            for g in (kick, stop):
                job = Job(self)
                other = game(70002, "SUNDAY", SALE_STOP + timedelta(days=1))
                self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(g, other)}), 0, job.log)
                self.assertEqual([r["round_id"] for r in job.doc()["rounds"]], [70002], text)

    def test_numbers_the_apps_cannot_read(self):
        """They read whole numbers of at most nine digits, and money of at most thirteen."""
        other = game(70002, "SUNDAY", SALE_STOP + timedelta(days=1))
        for rid in (10 ** 9, 10 ** 400, 0, -5, 1.5, True, "70001", None):
            job = Job(self)
            self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(game(rid), other)}), 0, job.log)
            self.assertEqual([r["round_id"] for r in job.doc()["rounds"]], [70002], rid)
        for amount, shown in (("9999999999999.00", 9999999999999), ("10000000000000.00", None),
                              ("1e400", None), (10 ** 400, None), (True, None), ([], None)):
            self.assertEqual(parse(game(turnover=amount))[0][0]["turnover"], shown)
        g = game()
        g["tips"]["fullTime"]["peoples"][0]["home"] = 10 ** 400
        self.assertIsNone(parse(g)[0][0]["matches"][0]["play_pct"])

    def test_an_incomplete_coupon_is_skipped_with_a_warning(self):
        def missing(g):
            del g["matches"][11]

        def thirteen(g):
            g["matches"].append(dict(g["matches"][11], gameEngineSortingNumber=13))

        def eleven_and_a_double(g):
            g["matches"][11]["gameEngineSortingNumber"] = 1

        def blank_name(g):
            g["matches"][4]["teams"]["away"]["webName"] = "  "

        def no_kickoff(g):
            del g["matches"][4]["date"]

        def bad_stop(g):
            g["sales"]["fullTime"]["saleStopDate"] = "soon"

        for damage in (missing, thirteen, eleven_and_a_double, blank_name, no_kickoff, bad_stop):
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

    def test_the_next_coupon_of_the_day_does_not_take_the_place_of_this_one(self):
        """The list may show next Saturday some minutes before the sale of this one ends."""
        self.job.run(FRIDAY, self.routes)
        after = {LIVE_INFO: live_info(game(70009, sale_stop=SALE_STOP + timedelta(days=7))),
                 BEFORE_DATE: finished()}
        self.assertEqual(self.job.run(SALE_STOP - timedelta(minutes=2), after), 0)
        self.assertEqual([(r["round_id"], r["status"]) for r in self.job.doc()["rounds"]],
                         [(70001, "open"), (70009, "open")])
        self.job.run(KICK + timedelta(hours=5), after)
        self.assertEqual(self.job.match()["result"], "1")

    def test_a_fault_in_reading_does_not_stop_the_clock(self):
        self.job.run(FRIDAY, self.routes)
        with mock.patch.object(norsk_tipping, "parse_live_info", side_effect=RuntimeError("odd")):
            asked = []
            for minutes in range(120, 180, 5):
                now = FRIDAY + timedelta(minutes=minutes)
                self.assertEqual(self.job.run(now, self.routes), 0, self.job.log)
                asked.append(len(self.job.client.urls))
            self.assertEqual(asked, [1, 0, 0] * 4)      # as after any other failure
            self.assertEqual(self.job.round()["status"], "open")
            self.assertEqual(self.job.run(SALE_STOP, self.routes), 0, self.job.log)
            self.assertIn("RuntimeError: odd", self.job.log)
            self.assertEqual(self.job.round()["status"], "closed")

    def test_a_day_missing_in_the_list_keeps_its_coupon(self):
        self.job.run(FRIDAY, self.routes)
        sunday = {LIVE_INFO: live_info(game(70002, "SUNDAY", SALE_STOP + timedelta(days=1)))}
        for now, status in ((FRIDAY + timedelta(hours=2), "open"), (SALE_STOP, "closed")):
            self.assertEqual(self.job.run(now, sunday), 0)
            self.assertEqual(self.job.round()["status"], status)
        self.assertIsNotNone(self.job.round(name="results"))

    def test_a_long_list_of_coupons_does_not_push_out_the_results(self):
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        self.job.run(KICK + timedelta(hours=5), {LIVE_INFO: live_info(), BEFORE_DATE: finished()})
        for i in range(3):          # another list every hour, and none goes away
            many = [game(80000 + 100 * i + n, sale_stop=SALE_STOP + timedelta(days=30 + n + 60 * i))
                    for n in range(60)]
            self.assertEqual(self.job.run(KICK + timedelta(hours=6 + i),
                                          {LIVE_INFO: live_info(*many)}), 0, self.job.log)
        self.assertEqual(self.job.match()["result"], "1")
        for name in ("coupons", "results"):
            self.assertEqual(len(self.job.doc(name=name)["rounds"]), 40)
        self.assertLess(len(self.job.kept()["rounds"]), 100)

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

    def test_hourly_again_after_the_close(self):
        self.requests(FRIDAY)
        self.requests(KICK, {LIVE_INFO: live_info(), BEFORE_DATE: finished()})
        for minutes, n in ((15, 0), (30, 0), (60, 1), (75, 0), (120, 1)):
            self.assertEqual(self.requests(KICK + timedelta(minutes=minutes),
                                           {LIVE_INFO: live_info()}), n, minutes)

    def test_a_kickoff_long_before_the_close_does_not_start_the_questions(self):
        g = game()
        g["matches"][0]["date"] = local(SALE_STOP - timedelta(days=5))
        routes = {LIVE_INFO: live_info(g), BEFORE_DATE: game(60000)}
        start = SALE_STOP - timedelta(days=2)
        self.assertEqual(sum(self.requests(start + timedelta(minutes=5 * i), routes)
                             for i in range(48)), 4)

    def test_the_results_address_is_asked_when_a_match_should_be_over(self):
        """live-info may go on with a running score although the result is confirmed there."""
        self.requests(FRIDAY)
        g, over = game(kickoffs=[KICK] * 12), game(kickoffs=[KICK] * 12)
        for no in range(1, 13):
            set_score(g, no, 1, 1)
            set_score(over, no, 2, 1, confirmed=True)
        routes = {LIVE_INFO: live_info(g), BEFORE_DATE: over}
        self.assertEqual(self.requests(KICK + timedelta(minutes=60), routes), 1)
        self.assertEqual(self.job.match()["status"], "LIVE")
        self.assertEqual(self.requests(KICK + timedelta(minutes=100), routes), 2)
        self.assertEqual((self.job.match()["status"], self.job.match()["result"]), ("FT", "1"))

    def test_the_results_address_is_asked_only_for_what_is_missing(self):
        self.requests(FRIDAY)
        g = set_score(game(kickoffs=[KICK] * 12), 1, 1, 0, confirmed=True)
        for no in range(2, 13):
            set_score(g, no, 0, 0)
        routes = {LIVE_INFO: live_info(g)}
        self.assertEqual(self.requests(KICK + timedelta(minutes=60), routes), 1)
        self.assertEqual(self.job.match()["result"], "1")
        g["matches"][0].update(results={}, status={"gameEngineId": 77})     # known from before
        self.assertEqual(self.requests(KICK + timedelta(minutes=65), routes), 1)
        self.assertEqual(self.job.match()["result"], "1")

    def test_the_prizes_are_looked_up_when_live_info_has_only_the_signs(self):
        for change in ({"status": "OPENED"}, {"prizes": {}}):
            self.job = Job(self)
            self.requests(FRIDAY)
            routes = {LIVE_INFO: live_info(dict(finished(), **change)), BEFORE_DATE: finished()}
            self.requests(KICK + timedelta(hours=5), routes)
            self.requests(KICK + timedelta(hours=6), routes)
            self.assertEqual(self.job.round(name="results")["prizes"][1]["winners"], 40, change)

    def test_one_address_is_asked_once_for_two_coupons(self):
        """A coupon may get another id after its close; both have the same date to ask with."""
        self.requests(FRIDAY)
        self.requests(SALE_STOP, {LIVE_INFO: live_info(game(70005))})
        routes = {LIVE_INFO: live_info(), BEFORE_DATE: set_score(game(70005), 1, 2, 0,
                                                                 confirmed=True)}
        self.requests(KICK + timedelta(minutes=110), routes)
        self.assertEqual(sum(BEFORE_DATE in u for u in self.job.client.urls), 1)
        self.assertEqual(self.job.match(1, 70005)["result"], "1")
        self.assertEqual(self.job.match(1, 70001)["status"], "NS")
        # also when it is asked for the other one, which is the first in the line now
        routes[BEFORE_DATE] = set_score(routes[BEFORE_DATE], 2, 0, 1, confirmed=True)
        self.requests(KICK + timedelta(minutes=115), routes)
        self.assertEqual(sum(BEFORE_DATE in u for u in self.job.client.urls), 1)
        self.assertEqual(self.job.match(2, 70005)["result"], "2")

    def test_nothing_more_once_done(self):
        self.requests(FRIDAY)
        self.requests(KICK, {LIVE_INFO: live_info(), BEFORE_DATE: finished()})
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

    def test_who_comes_first(self):
        """The coupon that waited longest; one that only lacks its prizes comes last."""
        stops = [SALE_STOP + timedelta(minutes=i) for i in range(5)]
        self.requests(FRIDAY, {LIVE_INFO: live_info(*[game(70001 + i, sale_stop=stop)
                                                      for i, stop in enumerate(stops)])})

        def asked(minutes, answer):
            self.requests(KICK + timedelta(minutes=minutes),
                          {LIVE_INFO: live_info(), BEFORE_DATE: answer})
            return [stops.index(datetime.fromisoformat(u.split("date=")[1]) - timedelta(seconds=1))
                    for u in self.job.client.urls if BEFORE_DATE in u]

        self.assertEqual(asked(10, game(60000)) + asked(15, game(60000)), [0, 1, 2, 3, 4])
        self.assertIn(0, asked(20, dict(finished(70001), prizes={})))
        for minutes in range(25, 100, 5):
            self.assertNotIn(0, asked(minutes, game(60000)))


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

    def test_a_list_without_a_usable_coupon_is_retried_after_a_quarter(self):
        g = game()
        del g["sales"]              # its results can still be read
        now = FRIDAY + timedelta(hours=2)
        for minutes, asked in ((0, 1), (5, 0), (15, 1)):
            self.job.run(now + timedelta(minutes=minutes), {LIVE_INFO: live_info(g)})
            self.assertEqual(len(self.job.client.urls), asked)
        self.assertEqual(self.job.doc()["rounds"], self.before["rounds"])

    def test_the_other_country_is_not_affected(self):
        self.job.configure({"no": {"data": "on", "source": "norsk_tipping"},
                            "fi": {"data": "on", "source": "manual"}})
        self.job.manual("fi", {"rounds": []})
        self.assertEqual(self.job.run(FRIDAY + timedelta(hours=2),
                                      {LIVE_INFO: RuntimeError("boom")}), 0)
        self.assertEqual(self.job.doc("fi", "results")["data"], "on")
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
