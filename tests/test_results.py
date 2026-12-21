"""Pure rules of results.json: parsing, merging, what to ask, document and publishing."""

import copy
import unittest
from datetime import timedelta

from tests import results_data as d
from totoplan_data import results, results_validate, state as state_mod
from totoplan_data.report import Report
from totoplan_data.sources import livescore
from totoplan_data.timeutil import iso_z

KICK = d.KICK
LATER = KICK + timedelta(hours=2)


def minutes(n):
    return KICK + timedelta(minutes=n)


def merge(old=None, op=None, live=None, now=LATER):
    report = Report()
    return results.merge_match(old or d.entry(), op, live, now, report), report


def final_entry(sign="1", score=(2, 0)):
    return d.entry(status="FT", result=sign, home_goals=score[0], away_goals=score[1],
                   official=True, changed_at=iso_z(LATER))


class OperatorParsingTest(unittest.TestCase):
    def test_goals_and_draw_sign_zero(self):
        m = d.op_match(sign=0, home=0, away=0, noter=0)
        self.assertEqual((m.result, m.home_goals, m.away_goals, m.drawn), (0, 0, 0, False))

    def test_not_played_is_null_never_zero(self):
        m = d.op_match()
        self.assertEqual((m.result, m.home_goals, m.away_goals, m.drawn), (None,) * 3 + (False,))

    def test_notary_draw_without_a_score_object(self):
        item = d.op_item(1, 2, noter=1)
        item["match"]["score"] = None
        m = d.operator.parse_matches({"isSucceed": True, "object": [item]})[0]
        self.assertEqual((m.result, m.home_goals, m.away_goals, m.drawn), (2, None, None, True))

    def test_garbage_goals_are_unknown(self):
        m = d.op_match(sign=1, home="2", away=True)
        self.assertEqual((m.home_goals, m.away_goals), (None, None))


class LiveParsingTest(unittest.TestCase):
    def one(self, **kw):
        return livescore.parse(d.live_payload(d.event(1, **kw)))[d.ext(1)]

    def test_types_and_displays_are_kept(self):
        for type_, display in (("PLAYING", "90+"), ("PLAYING", "İY"), ("PLAYED", "MS"),
                               ("POSTPONED", "ERT"), ("SUSPENDED", "YK"), ("SOMETHING", "?")):
            m = self.one(type_=type_, display=display)
            self.assertEqual((m.type, m.display), (type_, display))
        self.assertEqual(self.one().kickoff, KICK)

    def test_missing_score_is_none_never_zero(self):
        m = self.one(type_="FIXTURE", score=None)
        self.assertEqual((m.home_goals, m.away_goals), (None, None))
        m = self.one(score=("1", None))
        self.assertEqual((m.home_goals, m.away_goals), (None, None))
        m = self.one(score=(0, 0))
        self.assertEqual((m.home_goals, m.away_goals), (0, 0))

    def test_empty_day_and_broken_events(self):
        self.assertEqual(livescore.parse({"status": {}, "competitions": []}), {})
        got = livescore.parse({"competitions": [None, {"events": None}, {"events": [
            None, "x", {}, {"sbsEventId": "7"}, {"sbsEventId": 0},
            {"sbsEventId": 5, "matchStatus": None, "currentScore": [], "matchDate": "soon"}]}]})
        self.assertEqual(list(got), [5])
        self.assertIsNone(got[5].kickoff)

    def test_garbage_answer_raises(self):
        for payload in (None, [], "x", {}, {"competitions": {}}):
            with self.assertRaises(livescore.LiveScoreError):
                livescore.parse(payload)


