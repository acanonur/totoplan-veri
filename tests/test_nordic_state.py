"""What is known stays known: a lost, damaged or older state, a wrong clock, odd answers."""

import copy
import json
import os
import random
import unittest
from datetime import timedelta
from unittest import mock

from nordic_data import validate
from nordic_data.sources import norsk_tipping
from tests.nordic_fixtures import (BEFORE_DATE, KICK, LIVE_INFO, SALE_STOP, Job, finished, game,
                                   live_info, set_score, withdraw, z)
from totoplan_data.http import HttpError

FRIDAY = SALE_STOP - timedelta(days=1)
OVER = KICK + timedelta(minutes=115)
DOWN = {LIVE_INFO: HttpError("down"), BEFORE_DATE: HttpError("down")}
NO_ON = {"no": {"data": "on", "source": "norsk_tipping"}}
SUNDAY = SALE_STOP + timedelta(days=1)


class KnownStaysKnownTest(unittest.TestCase):
    """One confirmed sign and one drawn sign are published, and the next coupon is open."""

    def setUp(self):
        self.job = Job(self)
        self.sunday = game(70002, "SUNDAY", SUNDAY)
        self.job.run(FRIDAY, {LIVE_INFO: live_info(game(), self.sunday)})
        self.early = self.read()
        g = withdraw(set_score(game(), 1, 2, 1, confirmed=True), 2, "AWAY", confirmed=True)
        self.job.run(OVER, {LIVE_INFO: live_info(self.sunday), BEFORE_DATE: g})
        self.now = OVER + timedelta(minutes=5)
        self.check()

    def read(self):
        with open(self.job.state, encoding="utf-8") as f:
            return json.load(f)

    def write(self, state):
        with open(self.job.state, "w", encoding="utf-8") as f:
            f.write(state if isinstance(state, str) else json.dumps(state))

    def check(self, msg=None):
        self.assertEqual([self.job.match(no)["result"] for no in (1, 2, 3)], ["1", "2", None], msg)
        self.assertTrue(self.job.match(2)["drawn"], msg)
        self.assertEqual(self.job.round(70002)["status"], "open", msg)
        self.assertIsNotNone(self.job.round(70002, "results"), msg)

    def test_a_lost_or_unreadable_state_with_the_source_down(self):
        for text in (None, "", "{", "[]", '{"version": 0, "countries": {}}', "[" * 100000,
                     '{"version": 1, "countries": {"no": {"rounds": []}}}',
                     '{"version": 1, "countries": {"no": 7}}', '{"version": 1, "countries": 7}'):
            if text is None:
                os.remove(self.job.state)
            else:
                self.write(text)
            self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
            self.check(text)
            self.now += timedelta(minutes=5)
        # the coupon is followed on, and its other signs still come
        self.assertEqual(self.job.run(self.now, {LIVE_INFO: live_info(self.sunday),
                                                 BEFORE_DATE: finished()}), 0)
        self.assertEqual(self.job.match(3)["result"], "1")
        os.remove(self.job.state)
        self.assertEqual(self.job.run(self.now + timedelta(minutes=5), DOWN), 0, self.job.log)
        self.assertEqual(self.job.match(3)["result"], "1")
        self.assertEqual(self.job.round(name="results")["prizes"][1]["winners"], 40)

    def test_a_coupon_known_only_from_the_results_is_followed_on(self):
        """Three hours after its close it is no longer in coupons.json."""
        self.now = SALE_STOP + timedelta(hours=4)
        self.job.run(self.now, DOWN)
        self.assertIsNone(self.job.round())
        os.remove(self.job.state)
        g = withdraw(withdraw(game(), 4, "DRAW", confirmed=True), 5)
        self.assertEqual(self.job.run(self.now + timedelta(minutes=5), {
            LIVE_INFO: live_info(self.sunday), BEFORE_DATE: g}), 0, self.job.log)
        self.assertNotIn("Traceback", self.job.log)
        self.assertEqual([self.job.match(no)["result"] for no in (1, 2, 4)], ["1", "2", "X"])
        self.assertTrue(self.job.match(5)["postponed"])
        self.assertIsNone(self.job.round())

    def test_an_older_state(self):
        """The state of a run whose files were never published, or an older copy of it."""
        self.write(self.early)
        self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
        self.check()
        self.assertIn("older than the published files", self.job.log)
        self.job.run(self.now + timedelta(minutes=5), DOWN)
        self.assertNotIn("older than the published files", self.job.log)

    def test_newer_files_that_know_less(self):
        """Written by a run with an older state: the signs of this state still count."""
        known = self.read()
        self.write(self.early)
        for name in ("coupons", "results"):
            os.remove(self.job.path("no", name))
        self.job.run(self.now, DOWN)
        self.assertEqual(self.job.match(1)["status"], "NS")
        self.write(known)
        self.assertEqual(self.job.run(self.now + timedelta(minutes=5), DOWN), 0, self.job.log)
        self.check()

    def test_a_corrected_sign_is_not_taken_back_by_an_older_state(self):
        first = self.read()
        g = set_score(game(), 1, 2, 2, confirmed=True)
        self.job.run(self.now, {LIVE_INFO: live_info(self.sunday), BEFORE_DATE: g})
        self.assertEqual(self.job.match(1)["result"], "X")
        self.write(first)
        self.job.run(self.now + timedelta(minutes=5), DOWN)
        self.assertEqual(self.job.match(1)["result"], "X")

    def test_damage_inside_the_state(self):
        def matches(r):
            return r["results"]

        for change in (
                lambda r: r.clear(), lambda r: r.pop("closes_at"), lambda r: r.update(closes_at=7),
                lambda r: r.update(closes_at="0999-01-01T00:00:00Z"),
                lambda r: r.update(source=None), lambda r: r.update(source=[]),
                lambda r: r.update(round_id=70003), lambda r: r.update(week="9"),
                lambda r: r.update(matches=None), lambda r: r["matches"].pop(),
                lambda r: r["matches"][0].update(home="\x00"), lambda r: r.update(results=7),
                lambda r: r.update(results=None), lambda r: r.pop("results"),
                lambda r: r.update(results=[]),
                lambda r: matches(r).pop(), lambda r: matches(r)[0].update(result="0"),
                lambda r: matches(r)[0].pop("official"), lambda r: matches(r).reverse(),
                lambda r: r.update(prizes="none"), lambda r: r.update(tried_at=[]),
                lambda r: r.update(told_at="x"), lambda r: r.update(listed="x")):
            for rid in ("70001", "70002"):
                bad = self.read()       # as old as the files: only the damage counts
                change(bad["countries"]["no"]["rounds"][rid])
                self.write(bad)
                self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
                self.check(change)
                self.now += timedelta(seconds=10)       # the coupon must not leave its file
        for value in (None, 7, "x", [], {"70001": 7, "70002": []}):
            bad = self.read()
            bad["countries"]["no"]["rounds"] = value
            bad["countries"]["no"]["tried_at"] = value
            self.write(bad)
            self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
            self.check(value)
            self.now += timedelta(minutes=5)

    def test_half_a_character_in_the_state_can_be_written_again(self):
        bad = self.read()
        bad["countries"]["no"]["rounds"]["70001"]["note"] = "\ud800"
        self.write(bad)
        self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
        self.assertEqual(self.read()["countries"]["no"]["rounds"]["70001"]["note"], "\ud800")
        self.check()

    def test_lost_files_come_back_from_the_state(self):
        for name in ("coupons", "results"):
            for text in (None, "{", '{"schema": 1}'):
                if text is None:
                    os.remove(self.job.path("no", name))
                else:
                    with open(self.job.path("no", name), "w", encoding="utf-8") as f:
                        f.write(text)
                self.assertEqual(self.job.run(self.now, DOWN), 0, self.job.log)
                self.check(name)

    def test_off_and_on_again(self):
        self.job.configure({"no": {"data": "off", "source": "norsk_tipping"}})
        self.job.run(self.now)
        self.assertEqual(self.job.doc(name="results")["rounds"], [])
        self.job.configure(NO_ON)
        self.assertEqual(self.job.run(self.now + timedelta(days=1, hours=-9), DOWN), 0)
        self.check()

    def test_typed_and_loaded_signs_after_a_loss(self):
        rows = [{"home": "A", "away": "B"}] * 12
        self.job.manual("no", {"rounds": [
            {"game": "tipping", "round_id": rid, "title": "T", "closes_at": z(closes),
             "cancelled": rid == 5001, "matches": rows,
             "results": [{"no": no, "status": "FT", "result": "X"}]}
            for rid, no, closes in ((70001, 3, SALE_STOP), (5001, 1, SUNDAY))]})
        self.job.run(self.now, DOWN)
        os.remove(self.job.state)
        self.job.manual("no", "{ not json")
        for minutes in (5, 10):
            self.assertEqual(self.job.run(self.now + timedelta(minutes=minutes), DOWN), 2)
            self.assertEqual([self.job.match(no)["result"] for no in (1, 2, 3)], ["1", "2", "X"])
            self.assertEqual(self.job.match(1, 5001)["result"], "X")
            self.assertEqual(self.job.round(5001)["status"], "cancelled")


