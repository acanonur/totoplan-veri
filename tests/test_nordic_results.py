"""Norway: scores and signs from the two places that may carry a coupon in play."""

import copy
import unittest
from datetime import timedelta

from tests.nordic_fixtures import (BEFORE_DATE, KICK, LIVE_INFO, SALE_STOP, Job, game, live_info,
                               set_score, z)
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
        self.assertIn("En ukjent tekst", self.job.log)      # the unknown status is written down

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
        set_score(g, 2, 2, 1, confirmed=True, outcome="AWAY")   # contradicts its score
        self.tick(AFTER, info=g)
        self.assertEqual(self.score(1), ("NS", None, None, None))
        self.assertEqual(self.score(2), ("NS", None, None, None))
        self.assertIn("WARNING", self.job.log)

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
        g = game(prizes={"tenGroup": {"numberOfWinners": 3}})
        self.tick(T1, info=g)
        self.assertNotIn("prizes", self.job.round(name="results"))

    def test_live_windows(self):
        windows = self.job.doc(name="results")["live_windows"]
        self.assertEqual(windows, [{"from": "2027-03-06T14:55:00Z",
                                    "to": z(KICK + timedelta(minutes=150, hours=3))}])

    def test_the_time_the_match_moved_to(self):
        moved = game(kickoffs=[KICK + timedelta(days=1)] + [KICK] * 11)
        self.tick(T1, info=moved)
        self.assertEqual(self.job.match()["kickoff"], z(KICK + timedelta(days=1)))


LATE_END = KICK + timedelta(hours=5)


if __name__ == "__main__":
    unittest.main()