class MergeOperatorTest(unittest.TestCase):
    def test_sign_makes_an_official_final(self):
        m, _ = merge(op=d.op_match(sign=1, home=2, away=1))
        self.assertEqual((m["status"], m["result"], m["home_goals"], m["away_goals"], m["official"]),
                         ("FT", "1", 2, 1, True))
        self.assertEqual(m["changed_at"], iso_z(LATER))

    def test_draw_0_0_is_ft_0(self):
        m, _ = merge(op=d.op_match(sign=0, home=0, away=0))
        self.assertEqual((m["status"], m["result"], m["home_goals"], m["away_goals"]),
                         ("FT", "0", 0, 0))

    def test_replaces_a_provisional_sign_with_a_warning(self):
        old = d.entry(status="FT", result="1", home_goals=1, away_goals=0)
        m, report = merge(old, op=d.op_match(sign=0, home=1, away=1))
        self.assertEqual((m["result"], m["official"], m["home_goals"]), ("0", True, 1))
        self.assertIn("provisional sign was 1", report.warnings[0])

    def test_replaces_an_older_official_sign_and_clears_flags(self):
        m, _ = merge(final_entry(), op=d.op_match(sign=2, home=0, away=1))
        self.assertEqual((m["result"], m["away_goals"]), ("2", 1))
        old = d.entry(status="NS", postponed=True)
        m, _ = merge(old, op=d.op_match(sign=2, noter=1))
        self.assertEqual((m["status"], m["result"], m["drawn"], m["postponed"], m["home_goals"]),
                         ("FT", "2", True, False, None))

    def test_drawn_sign_drops_a_score(self):
        m, _ = merge(op=d.op_match(sign=1, home=3, away=0, noter=1))
        self.assertEqual((m["drawn"], m["home_goals"], m["away_goals"]), (True, None, None))

    def test_sign_without_score_is_published_with_a_warning(self):
        m, report = merge(op=d.op_match(sign=1))
        self.assertEqual((m["status"], m["result"], m["home_goals"]), ("FT", "1", None))
        self.assertTrue(report.warnings)

    def test_withdrawn_sign_keeps_the_old_one(self):
        old = final_entry()
        m, report = merge(old, op=d.op_match(), live=d.live("PLAYING"))
        self.assertEqual(m, old)
        self.assertIn("no longer", report.warnings[0])
        m, report = merge(old, live=d.live("PLAYING"))  # not asked: silent
        self.assertEqual((m, report.warnings), (old, []))

    def test_moved_kickoff_follows_the_operator_and_is_no_change(self):
        later = KICK + timedelta(days=1)
        m, _ = merge(op=d.op_match(kick=later))
        self.assertEqual((m["kickoff"], m["changed_at"]), (iso_z(later), None))