class ClockTest(unittest.TestCase):
    def test_a_clock_that_was_ahead_once(self):
        job = Job(self)
        g = game(sale_stop=SALE_STOP + timedelta(days=9))
        routes = {LIVE_INFO: live_info(g)}
        job.run(FRIDAY, routes)
        for ahead in (timedelta(hours=11), timedelta(days=8)):
            now = FRIDAY + ahead / 100
            self.assertEqual(job.run(now + ahead, routes), 0)
            self.assertEqual(job.doc()["generated_at"], z(now + ahead))
            self.assertEqual(job.run(now + timedelta(minutes=5), routes), 0)
            self.assertEqual(len(job.client.urls), 1)
            for name in ("coupons", "results"):
                self.assertEqual(job.doc(name=name)["generated_at"], z(now + timedelta(minutes=5)))
            job.run(now + timedelta(minutes=10), routes)
            self.assertEqual(job.client.urls, [])

    def test_a_clock_that_was_ahead_during_play(self):
        """A file from the future would look fresh for hours. The time is put right once; after
        that a source that is silent does not make the file look fresh."""
        job = Job(self)
        g = game()
        for no in range(1, 11):
            set_score(g, no, 0, 0)
        job.run(FRIDAY, {LIVE_INFO: live_info(game())})
        job.run(KICK + timedelta(hours=2), {LIVE_INFO: live_info(g), BEFORE_DATE: game(60000)})
        now = KICK + timedelta(minutes=10)
        for minutes in range(0, 90, 5):
            job.run(now + timedelta(minutes=minutes), DOWN)
            self.assertEqual((job.match()["status"], job.doc(name="results")["generated_at"]),
                             ("LIVE", z(now)))


