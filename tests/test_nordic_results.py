"""Norway: scores and signs from the two places that may carry a coupon in play."""

import copy
import unittest
from datetime import timedelta

from tests.nordic_fixtures import (BEFORE_DATE, FIRST_HALF, HALF_TIME, KICK, LIVE_INFO, PRIZES,
                               SALE_STOP, SECOND_HALF, UNKNOWN, Job, finished, game, live_info,
                               set_score, withdraw, z)
from totoplan_data.http import HttpError

FRIDAY = SALE_STOP - timedelta(days=1)
T1 = KICK + timedelta(minutes=30)
T2 = KICK + timedelta(minutes=35)
T3 = KICK + timedelta(minutes=40)
AFTER = KICK + timedelta(minutes=115)


class ResultsTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self)
        self.g = game()
        self.job.run(FRIDAY, {LIVE_INFO: live_info(self.g)})

    def tick(self, now, info=None, before=None):
        routes = {LIVE_INFO: live_info(info) if info else live_info(),
                  BEFORE_DATE: before if before else game(60000)}
        self.assertEqual(self.job.run(now, routes), 0, self.job.log)

    def score(self, no=1):
        m = self.job.match(no)
        return m["status"], m["home_goals"], m["away_goals"], m["result"]

    def test_before_play_every_match_is_not_started(self):
        m = self.job.match()
        self.assertEqual(m, {"no": 1, "status": "NS", "home_goals": None, "away_goals": None,
                             "result": None, "official": False, "postponed": False,
                             "drawn": False, "extra_time": False,
                             "kickoff": "2027-03-06T15:00:00Z"})

    def test_only_live_info_has_it(self):
        self.tick(T1, info=set_score(game(), 1, 1, 0))
        self.assertEqual(self.score(), ("LIVE", 1, 0, None))

    def test_the_raw_values_of_a_match_in_an_unknown_state_are_logged(self):
        g = game()
        for no in (1, 2, 3):
            set_score(g, no, no, 0, status=UNKNOWN)
        g["matches"][0]["status"]["minute"] = 37            # a field nobody knows of yet
        g["matches"][1]["results"]["current"]["note"] = "x" * 1000
        self.tick(T1, info=g)
        lines = [x for x in self.job.log.splitlines() if ": status {" in x or ": results {" in x]
        self.assertEqual([x.split(": ")[1] for x in lines],
                         ["coupon 70001 match 1"] * 2 + ["coupon 70001 match 2"] * 2)
        self.assertIn('"minute":37', lines[0])
        self.assertIn('"current":{"outcome":"HOME","score":{"home":1,"away":0},'
                      '"gameEngineConfirmation":false},"fullTime":null}', lines[1])
        self.assertNotIn("halfTime", lines[1])
        self.assertLess(max(map(len, lines)), 300)          # so the log does not cut them
        self.assertEqual(self.job.log.count("En ukjent tekst"), 2 + 3)      # and all three named
        self.assertEqual([self.score(no) for no in (1, 2, 3)],
                         [("LIVE", 1, 0, None), ("LIVE", 2, 0, None), ("LIVE", 3, 0, None)])

    def test_an_unknown_coupon_status_is_logged_and_finishes_nothing(self):
        g = finished()
        g["status"] = "SOMETHING"
        self.tick(LATE_END, before=g)
        self.assertIn("coupon 70001: unknown coupon status 'SOMETHING'", self.job.log)
        self.assertEqual(self.score(12), ("FT", 1, 0, "1"))
        self.assertNotIn("prizes", self.job.round(name="results"))

    def test_nothing_is_logged_of_the_states_that_are_known(self):
        g = set_score(game(), 1, 2, 0, confirmed=True)
        for no, status in ((2, FIRST_HALF), (3, HALF_TIME), (4, SECOND_HALF)):
            set_score(g, no, 0, 1, status=status)
        self.tick(T1, info=g)
        self.assertEqual([self.score(no) for no in (1, 2, 3, 4, 5)],
                         [("FT", 2, 0, "1")] + [("LIVE", 0, 1, None)] * 3
                         + [("NS", None, None, None)])
        for text in ("unknown status", ": status {", ": results {"):
            self.assertNotIn(text, self.job.log)

    def test_a_score_before_the_kickoff_is_not_a_running_one(self):
        g = set_score(set_score(game(), 1, 0, 0), 11, 0, 0)     # match 11 starts later
        g["matches"][10]["status"]["gameEngineId"] = 0
        self.tick(T1, info=g)
        self.assertEqual((self.score(1), self.score(11)),
                         (("LIVE", 0, 0, None), ("NS", None, None, None)))

    def test_only_the_results_endpoint_has_it(self):
        self.tick(T1, info=game(), before=set_score(game(), 1, 0, 2))
        self.assertEqual(self.score(), ("LIVE", 0, 2, None))
        # a later tick without the results endpoint does not fall back to "not started"
        self.job.run(T2, {LIVE_INFO: live_info(game()), BEFORE_DATE: HttpError("down")})
        self.assertEqual(self.score(), ("LIVE", 0, 2, None))

    def test_the_results_endpoint_is_asked_in_a_tick_that_also_changes_the_coupon(self):
        self.tick(T1, info=game(turnover="999999.00"), before=set_score(game(), 1, 0, 2))
        self.assertEqual(self.job.round()["turnover"], 999999)
        self.assertEqual(self.score(), ("LIVE", 0, 2, None))

    def test_both_with_different_values_the_results_endpoint_counts(self):
        info = set_score(set_score(game(), 1, 1, 0), 2, 3, 3)
        self.tick(T1, info=info, before=set_score(game(), 1, 2, 0))
        self.assertEqual(self.score(1), ("LIVE", 2, 0, None))
        self.assertEqual(self.score(2), ("LIVE", 3, 3, None))   # only one of them has it

    def test_a_confirmed_result_beats_a_running_one(self):
        self.tick(AFTER, info=set_score(game(), 1, 2, 1, confirmed=True),
                  before=set_score(game(), 1, 1, 1))
        self.assertEqual(self.score(), ("FT", 2, 1, "1"))

    def test_none_has_it(self):
        self.tick(T1, info=set_score(game(), 1, 1, 0))
        self.tick(T2)
        self.assertEqual(self.score(), ("LIVE", 1, 0, None))
        self.assertEqual(self.score(2), ("NS", None, None, None))

    def test_the_answer_of_another_coupon_is_not_used(self):
        self.tick(T1, before=set_score(game(60000), 1, 4, 0, confirmed=True))
        self.assertEqual(self.score(), ("NS", None, None, None))

    def test_full_time_is_official_and_half_time_is_never_the_result(self):
        self.tick(AFTER, info=set_score(game(), 1, 0, 0, confirmed=True))
        m = self.job.match()
        self.assertEqual((m["status"], m["home_goals"], m["away_goals"], m["result"],
                          m["official"], m["drawn"]), ("FT", 0, 0, "X", True, False))
        only_half = game()
        only_half["matches"][1]["results"] = {"halfTime": {
            "outcome": "HOME", "score": {"home": 1, "away": 0}, "gameEngineConfirmation": True}}
        self.tick(AFTER + timedelta(minutes=5), info=only_half)
        self.assertEqual(self.score(2), ("NS", None, None, None))

    def test_a_sign_is_never_guessed(self):
        g = set_score(game(), 1, 2, 1, confirmed=True, outcome="UNDECIDED")
        for no, value in ((2, "true"), (3, 1), (4, None), (5, False)):      # not the word true
            set_score(g, no, 2, 1, confirmed=True)
            g["matches"][no - 1]["results"]["fullTime"]["gameEngineConfirmation"] = value
        self.tick(AFTER, info=g)
        self.assertEqual(self.score(1), ("NS", None, None, None))
        self.assertIn("WARNING", self.job.log)
        for no in (2, 3, 4, 5):
            self.assertEqual(self.score(no), ("LIVE", 2, 1, None))

    def test_a_confirmed_sign_counts_whatever_else_is_odd(self):
        g = game()
        for no in range(1, 8):
            set_score(g, no, 2, 1, confirmed=True)
        m = g["matches"]
        m[0]["results"]["fullTime"]["outcome"] = "AWAY"         # does not fit its score
        del m[1]["date"]
        m[2]["date"] = z(AFTER + timedelta(days=2))             # moved, but it is confirmed
        m[3]["status"] = {"gameEngineId": 77, "value": "ODD"}
        m[4]["status"] = "ODD"
        m[5]["results"]["fullTime"]["score"] = {"home": "2", "away": None}
        m[6]["results"]["fullTime"]["score"] = {"home": 10 ** 30, "away": 1}
        self.tick(AFTER, info=g)
        self.assertEqual([self.score(no) for no in range(1, 8)],
                         [("FT", None, None, "2"), ("FT", 2, 1, "1"), ("FT", 2, 1, "1"),
                          ("FT", 2, 1, "1"), ("FT", 2, 1, "1"), ("FT", None, None, "1"),
                          ("FT", None, None, "1")])
        self.assertIn("does not fit the score 2-1", self.job.log)

    def test_a_damaged_match_does_not_hold_back_the_others(self):
        g = set_score(set_score(game(), 1, 2, 1, confirmed=True), 2, 0, 1)
        g["matches"][5]["results"] = {"fullTime": {"outcome": [], "gameEngineConfirmation": True}}
        g["matches"][6] = dict(g["matches"][6], results=7, status=[], date={}, withdraws="no")
        self.tick(AFTER, info=g)            # without a time the coupon itself is not usable
        self.assertEqual([self.score(no) for no in (1, 2, 6, 7)],
                         [("FT", 2, 1, "1"), ("LIVE", 0, 1, None), ("NS", None, None, None),
                          ("NS", None, None, None)])

    def test_results_count_although_the_coupon_can_no_longer_be_played(self):
        g = set_score(game(), 1, 2, 1, confirmed=True)
        del g["sales"], g["tips"]
        for m in g["matches"]:
            del m["teams"]
        self.tick(AFTER, info=g)
        self.assertEqual(self.score(), ("FT", 2, 1, "1"))
        self.assertEqual(self.job.round()["matches"][0]["home"], "Arsenal")     # from before

    def test_the_score_after_ninety_minutes_counts(self):
        g = set_score(game(), 1, 2, 1)          # the running score is that of extra time
        g["matches"][0]["results"]["fullTime"] = {
            "outcome": "DRAW", "score": {"home": 1, "away": 1}, "gameEngineConfirmation": False}
        self.tick(AFTER, info=g)
        self.assertEqual(self.score(), ("LIVE", 1, 1, None))

    def test_a_correction_after_full_time(self):
        self.tick(AFTER, info=set_score(game(), 1, 2, 1, confirmed=True))
        self.tick(AFTER + timedelta(minutes=5), info=set_score(game(), 1, 2, 2, confirmed=True))
        self.assertEqual(self.score(), ("FT", 2, 2, "X"))
        self.assertIn("corrected", self.job.log)
        # but nothing weaker takes a confirmed result away
        self.tick(AFTER + timedelta(minutes=10), info=set_score(game(), 1, 5, 0))
        self.tick(AFTER + timedelta(minutes=15), info=game())
        self.assertEqual(self.score(), ("FT", 2, 2, "X"))

    def test_an_unknown_status_keeps_the_last_known(self):
        self.tick(T1, info=set_score(game(), 1, 1, 0))
        odd = game()
        odd["matches"][0]["status"] = {"gameEngineId": 77, "value": "PAUSE_X",
                                       "description": {"mainText": "Pause"}}
        self.tick(T2, info=odd)
        self.assertEqual(self.score(), ("LIVE", 1, 0, None))
        self.assertIn("Pause", self.job.log)

    def test_a_match_drawn_by_lot(self):
        g = game()
        g["matches"][0]["withdraws"]["fullTime"] = True
        self.tick(T1, info=copy.deepcopy(g))            # no sign drawn yet
        self.assertEqual(self.score(), ("NS", None, None, None))
        g["matches"][0]["results"] = {"fullTime": {
            "outcome": "AWAY", "gameEngineConfirmation": True}}
        self.tick(T2, info=g)
        m = self.job.match()
        self.assertEqual((m["status"], m["home_goals"], m["away_goals"], m["result"], m["drawn"],
                          m["official"]), ("FT", None, None, "2", True, True))
        self.assertTrue(self.job.round()["matches"][0]["cancelled"])

    def test_a_withdrawn_match_waits_for_its_draw(self):
        self.tick(T1, before=withdraw(game(), 1, "HOME"))   # an outcome, but not confirmed
        m = self.job.match()
        self.assertEqual((m["status"], m["result"], m["official"], m["postponed"], m["drawn"]),
                         ("NS", None, False, True, False))
        self.assertTrue(self.job.round()["matches"][0]["cancelled"])
        self.tick(T2, before=withdraw(game(), 1, "HOME", confirmed=True))
        m = self.job.match()
        self.assertEqual((m["status"], m["result"], m["official"], m["postponed"], m["drawn"]),
                         ("FT", "1", True, False, True))

    def test_the_draw_of_a_later_match_is_looked_up_at_once(self):
        """The signs are drawn after the sale stop, hours before that match would have begun."""
        g = game()
        for no in range(1, 11):
            set_score(g, no, 0, 0)
        self.tick(T1, info=copy.deepcopy(g))
        self.assertEqual(len(self.job.client.urls), 1)          # nothing to ask elsewhere
        self.tick(T2, info=withdraw(g, 11), before=withdraw(game(), 11, "DRAW", confirmed=True))
        self.assertEqual(self.score(11), ("FT", None, None, "X"))

    def test_a_stopped_match_loses_its_score(self):
        """The apps count a running score as the sign for the moment, and this one is void."""
        self.tick(T1, info=set_score(game(), 1, 1, 0))
        self.assertEqual(self.score(), ("LIVE", 1, 0, None))
        stopped = withdraw(set_score(game(), 1, 1, 0), 1)
        self.tick(T2, info=stopped, before=set_score(game(), 1, 1, 0))      # one of the two knows
        self.assertEqual(self.score(), ("NS", None, None, None))
        self.assertTrue(self.job.match()["postponed"])

    def test_a_finished_coupon_without_all_signs_is_asked_again(self):
        early = finished()
        early["matches"][5]["results"] = {}
        early["matches"][5]["date"] = z(LATE_END + timedelta(days=5))       # moved
        self.tick(LATE_END, info=early)
        self.assertEqual(len(self.job.client.urls), 2)          # both were asked for match 6
        self.assertEqual((self.score(5)[3], self.score(6)[3]), ("1", None))
        prizes = self.job.round(name="results")["prizes"]
        early["prizes"] = {}
        self.tick(LATE_END + timedelta(hours=1), info=early)
        self.assertEqual(self.job.round(name="results")["prizes"], prizes)
        self.tick(LATE_END + timedelta(hours=2), before=finished())
        self.assertEqual(self.score(6), ("FT", 1, 0, "1"))
        self.job.run(LATE_END + timedelta(hours=3), {LIVE_INFO: live_info()}, force=True)
        self.assertEqual(len(self.job.client.urls), 1)          # nothing is missing now

    def test_an_answer_that_is_behind_does_not_change_a_finished_coupon(self):
        self.tick(LATE_END, before=finished())
        old = set_score(game(), 1, 0, 2, confirmed=True)        # before a correction
        self.tick(LATE_END + timedelta(hours=1), info=old)
        self.assertEqual(self.score(), ("FT", 1, 0, "1"))
        right = set_score(finished(), 1, 0, 2, confirmed=True)
        self.tick(LATE_END + timedelta(hours=2), info=right)
        self.assertEqual(self.score(), ("FT", 0, 2, "2"))

    def test_of_two_confirmed_signs_that_of_the_finished_coupon_counts(self):
        done = set_score(finished(), 1, 0, 2, confirmed=True)       # corrected at the end
        done["matches"][5]["results"] = {}      # so the other address is asked as well
        self.tick(LATE_END, info=done, before=set_score(game(), 1, 1, 0, confirmed=True))
        self.assertEqual(len(self.job.client.urls), 2)
        self.assertEqual(self.score(), ("FT", 0, 2, "2"))

    def test_zeros_in_every_class_are_not_the_prizes(self):
        """A coupon has these zeros before its first match."""
        early = finished()
        early["prizes"] = {"fullTime": {k: {"numberOfWinners": 0} for k in PRIZES}}
        self.tick(LATE_END, before=early)
        self.assertEqual(self.score(12), ("FT", 1, 0, "1"))
        self.assertNotIn("prizes", self.job.round(name="results"))
        self.tick(LATE_END + timedelta(hours=1), before=finished())
        self.assertEqual(self.job.round(name="results")["prizes"][1]["winners"], 40)

    def test_prizes_from_the_done_answer(self):
        prizes = {"tenGroup": {"numberOfWinners": 900,
                               "amount": {"amount": "0.00", "currency": "NOK"}},
                  "elevenGroup": {"numberOfWinners": 40,
                                  "amount": {"amount": "7185.00", "currency": "NOK"}},
                  "twelveGroup": {"numberOfWinners": 0}}
        done = game(status="DONE", prizes=prizes)
        for no in range(1, 13):
            set_score(done, no, 1, 0, confirmed=True)
        self.tick(LATE_END, before=done)
        r = self.job.round(name="results")
        self.assertEqual(r["prizes"], [
            {"correct": 12, "winners": 0, "amount": None},
            {"correct": 11, "winners": 40, "amount": 7185},
            {"correct": 10, "winners": 900, "amount": None}])
        self.assertEqual(self.job.doc(name="results")["live_windows"], [])

    def test_prizes_of_a_coupon_in_play_are_not_published(self):
        """While the matches go on the source counts the winners as if they were over."""
        g = set_score(game(prizes=PRIZES), 1, 1, 0)
        self.tick(T1, info=g)
        self.tick(T2, before=g)
        self.assertEqual(self.score(), ("LIVE", 1, 0, None))
        self.assertNotIn("prizes", self.job.round(name="results"))

    def test_live_windows(self):
        windows = self.job.doc(name="results")["live_windows"]
        self.assertEqual(windows, [{"from": "2027-03-06T14:55:00Z",
                                    "to": z(KICK + timedelta(minutes=150, hours=3))}])
        self.tick(KICK + timedelta(hours=6))            # over, although no result ever came
        self.assertEqual(self.job.doc(name="results")["live_windows"], [])

    def test_the_file_stays_young_while_the_source_tells_of_the_matches(self):
        """The apps say "delayed" when the file is older than 45 minutes during play."""
        def tick(minutes, routes):
            now = KICK + timedelta(minutes=minutes)
            self.assertEqual(self.job.run(now, routes), 0, self.job.log)
            return self.job.doc(name="results")["generated_at"]

        g = game()
        for no in range(1, 11):
            set_score(g, no, 0, 0)
        up = {LIVE_INFO: live_info(g), BEFORE_DATE: game(60000)}
        written = [z(KICK + timedelta(minutes=n)) for n in (5, 35, 65)]
        self.assertEqual([tick(5 * i, up) for i in range(1, 15)],
                         [written[0]] * 6 + [written[1]] * 6 + [written[2]] * 2)
        # a source that is silent, or tells nothing of a match, does not make it look fresh
        nine = copy.deepcopy(g)
        nine["matches"][3].update(results={}, status={"gameEngineId": 77, "value": "ODD"})
        for routes in ({LIVE_INFO: HttpError("down"), BEFORE_DATE: HttpError("down")},
                       {LIVE_INFO: live_info(game()), BEFORE_DATE: game(60000)},
                       {LIVE_INFO: live_info(nine), BEFORE_DATE: game(60000)}):
            self.assertEqual({tick(96 + 3 * i, routes) for i in range(14)}, {written[2]})
        # three hours after the last kick-off nothing is played, whatever the source goes on to say
        self.assertEqual(len({tick(360 + 5 * i, up) for i in range(12)}), 1)

    def test_the_time_the_match_moved_to(self):
        for days, (now, place) in enumerate(((T1, "info"), (T2, "before")), 1):
            moved = game(kickoffs=[KICK + timedelta(days=days)] + [KICK] * 11)
            self.tick(now, **{place: moved})
            self.assertEqual(self.job.match()["kickoff"], z(KICK + timedelta(days=days)))