class MergeLiveTest(unittest.TestCase):
    def check(self, m, status, goals=(None, None), result=None):
        self.assertEqual((m["status"], (m["home_goals"], m["away_goals"]), m["result"]),
                         (status, goals, result))

    def test_playing_minute_stoppage_and_half_time(self):
        for display in ("2'", "47'", "45+2'", "90+", "90'", "İY"):
            m, _ = merge(live=d.live("PLAYING", display, (0, 0)))
            self.check(m, "LIVE", (0, 0))
            self.assertFalse(m["extra_time"], display)

    def test_playing_without_a_score(self):
        for score in (None, (1, None)):
            m, _ = merge(live=d.live("PLAYING", score=score))
            self.check(m, "LIVE")

    def test_extra_time_keeps_the_score_of_90_minutes(self):
        old = d.entry(status="LIVE", home_goals=1, away_goals=1)
        for display in ("91'", "105'", "UZ", "Uzatma", "PEN", "Penaltılar", "ET"):
            m, _ = merge(old, live=d.live("PLAYING", display, (3, 2)))
            self.check(m, "LIVE", (1, 1))
            self.assertTrue(m["extra_time"], display)
        m, _ = merge(live=d.live("PLAYING", "105'", (3, 2)))
        self.check(m, "LIVE")
        # once normal time is over, it stays so: no provisional FT from the longer score
        old = d.entry(status="LIVE", home_goals=1, away_goals=1, extra_time=True)
        for live in (d.live("PLAYING", "İY", (2, 1)), d.live("PLAYED", "MS", (2, 1))):
            m, _ = merge(old, live=live)
            self.check(m, "LIVE", (1, 1))
            self.assertTrue(m["extra_time"])
        m, _ = merge(old, op=d.op_match(sign=0, home=1, away=1))
        self.assertEqual((m["status"], m["result"], m["extra_time"]), ("FT", "0", False))

    def test_played_ms_is_a_provisional_final(self):
        for score, sign in (((3, 1), "1"), ((0, 0), "0"), ((0, 2), "2")):
            m, _ = merge(live=d.live("PLAYED", "MS", score))
            self.check(m, "FT", score, sign)
            self.assertFalse(m["official"])

    def test_late_correction_of_a_provisional_final(self):
        old = d.entry(status="FT", result="1", home_goals=1, away_goals=0)
        m, _ = merge(old, live=d.live("PLAYED", "MS", (1, 1)))
        self.check(m, "FT", (1, 1), "0")

    def test_played_without_score_or_with_another_display_stays_live(self):
        old = d.entry(status="LIVE", home_goals=1, away_goals=0)
        m, report = merge(old, live=d.live("PLAYED", "MS", None))
        self.check(m, "LIVE", (1, 0))
        self.assertIn("without a score", report.warnings[0])
        m, _ = merge(old, live=d.live("PLAYED", "UZS", (3, 2)))
        self.check(m, "LIVE", (1, 0))
        self.assertTrue(m["extra_time"])
        m, _ = merge(live=d.live("PLAYED", "MS", None))
        self.check(m, "LIVE")
        ft = d.entry(status="FT", result="1", home_goals=1, away_goals=0)
        m, _ = merge(ft, live=d.live("PLAYED", "MS", None))
        self.assertEqual(m, ft)

    def test_postponed_suspended_cancelled(self):
        old = d.entry(status="LIVE", home_goals=1, away_goals=0)
        for type_ in ("POSTPONED", "SUSPENDED", "CANCELLED", "ABANDONED"):
            m, _ = merge(old, live=d.live(type_, "ERT", None))
            self.check(m, "NS")
            self.assertTrue(m["postponed"], type_)

    def test_postponed_then_decided(self):
        old, _ = merge(live=d.live("POSTPONED", "ERT", None))
        m, _ = merge(old, op=d.op_match(sign=0, noter=1), now=LATER + timedelta(days=2))
        self.assertEqual((m["status"], m["result"], m["drawn"], m["postponed"]),
                         ("FT", "0", True, False))

    def test_fixture_never_goes_back_from_ft(self):
        ft = d.entry(status="FT", result="1", home_goals=1, away_goals=0)
        m, _ = merge(ft, live=d.live("FIXTURE", "17:00", None))
        self.assertEqual(m, ft)
        m, _ = merge(d.entry(status="LIVE"), live=d.live("FIXTURE", "17:00", None))
        self.check(m, "NS")

    def test_unknown_type_and_no_data_keep_the_old(self):
        old = d.entry(status="LIVE", home_goals=2, away_goals=2, changed_at=iso_z(KICK))
        m, report = merge(old, live=d.live("MYSTERY", "?", (9, 9)))
        self.assertEqual(m, old)
        self.assertIn("MYSTERY", report.warnings[0])
        self.assertEqual(merge(old)[0], old)

    def test_stuck_playing_stays_live_until_the_operator(self):
        old = d.entry(status="LIVE", home_goals=3, away_goals=2, changed_at=iso_z(LATER))
        late = KICK + timedelta(days=2)
        m, _ = merge(old, live=d.live("PLAYING", "90+", (3, 2)), now=late)
        self.assertEqual(m, old)
        m, _ = merge(old, op=d.op_match(sign=1, home=3, away=2), now=late)
        self.check(m, "FT", (3, 2), "1")


class JoinTest(unittest.TestCase):
    def need(self, no, ext=None, home=None, away=None, kickoff=KICK):
        return results.Need(1, no, kickoff, ext, home or d.team(no, 0), away or d.team(no, 1))

    def join(self, needs, *events, report=None):
        return results.join_live(needs, livescore.parse(d.live_payload(*events)), report)

    def test_by_id_and_a_different_kickoff_is_only_logged(self):
        report = Report()
        got = self.join([self.need(1, d.ext(1))], d.event(1, kick=minutes(30)), report=report)
        self.assertIn((1, 1), got)
        self.assertIn("live kick-off", report.infos[0])
        self.assertEqual(self.join([self.need(1, 999)], d.event(1)), {})

    def test_unknown_id_needs_equal_kickoff_and_a_shared_word(self):
        self.assertIn((1, 1), self.join([self.need(1)], d.event(1, ext_id=1, home="Akmar")))
        self.assertEqual(self.join([self.need(1)], d.event(1, ext_id=1, kick=minutes(1))), {})
        self.assertEqual(self.join([self.need(1)], d.event(9, ext_id=1)), {})

    def test_the_best_match_must_be_unique(self):
        two = [d.event(1, ext_id=1), d.event(1, ext_id=2)]
        self.assertEqual(self.join([self.need(1)], *two), {})
        rivals = [self.need(1, home="Akmar Spor", away="Zzz"),
                  self.need(2, home="Akmar Birlik", away="Yyy")]
        self.assertEqual(self.join(rivals, d.event(1, ext_id=1, away="Qqq")), {})

    def test_an_event_claimed_by_id_is_not_reused(self):
        needs = [self.need(1, d.ext(1)), self.need(2, home=d.team(1, 0), away=d.team(1, 1))]
        self.assertEqual(list(self.join(needs, d.event(1))), [(1, 1)])


