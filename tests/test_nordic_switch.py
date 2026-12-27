"""The switch (off, on), typed rounds, Finland, and the validators."""

import copy
import os
import unittest
from datetime import datetime, timedelta, timezone

from nordic_data import validate
from nordic_data.sources import veikkaus
from tests.nordic_fixtures import CLUBS, LIVE_INFO, SALE_STOP, Job, game, live_info, z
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
        self.assertEqual(conf["no"], {"data": "on", "source": "norsk_tipping"})
        self.assertEqual(conf["fi"], {"data": "off", "source": "manual"})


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


FI_ON = {"data": "on", "source": "veikkaus", "permission": "test only: nobody, never"}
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

    def test_refused_without_permission(self):
        for extra in ({}, {"permission": ""}, {"permission": "  "}, {"permission": True}):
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
        # after the close nothing is asked about the closed round, its values stay
        job.run(SALE_STOP + timedelta(hours=1), {"/sport-open-games/": []})
        self.assertFalse(any("popularity" in u for u in job.client.urls))
        self.assertEqual(job.round(8001, country="fi")["turnover"], 523300)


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