LATE_END = KICK + timedelta(hours=5)


class MatchDayTest(unittest.TestCase):
    """A coupon from its sale stop to its prizes, told as the source did on 30 December 2026.

    live-info lists only the next coupon of that day by then; the other address has ours.
    """

    def test_from_the_sale_stop_to_the_prizes(self):
        job = Job(self)
        job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        g = game(prizes=PRIZES)                     # running figures, long before the end
        routes = {LIVE_INFO: live_info(game(70009, sale_stop=SALE_STOP + timedelta(days=7))),
                  BEFORE_DATE: g}
        job.run(SALE_STOP + timedelta(minutes=1), routes)
        self.assertIsNotNone(job.round(70009))

        def told(minutes, requests=1):
            """What our file says of match 1 and 11 after a tick."""
            self.assertEqual(job.run(KICK + timedelta(minutes=minutes), routes), 0, job.log)
            self.assertIn(BEFORE_DATE, job.client.urls[-1])
            self.assertEqual(len(job.client.urls), requests)
            self.assertNotIn("unknown", job.log)
            return [(m["status"], m["home_goals"], m["away_goals"], m["result"], m["official"])
                    for m in (job.match(1), job.match(11))]

        waiting = ("NS", None, None, None, False)
        self.assertEqual(told(-1), [waiting, waiting])
        # from the kick-off on there is a score, first of all 0-0
        for no in range(1, 11):
            set_score(g, no, 0, 0)
            del g["matches"][no - 1]["results"]["halfTime"]
        self.assertEqual(told(4), [("LIVE", 0, 0, None, False), waiting])
        # the half-time score is soon confirmed, and it is no result
        set_score(g, 1, 0, 1, status=HALF_TIME)["matches"][0]["results"]["halfTime"] = {
            "outcome": "AWAY", "score": {"home": 0, "away": 1}, "gameEngineConfirmation": True}
        self.assertEqual(told(49), [("LIVE", 0, 1, None, False), waiting])
        set_score(g, 1, 1, 1, status=SECOND_HALF)       # and the hourly look at the open coupons
        self.assertEqual(told(74, requests=2), [("LIVE", 1, 1, None, False), waiting])
        # it ends without a word of the operator, who confirms the sign a while later
        set_score(g, 1, 2, 1, confirmed=True)
        full = g["matches"][0]["results"]["fullTime"]
        g["matches"][0]["results"]["current"] = dict(full, gameEngineConfirmation=False)
        full["gameEngineConfirmation"] = False
        self.assertEqual(told(114), [("LIVE", 2, 1, None, False), waiting])
        full["gameEngineConfirmation"] = True
        self.assertEqual(told(119), [("FT", 2, 1, "1", True), waiting])
        # with the last sign the coupon is not finished yet, so its figures are still a forecast
        for no in range(2, 13):
            set_score(g, no, 1, 0, confirmed=True)
        g["status"] = "RESULTED"
        self.assertEqual(told(270, requests=2), [("FT", 2, 1, "1", True), ("FT", 1, 0, "1", True)])
        self.assertNotIn("prizes", job.round(name="results"))
        g["status"] = "DONE"
        told(330, requests=2)
        self.assertEqual(job.round(name="results")["prizes"][1],
                         {"correct": 11, "winners": 40, "amount": 7185})
        job.run(KICK + timedelta(minutes=335), routes)
        self.assertEqual(job.client.urls, [])           # nothing is missing now


if __name__ == "__main__":
    unittest.main()