class AskTest(unittest.TestCase):
    def needs(self, now, st=None, previous=None, force=False):
        programs = results.kept_programs(st or d.state(), previous, now, Report())
        return ([p.program_no for p in results.operator_needs(programs, now, force)],
                results.live_needs(programs, now, force))

    def done(self, st, now, **change):
        """A previous document with every match official."""
        programs = results.kept_programs(st, None, now, Report())
        doc = results.build_document(
            [results.merge_program(p, {}, now, Report()) for p in programs], now)
        for m in doc["programs"][0]["matches"]:
            m.update(status="FT", result="1", home_goals=1, away_goals=0, official=True,
                     changed_at=iso_z(now))
            m.update(change)
        doc["programs"][0]["state"] = "final"
        return doc

    def test_before_the_first_kickoff_nothing(self):
        self.assertEqual(self.needs(KICK - timedelta(minutes=6)), ([], []))
        self.assertEqual(self.needs(KICK - timedelta(days=3)), ([], []))

    def test_edges(self):
        operator, live = self.needs(KICK - timedelta(minutes=5))
        self.assertEqual((operator, len(live)), ([], 15))
        self.assertEqual(self.needs(minutes(105))[0], [])
        self.assertEqual(self.needs(minutes(106))[0], [d.NUMBER])

    def test_a_provisional_final_is_checked_for_six_hours(self):
        previous = self.done(d.state(), minutes(130), official=False)
        previous["programs"][0]["state"] = "running"
        self.assertEqual(len(self.needs(minutes(359), previous=previous)[1]), 15)
        operator, live = self.needs(minutes(360), previous=previous)
        self.assertEqual((operator, live), ([d.NUMBER], []))
        self.assertEqual(len(self.needs(minutes(360), previous=previous, force=True)[1]), 15)

    def test_no_ids_asks_the_operator(self):
        early = KICK - timedelta(days=3)
        self.assertEqual(self.needs(early, d.state(ids=False))[0], [d.NUMBER])
        st = d.state()
        st["programs"][str(d.NUMBER)]["ext"] = [0] * 15
        self.assertEqual(self.needs(early, st)[0], [d.NUMBER])
        self.assertEqual(self.needs(early, d.state(ids=False, round_id=None))[0], [])

    def test_clean_ids(self):
        self.assertEqual(results.clean_ids([5, 0, 6, 6] + list(range(10, 21))),
                         [5, None, None, None] + list(range(10, 21)))
        self.assertEqual(results.clean_ids([1, 2]), [None] * 15)

    def test_after_midnight_in_turkey(self):
        kick = KICK.replace(hour=20, minute=30)  # 23:30 in Turkey
        need = self.needs(kick + timedelta(hours=1), d.state(kick=kick))[1][0]
        self.assertEqual(results.turkish_day(need.kickoff), "2026-12-26")
        self.assertEqual(results.turkish_day(need.kickoff, plus=1), "2026-12-27")

    def test_old_programme_with_a_missing_sign_is_still_asked(self):
        operator, live = self.needs(KICK + timedelta(days=20))
        self.assertEqual((operator, len(live)), ([d.NUMBER], 15))

    def test_final_programme_looks_back_for_48_hours(self):
        previous = self.done(d.state(ids=False), minutes(130))
        st = d.state(ids=False)
        even = KICK + timedelta(hours=18)  # 08:00 UTC
        self.assertEqual(self.needs(even, st, previous), ([d.NUMBER], []))
        self.assertEqual(self.needs(even + timedelta(minutes=15), st, previous), ([], []))
        self.assertEqual(self.needs(even + timedelta(hours=1), st, previous), ([], []))
        self.assertEqual(self.needs(even + timedelta(hours=1), st, previous, force=True),
                         ([d.NUMBER], []))
        self.assertEqual(self.needs(KICK + timedelta(hours=48), st, previous), ([], []))
        self.assertEqual(self.needs(KICK + timedelta(hours=48), st, previous, force=True), ([], []))

    def test_operator_budget(self):
        st = state_mod.empty()
        for i in range(9):
            d.state(kick=KICK - timedelta(days=i), number=400 - i, round_id=900 - i, state_doc=st)
        operator, live = self.needs(LATER, st)
        self.assertEqual(operator, [400, 399, 398, 397, 396, 395])
        self.assertEqual(live[0].kickoff, KICK)