class WritingTest(unittest.TestCase):
    def test_the_files_are_small(self):
        """Five weeks of three coupons and the three open ones."""
        job = Job(self)
        days = [("SATURDAY", 0), ("SUNDAY", 1), ("MIDWEEK", 4)]
        for week in range(6):
            open_ones = [game(70000 + 10 * week + i, day, SALE_STOP + timedelta(days=7 * week + n))
                         for i, (day, n) in enumerate(days)]
            first = SALE_STOP + timedelta(days=7 * week)
            job.run(first - timedelta(days=1), {LIVE_INFO: live_info(*open_ones)})
            if week == 5:
                break
            for i, (day, n) in enumerate(days):
                over = finished(70000 + 10 * week + i, day=day, sale_stop=first + timedelta(days=n))
                self.assertEqual(job.run(first + timedelta(days=n, hours=6), {
                    LIVE_INFO: live_info(), BEFORE_DATE: over}), 0, job.log)
        results = job.doc(name="results")
        self.assertEqual(len(results["rounds"]), 18)
        self.assertEqual(sum(m["status"] == "FT" for r in results["rounds"] for m in r["matches"]),
                         15 * 12)
        for name, limit in (("coupons", 15000), ("results", 50000)):
            text = job.text(name=name)
            self.assertLess(len(text.encode("utf-8")), limit)
            self.assertEqual(text, json.dumps(job.doc(name=name), ensure_ascii=False,
                                              separators=(",", ":")) + "\n")

    def test_one_bad_round_does_not_hold_back_the_others(self):
        job = Job(self)
        real = norsk_tipping.parse_coupon

        def odd(g, day):
            r = real(g, day)
            return dict(r, week=99) if r["round_id"] == 70002 else r

        with mock.patch.object(norsk_tipping, "parse_coupon", odd):
            self.assertEqual(job.run(FRIDAY, {LIVE_INFO: live_info(
                game(), game(70002, "SUNDAY", SUNDAY))}), 0, job.log)
        self.assertEqual([r["round_id"] for r in job.doc()["rounds"]], [70001])
        self.assertIn("round 70002 is not published", job.log)

    def test_the_try_counts_also_when_nothing_can_be_written(self):
        job = Job(self, NO_ON)
        with mock.patch.object(validate, "coupons", lambda doc, country: (
                ["broken"] if len(doc["rounds"]) > 1 else [])):
            routes = {LIVE_INFO: live_info(game(), game(70002, "SUNDAY", SUNDAY))}
            self.assertEqual(job.run(FRIDAY, routes), 2)
            self.assertEqual(len(job.client.urls), 1)
            self.assertFalse(os.path.exists(job.path("no", "coupons")))
            self.assertEqual(job.run(FRIDAY + timedelta(minutes=5), routes), 0)
            self.assertEqual(job.client.urls, [])


