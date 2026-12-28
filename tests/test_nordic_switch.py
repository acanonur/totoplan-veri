"""The switch (off, on), typed rounds, Finland, and the validators."""

import copy
import os
import unittest
from datetime import datetime, timedelta, timezone

from nordic_data import validate
from nordic_data.sources import veikkaus
from tests.nordic_fixtures import (BEFORE_DATE, CLUBS, KICK, LIVE_INFO, SALE_STOP, Job, finished,
                                   game, live_info, set_score, z)
from totoplan_data.http import HttpError
from totoplan_data.report import Report

FRIDAY = SALE_STOP - timedelta(days=1)
NO_ON = {"data": "on", "source": "norsk_tipping"}
FI_OFF = {"data": "off", "source": "manual"}


def typed(rid=5001, game_id="vakio12", n=12, closes=SALE_STOP, results=None, **extra):
    r = {"game": game_id, "round_id": rid, "title": "Vakio", "closes_at": z(closes),
         "matches": [{"home": CLUBS[2 * i], "away": CLUBS[2 * i + 1]} for i in range(n)]}
    if results is not None:
        r["results"] = results
    r.update(extra)
    return r


class OffTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self, {"no": {"data": "off", "source": "norsk_tipping"}, "fi": FI_OFF})

    def test_off_says_so_and_sends_nothing(self):
        self.assertEqual(self.job.run(FRIDAY, {LIVE_INFO: live_info(game())}, force=True), 0)
        self.assertEqual(self.job.client.urls, [])
        for country in ("no", "fi"):
            self.assertEqual(self.job.doc(country), {
                "schema": 1, "country": country, "data": "off", "generated_at": z(FRIDAY),
                "next_check_after_s": 21600, "rounds": []})
            self.assertEqual(self.job.doc(country, "results")["data"], "off")
            self.assertEqual(self.job.doc(country, "results")["rounds"], [])

    def test_off_is_written_once(self):
        self.job.run(FRIDAY)
        first = self.job.text(), self.job.text("fi", "results")
        self.job.run(FRIDAY + timedelta(days=3))
        self.job.run(FRIDAY + timedelta(days=4), force=True)
        self.assertEqual((self.job.text(), self.job.text("fi", "results")), first)

    def test_switching_off_takes_the_rounds_away_at_once(self):
        self.job.configure({"no": NO_ON, "fi": FI_OFF})
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        self.assertEqual(len(self.job.doc()["rounds"]), 1)
        self.job.configure({"no": {"data": "off", "source": "norsk_tipping"}, "fi": FI_OFF})
        self.job.run(FRIDAY + timedelta(minutes=5))
        self.assertEqual((self.job.doc()["data"], self.job.doc()["rounds"]), ("off", []))
        self.assertEqual(self.job.doc(name="results")["live_windows"], [])

    def test_any_other_word_is_off(self):
        self.job.configure({"no": {"data": "no thanks", "source": "norsk_tipping"}, "fi": FI_OFF})
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        self.assertEqual((self.job.doc()["data"], self.job.client.urls), ("off", []))

    def test_a_country_without_an_entry_is_off(self):
        self.job.configure({"no": NO_ON})
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        self.assertEqual(self.job.doc("fi")["data"], "off")

    def test_an_unreadable_config_switches_both_countries_off(self):
        """Whoever breaks the file while switching a country off must not leave the data on."""
        good = '{"no": {"data": "on", "source": "norsk_tipping"}, "fi": {"data": "off"}}'
        now = FRIDAY
        for broken in (
                good.replace('"on"', "off"), good.replace('"on"', "\u201coff\u201d"),
                good.replace('"on",', '"off"'), good.replace('}, "fi"', ' "fi"'),
                '{"no": "off"}', "{", "", "[]", None):      # None: the file is gone
            with self.subTest(broken=broken):
                self.job.configure({"no": NO_ON, "fi": FI_OFF})     # repaired: all is back
                now += timedelta(minutes=1)
                self.assertEqual(self.job.run(now, {LIVE_INFO: live_info(game())}), 0)
                self.assertEqual((self.job.doc()["data"], len(self.job.doc()["rounds"])), ("on", 1))
                if broken is None:
                    os.remove(self.job.config)
                else:
                    with open(self.job.config, "w", encoding="utf-8") as f:
                        f.write(broken)
                self.assertEqual(self.job.run(now, {LIVE_INFO: live_info(game())}, force=True), 2)
                self.assertIn("both countries are off", self.job.log)
                self.assertEqual(self.job.client.urls, [])
                for country in ("no", "fi"):
                    for name in ("coupons", "results"):
                        doc = self.job.doc(country, name)
                        self.assertEqual((doc["data"], doc["rounds"]), ("off", []))
                first = self.job.text()
                self.assertEqual(self.job.run(now + timedelta(hours=7)), 2)
                self.assertEqual(self.job.text(), first)            # written once

    def test_one_country_only(self):
        self.job.run(FRIDAY, countries="fi")
        self.assertFalse(os.path.exists(self.job.path("no", "coupons")))
        self.assertTrue(os.path.exists(self.job.path("fi", "coupons")))


class ManualTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self, {"no": NO_ON, "fi": {"data": "on", "source": "manual"}})

    def run_fi(self, rounds, now=FRIDAY):
        self.job.manual("fi", {"rounds": rounds})
        return self.job.run(now, countries="fi")

    def test_a_typed_round(self):
        self.assertEqual(self.run_fi([typed(row_price=10, turnover=523300)]), 0, self.job.log)
        self.assertEqual(self.job.client.urls, [])
        r = self.job.round(5001, country="fi")
        self.assertEqual((r["game"], r["week"], r["row_price"], r["turnover"], r["status"],
                          r["is_default"], r["kind"], r["carryover"]),
                         ("vakio12", 9, 10, 523300, "open", True, None, None))
        self.assertEqual(r["matches"][11], {
            "no": 12, "home": CLUBS[22], "away": CLUBS[23], "home_short": None,
            "away_short": None, "league": None, "kickoff": None, "play_pct": None,
            "expert_pct": None, "prob": None, "prob_src": None, "cancelled": False})
        self.assertEqual(self.job.doc("fi", "results")["rounds"], [])

    def test_typed_results(self):
        results = [{"no": 1, "status": "FT", "home_goals": 2, "away_goals": 0, "result": "1"},
                   {"no": 2, "status": "FT", "result": "X", "drawn": True},
                   {"no": 3, "status": "LIVE", "home_goals": 0, "away_goals": 1}]
        self.run_fi([typed(results=results)], SALE_STOP + timedelta(hours=1))
        ms = self.job.round(5001, "results", "fi")["matches"]
        self.assertEqual([(m["status"], m["result"], m["official"], m["drawn"]) for m in ms[:4]],
                         [("FT", "1", True, False), ("FT", "X", True, True),
                          ("LIVE", None, False, False), ("NS", None, False, False)])

    def test_a_wrong_typed_round_is_left_out_and_the_rest_stays(self):
        short = typed(5002, n=11)
        wrong_pct = typed(5003)
        wrong_pct["matches"][0]["play_pct"] = [50, 50, 50]
        blank = typed(5004)
        blank["matches"][0]["home"] = " "
        wrong_sign = typed(5005, results=[{"no": 1, "status": "FT", "result": "0"}])
        unknown = typed(5006, game_id="vakio9", n=9)
        typo = typed(5007, row_prize=10)
        self.assertEqual(self.run_fi([typed(), short, wrong_pct, blank, wrong_sign, unknown,
                                      typo]), 0)
        self.assertEqual([r["round_id"] for r in self.job.doc("fi")["rounds"]], [5001])
        self.assertEqual(self.job.log.count("WARNING"), 6, self.job.log)

    def test_a_broken_typed_file_keeps_the_old_files(self):
        self.run_fi([typed()])
        first = self.job.text("fi")
        self.job.manual("fi", "{ not json")
        self.assertEqual(self.job.run(FRIDAY + timedelta(hours=1)), 2)
        self.assertEqual(self.job.text("fi"), first)
        self.assertEqual(self.job.doc("no")["data"], "on")
        # nothing known of what was typed: nothing is written
        os.remove(self.job.state)
        self.assertEqual(self.job.run(SALE_STOP), 2)
        self.assertEqual(self.job.text("fi"), first)

    def test_a_broken_typed_file_does_not_stop_the_loaded_coupons(self):
        """The rounds of the last good file go on too: both close by the clock."""
        own = typed(5001, "tipping", results=[{"no": 1, "status": "FT", "result": "2"}])
        self.job.manual("no", {"rounds": [own]})
        self.assertEqual(self.job.run(FRIDAY, {LIVE_INFO: live_info(game())}), 0, self.job.log)
        for broken in ("{ not json", "", "[]", '{"rounds": 3}', "[" * 100000):
            self.job.manual("no", broken)
            self.assertEqual(self.job.run(KICK, {LIVE_INFO: live_info(game())}), 2)
            self.assertIn("WARNING: no: ", self.job.log)
            self.assertEqual({(r["round_id"], r["status"]) for r in self.job.doc()["rounds"]},
                             {(5001, "closed"), (70001, "closed")})
        self.assertEqual(self.job.run(KICK + timedelta(hours=5), {
            LIVE_INFO: live_info(), BEFORE_DATE: finished()}), 2)
        self.assertEqual((self.job.match(1)["result"], self.job.match(1, 5001)["result"]),
                         ("1", "2"))

    def test_a_typed_round_with_a_mistake_stays_as_it_was(self):
        """One wrong word typed during play must not take the known signs away."""
        def result(no, sign, **extra):
            return dict({"no": no, "status": "FT", "result": sign}, **extra)

        known = [result(1, "1"), result(2, "X")]
        now = SALE_STOP + timedelta(hours=1)
        self.run_fi([typed(results=known)], now)
        for wrong in (typed(results=known + [result(3, "0")]),
                      typed(results=known + [result(3, "1", home_goals=0, away_goals=2)]),
                      typed(results=known + [result(2, "1")]), typed(resluts=known), typed(n=11),
                      typed(results="1X"), dict(typed(), closes_at="soon")):
            self.assertEqual(self.run_fi([wrong, typed(5002)], now), 0, self.job.log)
            self.assertIn("typed round 1 stays as it was before", self.job.log)
            ms = self.job.round(5001, "results", "fi")["matches"]
            self.assertEqual([m["result"] for m in ms[:3]], ["1", "X", None])
            self.assertIsNotNone(self.job.round(5002, country="fi"))
        self.run_fi([typed(results=known + [result(3, "2")])], now)
        self.assertEqual(self.job.round(5001, "results", "fi")["matches"][2]["result"], "2")
        self.run_fi([typed(5002)], now)             # taken out of the file: gone
        self.assertIsNone(self.job.round(5001, "results", "fi"))

    def test_a_typed_round_beside_the_loaded_ones_can_be_taken_out(self):
        routes = {LIVE_INFO: live_info(game())}
        own = typed(5001, "tipping", results=[{"no": 1, "status": "FT", "result": "2"}])
        for rounds, ids in (([own], {5001, 70001}), ([], {70001})):
            self.job.manual("no", {"rounds": rounds})
            for minutes in (0, 5, 10):
                now = FRIDAY + timedelta(minutes=len(ids) * 20 + minutes)
                self.assertEqual(self.job.run(now, routes, countries="no"), 0, self.job.log)
                self.assertEqual({r["round_id"] for r in self.job.doc()["rounds"]}, ids)
                self.assertNotIn("WARNING", self.job.log)

    def test_with_the_manual_source_only_typed_rounds_are_shown(self):
        not_yet = [{"no": 1, "status": "NS", "kickoff": z(KICK)}]
        routes = {LIVE_INFO: live_info(game())}
        for cancelled, windows in ((False, 1), (True, 0)):
            self.job = Job(self, {"no": NO_ON})
            self.job.manual("no", {"rounds": [typed(5001, "tipping", results=not_yet,
                                                    cancelled=cancelled)]})
            self.job.run(FRIDAY, routes)
            self.job.configure({"no": {"data": "on", "source": "manual"}})
            self.assertEqual(self.job.run(FRIDAY + timedelta(hours=2), routes), 0, self.job.log)
            self.assertEqual(self.job.client.urls, [])
            for name in ("coupons", "results"):
                self.assertEqual([r["round_id"] for r in self.job.doc(name=name)["rounds"]], [5001])
            self.assertEqual(len(self.job.doc(name="results")["live_windows"]), windows)
            # and back: what was loaded before is there again at once
            self.job.configure({"no": NO_ON})
            self.job.run(FRIDAY + timedelta(hours=3), {LIVE_INFO: HttpError("down")})
            self.assertIsNotNone(self.job.round())

    def test_typed_values_the_apps_cannot_read(self):
        for extra in ({"closes_at": "0999-01-01T00:00:00Z"}, {"opens_at": "0001-01-01T00:00:00Z"},
                      {"turnover": 10 ** 13}, {"carryover": 10 ** 400}, {"row_price": 10 ** 9},
                      {"round_id": 10 ** 9}, {"week": 54}, {"title": "\u200b"},
                      {"results": [{"no": 1, "status": "LIVE", "home_goals": 100,
                                    "away_goals": 0}]}):
            self.assertEqual(self.run_fi([typed(5002), dict(typed(), **extra)]), 0, self.job.log)
            self.assertEqual([r["round_id"] for r in self.job.doc("fi")["rounds"]], [5002], extra)
            self.assertIn("typed round 2 is left out", self.job.log)

    def test_a_typed_result_wins_and_the_others_stay_loaded(self):
        loaded = set_score(set_score(game(), 1, 2, 1, confirmed=True), 2, 0, 0, confirmed=True)
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())}, countries="no")
        over = KICK + timedelta(minutes=115)
        self.job.run(over, {LIVE_INFO: live_info(loaded)}, countries="no")
        self.job.manual("no", {"rounds": [typed(70001, "tipping", kind="saturday", results=[
            {"no": 2, "status": "FT", "result": "2"}, {"no": 6, "status": "FT", "result": "X",
                                                       "drawn": True}])]})
        self.assertEqual(self.job.run(over + timedelta(minutes=5), {LIVE_INFO: live_info(loaded)},
                                      countries="no"), 0, self.job.log)
        self.assertEqual([self.job.match(no)["result"] for no in (1, 2, 3, 6)],
                         ["1", "2", None, "X"])
        self.assertEqual(self.job.match(6)["kickoff"], z(KICK))     # not typed: the loaded one
        # and what the source tells later still comes in
        self.job.run(over + timedelta(hours=4), {LIVE_INFO: live_info(), BEFORE_DATE: finished()},
                     countries="no")
        self.assertEqual([self.job.match(no)["result"] for no in (1, 2, 3, 6)],
                         ["1", "2", "1", "X"])
        self.assertIn("prizes", self.job.round(name="results"))

    def test_typed_wins_over_loaded(self):
        self.job.manual("no", {"rounds": [typed(70001, "tipping", title="Typed", kind="saturday")]})
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game())}, countries="no")
        rounds = self.job.doc()["rounds"]
        self.assertEqual([(r["round_id"], r["title"]) for r in rounds], [(70001, "Typed")])
        self.assertEqual(len(self.job.round(name="results")["matches"]), 12)

    def test_the_35_day_limit_for_typed_rounds(self):
        results = [{"no": 1, "status": "FT", "result": "1"}]
        self.run_fi([typed(results=results)], SALE_STOP + timedelta(days=34))
        self.assertIsNotNone(self.job.round(5001, "results", "fi"))
        self.run_fi([typed(results=results)], SALE_STOP + timedelta(days=35))
        self.assertIsNone(self.job.round(5001, "results", "fi"))

    def test_the_example_file_is_valid(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "nordic", "manual", "example.json"), encoding="utf-8") as f:
            text = f.read()
        self.job.manual("fi", text)
        self.job.run(datetime(2027, 1, 1, tzinfo=timezone.utc), countries="fi")
        self.assertNotIn("WARNING", self.job.log)
        self.assertTrue(self.job.doc("fi")["rounds"])

    def test_the_committed_config(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        from nordic_data import config
        conf = config.load(os.path.join(root, "nordic", "config.json"))
        # someone may switch a country in the browser, so only what must hold in every case
        self.assertEqual(conf["no"]["source"], "norsk_tipping")
        for country in ("no", "fi"):
            self.assertIn(conf[country]["data"], ("on", "off"))
        if conf["fi"]["source"] != "manual":
            self.assertTrue(conf["fi"].get("permission"),
                            "reading the operator needs a written permission")


def draws(n=12, rid=8001, close=SALE_STOP):
    ms = int(close.timestamp() * 1000)
    return {"id": rid, "gameName": "SPORT", "name": "Vakio testi", "listIndex": "3",
            "status": "OPEN", "openTime": ms - 86400000, "closeTime": ms,
            "gameRuleSet": {"basePrice": 10},
            "jackpots": [{"id": "EXTRA_MONEY", "amount": 5000000}],
            "rows": [{"id": str(i), "additionalPrizeTier": i < 7,
                      "outcome": {"home": {"name": CLUBS[2 * i]},
                                  "away": {"name": CLUBS[2 * i + 1]}}} for i in range(n)]}


def popularity(n=12):
    out = []
    for i in range(n):
        for sign, pct in (("1", 5012), ("X", 2500), ("2", 2488)):
            out.append({"eventId": i, "outcomes": [sign], "percentage": pct,
                        "awdPercentage": 1})
    return {"exchange": 523300, "resultPopularities": out}


FI_ON = {"data": "on", "source": "veikkaus", "permission": "test only: nobody, 2027-03-01"}
ROUTES = {"/sport-open-games/": [draws()], "/draws/8001/popularity": popularity()}


class VeikkausTest(unittest.TestCase):
    """Synthetic data only; the source is never asked without the permission text."""

    def test_parser(self):
        report = Report()
        listed = [draws(), draws(14, 8002), draws(9, 8003), draws(15, 8004), {"id": "x"}]
        rounds = veikkaus.parse_draws(listed, report)
        self.assertEqual([(r["game"], r["round_id"]) for r in rounds],
                         [("vakio12", 8001), ("vakio14", 8002)])
        r = rounds[0]
        self.assertEqual((r["title"], r["week"], r["row_price"], r["carryover"], r["turnover"],
                          r["closes_at"], r["kind"]),
                         ("Vakio testi", 9, 10, 5000000, None, "2027-03-06T14:55:00Z", None))
        veikkaus.add_popularity(r, popularity(), report)
        self.assertEqual(r["turnover"], 523300)
        m = r["matches"][0]
        self.assertEqual((m["play_pct"], m["kickoff"], m["league"]),
                         ([50.12, 25.0, 24.88], None, None))
        for bad in ({}, None, "no"):
            with self.assertRaises(ValueError):
                veikkaus.parse_draws(bad, report)

    def test_odd_answers(self):
        """One odd round or row does not cost the others."""
        report = Report()
        huge = draws(rid=8002)
        huge["jackpots"] = [{"id": "EXTRA_MONEY", "amount": 10 ** 400}]
        words = dict(draws(rid=8003), jackpots=[{"id": "EXTRA_MONEY", "amount": "5"}])
        odd = [draws(rid=rid) for rid in (0, 10 ** 9, "8004", True)] + [
            dict(draws(rid=8005), **change) for change in (
                {"closeTime": None}, {"closeTime": 10 ** 18}, {"closeTime": 0}, {"rows": None},
                {"rows": draws()["rows"][::-1]}, {"gameRuleSet": {}}, {"jackpots": 7},
                {"gameRuleSet": {"basePrice": 10 ** 9}}, {"gameRuleSet": {"basePrice": 0}})]
        rounds = veikkaus.parse_draws([draws(), None, 7, {}, huge, words] + odd, report)
        self.assertEqual([(r["round_id"], r["carryover"]) for r in rounds],
                         [(8001, 5000000), (8002, None), (8003, None)])
        self.assertEqual(len(report.warnings), 3 + len(odd))
        answer = popularity()
        for i, value in enumerate((10 ** 400, -1, None, "5012", True, 50.12)):
            answer["resultPopularities"][3 * i]["percentage"] = value
        answer["resultPopularities"] += [None, {}, {"eventId": [], "outcomes": [["1"]]}]
        veikkaus.add_popularity(rounds[0], answer, report)
        self.assertEqual([bool(m["play_pct"]) for m in rounds[0]["matches"]],
                         [False] * 6 + [True] * 6)

    def test_refused_without_permission(self):
        texts = ("", "  ", True, None, 7, ["Somebody, 2027-03-01"], "no", "none yet", "TODO",
                 "asked, waiting for the answer", "2027-03-01", "x 2027-03-01",
                 "<who gave it, and when>", "<who gave it, and the day as YYYY-MM-DD>",
                 "<Somebody>, 2027-03-01", "Somebody, YYYY-MM-DD", "Somebody, 2027-02-30",
                 "Somebody, 2027-03-06", "Somebody, 1 March")       # 6 March: tomorrow
        for extra in [{}] + [{"permission": text} for text in texts]:
            job = Job(self, {"fi": dict({"data": "on", "source": "veikkaus"}, **extra)})
            self.assertEqual(job.run(FRIDAY, ROUTES, force=True), 0)
            self.assertEqual(job.client.urls, [], extra)
            self.assertEqual(job.doc("fi")["data"], "off")
            self.assertIn("permission", job.log)

    def test_with_permission(self):
        job = Job(self, {"fi": FI_ON})
        self.assertEqual(job.run(FRIDAY, ROUTES), 0, job.log)
        self.assertEqual(job.round(8001, country="fi")["matches"][0]["play_pct"],
                         [50.12, 25.0, 24.88])
        self.assertEqual(job.doc("fi", "results")["rounds"], [])    # no results source
        # popularity fails: the values read before stay
        job.run(FRIDAY + timedelta(hours=2), {"/sport-open-games/": [draws()],
                                              "/popularity": HttpError("down")})
        self.assertEqual(job.round(8001, country="fi")["turnover"], 523300)
        # but not for another match in the same place
        other = draws()
        other["rows"][0]["outcome"]["home"]["name"] = "Another club"
        job.run(FRIDAY + timedelta(hours=4), {"/sport-open-games/": [other],
                                              "/popularity": HttpError("down")})
        self.assertEqual([bool(m["play_pct"]) for m in job.round(8001, country="fi")["matches"]],
                         [False] + [True] * 11)
        # after the close nothing is asked about the closed round, its values stay
        job.run(SALE_STOP + timedelta(hours=1), {"/sport-open-games/": []})
        self.assertFalse(any("popularity" in u for u in job.client.urls))
        self.assertEqual(job.round(8001, country="fi")["turnover"], 523300)

    def test_percentages_are_asked_for_six_open_rounds_at_most(self):
        job = Job(self, {"fi": FI_ON})
        listed = [draws(rid=8000 + i, close=SALE_STOP + timedelta(hours=i)) for i in range(8)]
        job.run(SALE_STOP, {"/sport-open-games/": listed, "/popularity": popularity()})
        self.assertEqual(job.client.urls, [veikkaus.URL_DRAWS] + [
            veikkaus.URL_POPULARITY % (8001 + i) for i in range(6)])    # 8000 is closed

    def test_a_round_that_leaves_the_list_a_minute_early_stays(self):
        """Several rounds of one game may be open, so another one does not take its place."""
        job = Job(self, {"fi": FI_ON})
        later = draws(rid=8002, close=SALE_STOP + timedelta(days=1))
        job.run(FRIDAY, {"/sport-open-games/": [draws(), later], "/popularity": popularity()})
        job.run(SALE_STOP - timedelta(minutes=1), {"/sport-open-games/": [later],
                                                   "/popularity": popularity()})
        self.assertEqual([r["round_id"] for r in job.doc("fi")["rounds"]], [8001, 8002])
        job.run(SALE_STOP, {"/sport-open-games/": [later], "/popularity": popularity()})
        self.assertEqual([r["status"] for r in job.doc("fi")["rounds"]], ["closed", "open"])

    def test_nothing_else_leads_to_the_source(self):
        """Every other way to have the country on, and the source itself has nothing to run."""
        for entry in ({"data": "on", "source": "manual"}, {"data": "on"}, {"source": "veikkaus"},
                      {"data": "on", "source": "norsk_tipping"},
                      dict(FI_ON, data="off"), dict(FI_ON, data="On"), dict(FI_ON, data=True),
                      dict(FI_ON, source="Veikkaus"), dict(FI_ON, source=["veikkaus"])):
            job = Job(self, {"fi": entry})
            self.assertEqual(job.run(FRIDAY, ROUTES, force=True), 0, job.log)
            self.assertEqual(job.client.urls, [], entry)
        job = Job(self, {"no": {"data": "on", "source": "veikkaus",
                                "permission": FI_ON["permission"]}})
        job.run(FRIDAY, ROUTES, force=True)
        self.assertEqual(job.client.urls, [])
        with open(veikkaus.__file__, encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn("__main__", source)
        self.assertNotRegex(source, r"import .*(http|urllib|socket|subprocess|Client)")


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        job = Job(self, {"no": NO_ON})
        job.run(SALE_STOP - timedelta(days=1), {LIVE_INFO: live_info(game())})
        self.coupons = job.doc()
        self.results = job.doc(name="results")

    def bad(self, check, doc, change):
        d = copy.deepcopy(doc)
        change(d)
        self.assertTrue(check(d, "no"), change)

    def test_the_built_files_are_valid(self):
        self.assertEqual(validate.coupons(self.coupons, "no"), [])
        self.assertEqual(validate.results(self.results, "no"), [])
        self.assertTrue(validate.coupons(self.coupons, "fi"))

    def test_coupons_are_checked(self):
        def m(d):
            return d["rounds"][0]["matches"][0]

        for change in (
                lambda d: d.update(schema="1"), lambda d: d.update(extra=1),
                lambda d: d.update(data="maybe"), lambda d: d.update(data="off"),
                lambda d: d.update(next_check_after_s=0),
                lambda d: d.update(generated_at="2027-03-05 14:55"),
                lambda d: d["rounds"][0].update(game="vakio"),
                lambda d: d["rounds"][0].update(round_id="70001"),
                lambda d: d["rounds"][0].update(status="closed"),
                lambda d: d["rounds"][0].update(is_default=False),
                lambda d: d["rounds"][0].update(row_price=0),
                lambda d: d["rounds"][0].update(turnover=1.5),
                lambda d: d["rounds"][0]["matches"].pop(),
                lambda d: d["rounds"].append(d["rounds"][0]),
                lambda d: m(d).update(no=2), lambda d: m(d).update(home=""),
                lambda d: m(d).update(play_pct=[50, 50, 50]),
                lambda d: m(d).update(expert_pct=[1, 2]),
                lambda d: m(d).update(prob=[0.5, 0.3, 0.2]),
                lambda d: m(d).pop("league")):
            self.bad(validate.coupons, self.coupons, change)

    def test_results_are_checked(self):
        def m(d):
            return d["rounds"][0]["matches"][0]

        for change in (
                lambda d: m(d).update(result="1"), lambda d: m(d).update(result="0"),
                lambda d: m(d).update(status="FT"), lambda d: m(d).update(home_goals=1),
                lambda d: m(d).update(status="FT", result="X", home_goals=1, away_goals=0),
                lambda d: m(d).update(official=True), lambda d: m(d).update(drawn=True),
                lambda d: d["rounds"][0].update(prizes=[{"correct": 12}]),
                lambda d: d.update(live_windows=[{"from": "x", "to": "y"}])):
            self.bad(validate.results, self.results, change)

    def test_an_invalid_document_is_not_written(self):
        from unittest import mock
        job = Job(self, {"no": NO_ON, "fi": FI_OFF})
        job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        first = job.text()
        with mock.patch.object(validate, "results", lambda doc, country:
                               ["broken"] if country == "no" else []):
            code = job.run(FRIDAY + timedelta(hours=7), {LIVE_INFO: live_info(game(70002))})
        self.assertEqual(code, 2)
        self.assertEqual(job.text(), first)     # neither of the two files of that country


if __name__ == "__main__":
    unittest.main()