class KeptTest(unittest.TestCase):
    def test_age_count_order_and_previous_file(self):
        st = state_mod.empty()
        for i in range(14):
            d.state(kick=KICK - timedelta(days=2 * i), number=400 - i, state_doc=st)
        d.state(kick=KICK - timedelta(days=36), number=300, state_doc=st)
        programs = results.kept_programs(st, None, LATER, Report())
        self.assertEqual([p.program_no for p in programs], list(range(400, 388, -1)))
        previous = results.build_document(
            [results.merge_program(p, {}, LATER, Report()) for p in programs], LATER)
        again = results.kept_programs(state_mod.empty(), previous, LATER, Report())
        self.assertEqual([p.program_no for p in again], [p.program_no for p in programs])
        self.assertEqual(again[0].round_id, d.ROUND)  # written into the file
        gone = results.kept_programs(state_mod.empty(), previous, KICK + timedelta(days=36),
                                     Report())
        self.assertEqual(gone, [])

    def test_names_from_the_bulletin_kickoff_from_the_previous_file(self):
        st = d.state()
        previous = results.build_document(
            [results.merge_program(d.program(st), {}, LATER, Report())], LATER)
        previous["programs"][0]["matches"][0]["home"] = "Old name"
        previous["programs"][0]["matches"][0]["kickoff"] = iso_z(minutes(60))
        first = d.program(st, previous).matches[0]
        self.assertEqual((first["home"], first["kickoff"]), (d.team(1, 0), iso_z(minutes(60))))

    def test_incomplete_or_broken_state_entries_are_left_out(self):
        st = d.state()
        st["programs"]["401"] = {"round_id": 1}
        st["programs"]["402"] = copy.deepcopy(st["programs"][str(d.NUMBER)])
        del st["programs"]["402"]["bulletin"]["matches"][3]["kickoff"]
        st["programs"]["x"] = 5
        report = Report()
        programs = results.kept_programs(st, None, LATER, report)
        self.assertEqual([p.program_no for p in programs], [d.NUMBER])
        self.assertIn("402", report.warnings[0])