class OddAnswersTest(unittest.TestCase):
    """Answers with random damage: what is published was confirmed, and it stays."""

    JUNK = (None, True, False, 0, -1, 1.5, 10 ** 30, "", "x", "\ud800", "<b>x</b>", "HOME", [], {},
            [[]], "9999-12-31T23:59:59Z", "0001-01-01T00:00:00+14:00")

    def damage(self, rng, doc):
        for _ in range(rng.choice((0, 1, 1, 2, 3))):
            node = doc
            while True:
                key = rng.choice(list(node) if isinstance(node, dict) else range(len(node)))
                if isinstance(node[key], (dict, list)) and node[key] and rng.random() > 0.1:
                    node = node[key]
                    continue
                how = rng.random()
                if how < 0.3 and len(node) > 1:
                    del node[key]
                elif how < 0.4 and isinstance(node, list):
                    node.append(copy.deepcopy(node[key]))
                else:
                    node[key] = rng.choice(self.JUNK)
                break
        return doc

    def confirmed(self, g):
        """{number: sign} the operator confirms in this answer about our coupon."""
        ms = g.get("matches") if isinstance(g, dict) else None
        if not (isinstance(ms, list) and len(ms) == 12 and all(isinstance(m, dict) for m in ms)
                and type(g.get("gameEngineBetObjectId")) is int
                and g["gameEngineBetObjectId"] == 70001):
            return {}
        numbers = [m.get("gameEngineSortingNumber") for m in ms]
        if any(type(n) is not int for n in numbers) or sorted(numbers) != list(range(1, 13)):
            return {}
        out = {}
        for no, m in zip(numbers, ms):
            full = m["results"].get("fullTime") if isinstance(m.get("results"), dict) else None
            if isinstance(full, dict) and full.get("gameEngineConfirmation") is True:
                sign = full.get("outcome")
                if sign in ("HOME", "DRAW", "AWAY"):
                    out[no] = {"HOME": "1", "DRAW": "X", "AWAY": "2"}[sign]
        return out

    def test_only_confirmed_signs_and_all_of_them(self):
        shown = 0
        for seed in range(15):
            rng = random.Random(seed)
            job = Job(self, NO_ON)
            job.run(FRIDAY, {LIVE_INFO: live_info(game())})
            scores = [(rng.randint(0, 2), rng.randint(0, 2)) for _ in range(12)]
            known = {}
            for tick in range(30):
                g = game(status="DONE" if tick > 25 else "OPENED")
                for no, (home, away) in enumerate(scores, 1):
                    set_score(g, no, home, away, confirmed=no * 2 < tick)
                day = self.damage(rng, {"dayType": "SATURDAY", "game": copy.deepcopy(g)})
                answers = {LIVE_INFO: {"gameDays": [day]}, BEFORE_DATE: self.damage(rng, g)}
                for key in answers:
                    if rng.random() < 0.3:
                        answers[key] = HttpError("down")
                now = KICK + timedelta(minutes=90 + 10 * tick)
                self.assertEqual(job.run(now, answers), 0, job.log)
                self.assertNotIn("Traceback", job.log)
                for key, doc in answers.items():
                    if any(key in u for u in job.client.urls) and not isinstance(doc, HttpError):
                        said = doc["gameDays"][0].get("game") if key == LIVE_INFO else doc
                        for no, sign in self.confirmed(said).items():
                            known.setdefault(no, set()).add(sign)
                for m in job.round(name="results")["matches"]:
                    where = "seed %d tick %d match %d" % (seed, tick, m["no"])
                    if m["status"] == "FT":
                        shown += 1
                        self.assertIn(m["result"], known.get(m["no"], ()), where)
                    else:
                        self.assertNotIn(m["no"], known, where)
                self.assertEqual(validate.coupons(job.doc(), "no"), [])
                self.assertEqual(validate.results(job.doc(name="results"), "no"), [])
        self.assertGreater(shown, 2000)


if __name__ == "__main__":
    unittest.main()