class DocumentTest(unittest.TestCase):
    def doc(self, now, st=None, previous=None):
        programs = results.kept_programs(st or d.state(), previous, now, Report())
        doc = results.build_document(
            [results.merge_program(p, {}, now, Report()) for p in programs], now)
        self.assertEqual(results_validate.validate(doc), [])
        return doc

    def test_schema_and_states(self):
        doc = self.doc(KICK - timedelta(hours=1))
        self.assertEqual(set(doc), {"schema_version", "generated_at", "live_windows", "programs"})
        p = doc["programs"][0]
        self.assertEqual(set(p), {"program_no", "season", "week", "closes_at", "state", "matches",
                                  "round_id"})
        self.assertEqual((p["state"], p["season"], p["week"]), ("upcoming", "2026-2027", 20))
        self.assertEqual(set(p["matches"][0]), {
            "no", "home", "away", "kickoff", "status", "home_goals", "away_goals", "result",
            "official", "postponed", "drawn", "extra_time", "changed_at"})
        self.assertEqual(self.doc(KICK)["programs"][0]["state"], "running")

    def test_live_windows_merge_and_shrink(self):
        st = d.state()
        ms = st["programs"][str(d.NUMBER)]["bulletin"]["matches"]
        ms[1]["kickoff"] = iso_z(minutes(185))   # touches the first window
        ms[2]["kickoff"] = iso_z(minutes(1000))  # apart
        doc = self.doc(KICK - timedelta(days=1), st)
        self.assertEqual(doc["live_windows"], [
            {"from": iso_z(minutes(-5)), "to": iso_z(minutes(365))},
            {"from": iso_z(minutes(995)), "to": iso_z(minutes(1180))}])
        self.assertEqual(len(self.doc(minutes(365), st)["live_windows"]), 1)
        doc = self.doc(KICK, st)
        for m in doc["programs"][0]["matches"]:
            if m["no"] != 3:
                m.update(status="FT", result="0", home_goals=0, away_goals=0)
        doc["programs"][0]["matches"][2]["postponed"] = True
        self.assertEqual(results.live_windows(doc["programs"], KICK), [])

    def test_at_most_40_windows(self):
        st = state_mod.empty()
        for i in range(4):
            d.state(kick=KICK + timedelta(days=10 * i), number=400 + i, state_doc=st)
            for j, m in enumerate(st["programs"][str(400 + i)]["bulletin"]["matches"]):
                m["kickoff"] = iso_z(KICK + timedelta(days=10 * i, hours=5 * j))
        self.assertEqual(len(self.doc(KICK - timedelta(days=1), st)["live_windows"]), 40)

    def test_publish_rule(self):
        early = KICK - timedelta(days=1)
        old = self.doc(early)
        later = self.doc(early + timedelta(hours=5))
        self.assertTrue(results.should_publish(old, None, early))
        self.assertFalse(results.should_publish(later, old, early + timedelta(hours=5)))
        self.assertTrue(results.should_publish(later, old, early + timedelta(hours=5), force=True))
        changed = copy.deepcopy(later)
        changed["programs"][0]["matches"][0]["home"] = "New"
        self.assertTrue(results.should_publish(changed, old, early))

    def test_heartbeat_only_while_matches_run(self):
        old = self.doc(minutes(10))
        for age, expected in ((29, False), (30, True)):
            now = minutes(10 + age)
            self.assertEqual(results.should_publish(self.doc(now), old, now), expected)
        # three hours after the kick-off nothing should be running any more
        old = self.doc(minutes(400))
        self.assertFalse(results.should_publish(self.doc(minutes(480)), old, minutes(480)))


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.doc = results.build_document(
            [results.merge_program(d.program(), {}, KICK, Report())], KICK)

    def bad(self, **change):
        doc = copy.deepcopy(self.doc)
        doc["programs"][0]["matches"][0].update(change)
        return results_validate.validate(doc)

    def test_match_rules(self):
        self.assertEqual(results_validate.validate(self.doc), [])
        for change in ({"status": "HT"}, {"result": "1"}, {"home_goals": 1},
                       {"status": "NS", "home_goals": 0, "away_goals": 0},
                       {"status": "FT"}, {"status": "FT", "result": "X", "official": True},
                       {"status": "FT", "result": "1"},
                       {"status": "FT", "result": "2", "home_goals": 1, "away_goals": 0},
                       {"status": "FT", "result": "1", "official": True, "drawn": True,
                        "home_goals": 1, "away_goals": 0},
                       {"status": "LIVE", "home_goals": -1, "away_goals": 0},
                       {"official": "no"}, {"kickoff": None}, {"kickoff": "2026-13-01T00:00:00Z"},
                       {"home": ""}, {"no": 2}):
            self.assertTrue(self.bad(**change), change)

    def test_document_rules(self):
        def errors(edit):
            doc = copy.deepcopy(self.doc)
            edit(doc)
            return results_validate.validate(doc)

        self.assertTrue(errors(lambda x: x.update(schema_version=2)))
        self.assertTrue(errors(lambda x: x["programs"].append(x["programs"][0])))
        self.assertTrue(errors(lambda x: x["programs"][0]["matches"].pop()))
        self.assertTrue(errors(lambda x: x["programs"][0].update(state="final")))
        self.assertTrue(errors(lambda x: x["live_windows"].append(x["live_windows"][0])))
        self.assertTrue(errors(lambda x: x.update(padding="x" * results_validate.MAX_BYTES)))
        self.assertTrue(results_validate.validate([]))


if __name__ == "__main__":
    unittest.main()
