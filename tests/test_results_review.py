"""Regression tests for the review findings on the results step (ids A1..A13, B-6). Synthetic data."""

from datetime import timedelta
from unittest import mock as unittest_mock

from tests import results_data as d
from tests.test_results_run import Base, DAY, NEXT, OP, minutes
from totoplan_data import results, state as state_mod
from totoplan_data.report import Report
from totoplan_data.sources import livescore
from totoplan_data.timeutil import iso_z, parse_z

KICK = d.KICK


def merge(old=None, op=None, live=None, now=None, **kw):
    report = Report()
    m = results.merge_match(old or d.entry(), op, live, now or minutes(120), report, **kw)
    return m, report


def goals(m):
    return (m["home_goals"], m["away_goals"])


def all_events(*args, **kw):
    title = kw.pop("title", "Deneme Ligi")
    return d.live_payload(*[d.event(n, *args, **kw) for n in range(1, 16)], title=title)


class CupMatchTest(Base):
    """A1: the source ends a match decided in extra time or on penalties as PLAYED/MS too."""

    def test_no_provisional_sign_where_extra_time_is_possible(self):
        old = d.entry(status="LIVE", home_goals=3, away_goals=3)
        for title in ("Almanya Kupası", "Kolombiya Kupası", "El Salv. 1.Lig  Açılış, Eleme",
                      "ABD Major Lig Playoff", "Ulusal Lig, Açılış Playofflar", "Coupe de France",
                      "KNVB Beker", "FA Trophy", "UEFA Şampiyonlar Ligi", "Süper Kupa", ""):
            m, _ = merge(old, live=d.live("PLAYED", "MS", (4, 5), title=title))
            self.assertEqual((m["status"], m["result"], goals(m)), ("LIVE", None, (3, 3)), title)
        m, _ = merge(live=d.live("PLAYED", "MS", (4, 5), title="Türkiye Kupası"))
        self.assertEqual((m["status"], m["result"], goals(m)), ("LIVE", None, (None, None)))

    def test_league_titles_keep_the_provisional_sign(self):
        for title in ("Türkiye Süper Lig", "Türkiye 1. Lig", "İngiltere Premier Lig",
                      "Almanya Bundesliga", "İtalya Serie A", "İngiltere Championship",
                      "Hollanda Eredivisie", "İspanya La Liga", "İngiltere Konferans Ligi Güney"):
            m, _ = merge(live=d.live("PLAYED", "MS", (2, 1), title=title))
            self.assertEqual((m["status"], m["result"]), ("FT", "1"), title)

    def test_a_minute_above_90_with_a_plus_is_extra_time(self):
        for display in ("105+", "120+", "105+2'", "120+1'"):
            self.assertTrue(results.names_extra_time(display), display)
        for display in ("90+", "90+3'", "45+2'", "90'", "İY"):
            self.assertFalse(results.names_extra_time(display), display)

    def test_a_match_still_live_130_minutes_after_kickoff_gets_no_provisional_sign(self):
        state_mod.save(self.state, d.state())
        late = all_events("PLAYING", "90+", (2, 2))
        self.step(minutes(135), {DAY: late, OP: d.op_payload()})
        self.step(minutes(150), {DAY: all_events("PLAYED", "MS", (3, 2)), OP: d.op_payload()})
        first = self.matches()[0]
        self.assertEqual((first["status"], first["result"], goals(first)), ("LIVE", None, (2, 2)))


class OperatorOrderTest(Base):
    """A2: the operator's answer is matched by id, else by position and teams."""

    def test_another_order_is_followed_by_id(self):
        payload = d.op_payload({1: (1, 2, 0), 2: (2, 0, 1)})
        payload["object"].reverse()
        self.step(minutes(120), {OP: payload})
        first, second = self.matches()[:2]
        self.assertEqual((first["result"], second["result"]), ("1", "2"))
        self.assertIsNone(self.matches()[14]["result"])

    def other_round(self):
        items = d.op_payload({n: (1, 1, 0) for n in range(1, 16)})
        for item in items["object"]:
            item["match"]["externalMatchId"] += 500
            item["match"]["homeTeam"]["name"] = "Baska %d" % item["match"]["externalMatchId"]
            item["match"]["awayTeam"]["name"] = "Diger %d" % item["match"]["externalMatchId"]
        return items

    def test_an_answer_for_another_round_is_rejected(self):
        for ids in (True, False):
            state_mod.save(self.state, d.state(ids=ids))
            res, _ = self.step(minutes(120), {OP: self.other_round()}, force=True)
            self.assertEqual({m["result"] for m in self.matches()}, {None}, ids)
            self.assertTrue(any("do not fit" in w for w in res.report.warnings), ids)

    def test_one_foreign_match_is_left_out_with_a_warning(self):
        payload = d.op_payload({n: (1, 1, 0) for n in range(1, 16)})
        other = payload["object"][3]["match"]
        other["externalMatchId"] = 9999
        other["homeTeam"]["name"], other["awayTeam"]["name"] = "Baska", "Diger"
        res, _ = self.step(minutes(120), {OP: payload})
        self.assertEqual([m["result"] for m in self.matches()[2:5]], ["1", None, "1"])
        self.assertTrue(any("match 4" in w for w in res.report.warnings))

    def test_other_teams_do_not_inherit_the_old_entry(self):
        self.step(minutes(120), {OP: d.op_payload({n: (1, 1, 0) for n in range(1, 16)})})
        st = d.state()
        for m in st["programs"][str(d.NUMBER)]["bulletin"]["matches"]:
            m["home"], m["away"] = "Yeni %d" % m["no"], "Eski %d" % m["no"]
        state_mod.save(self.state, st)
        self.step(minutes(125), fail=("sportoto", "bilyoner"))
        self.assertEqual({(m["result"], m["official"]) for m in self.matches()}, {(None, False)})


class BadDateTest(Base):
    """A3: one match without a usable date must not block the other 14."""

    def test_the_other_signs_are_taken_and_the_stored_kickoff_stays(self):
        for bad in (None, "", "0001-01-01T00:00:00", "soon", "2031-01-01T00:00:00"):
            state_mod.save(self.state, d.state())
            payload = d.op_payload({n: (1, 1, 0) for n in range(1, 16)})
            payload["object"][14]["match"]["date"] = bad
            res, _ = self.step(minutes(120), {OP: payload}, force=True)
            self.assertEqual(res.exit_code, 0, bad)
            self.assertEqual({m["result"] for m in self.matches()}, {"1"}, bad)
            self.assertEqual(self.matches()[14]["kickoff"], iso_z(KICK), bad)

    def test_a_null_id_or_team_on_one_match(self):
        payload = d.op_payload({n: (1, 1, 0) for n in range(1, 16)})
        payload["object"][0]["match"]["externalMatchId"] = None
        payload["object"][1]["match"]["homeTeam"] = None
        self.step(minutes(120), {OP: payload})
        self.assertEqual({m["result"] for m in self.matches()}, {"1"})

    def test_one_broken_programme_keeps_its_values_and_the_others_are_written(self):
        st = d.state()
        d.state(kick=KICK - timedelta(days=3), number=399, round_id=899, state_doc=st)
        state_mod.save(self.state, st)
        real = results.merge_program

        def broken(prog, *args, **kw):
            if prog.program_no == 399 and prog.answer is None and not kw.get("broken_ok"):
                raise OverflowError("boom")
            return real(prog, *args, **kw)

        with unittest_mock.patch.object(results, "merge_program", broken):
            res, _ = self.step(minutes(120), {OP: d.op_payload({1: (1, 1, 0)})},
                               fail=("gameRoundId=899",))
        self.assertEqual(res.exit_code, 0)
        self.assertEqual([p["program_no"] for p in res.doc["programs"]], [400, 399])
        self.assertEqual(res.doc["programs"][0]["matches"][0]["result"], "1")


class EarlySignTest(Base):
    """A4: a sign before the match can have ended is not taken, unless it was drawn."""

    def test_a_sign_for_a_running_or_future_match_is_ignored(self):
        for now in (KICK - timedelta(days=1), minutes(1), minutes(99)):
            state_mod.save(self.state, d.state(ids=False))
            res, _ = self.step(now, {OP: d.op_payload({1: (0, 0, 0)})}, force=True)
            first = self.matches()[0]
            self.assertEqual((first["result"], first["official"]), (None, False), now)
            self.assertTrue(any("too early" in w for w in res.report.warnings), now)

    def test_after_100_minutes_or_drawn_it_counts(self):
        self.step(minutes(100), {OP: d.op_payload({1: (0, 0, 0)})}, force=True)
        self.assertTrue(self.matches()[0]["official"])
        state_mod.save(self.state, d.state())
        self.step(KICK - timedelta(days=1), {OP: d.op_payload({2: (2, None, None, 1)})},
                  force=True)
        self.assertTrue(self.matches()[1]["drawn"])


class OpenProgrammeKickoffTest(Base):
    """A5: while a programme is open the kick-off is the bulletin's."""

    def test_a_match_moved_earlier_is_followed(self):
        self.step(KICK - timedelta(days=3))
        st = d.state()
        st["programs"][str(d.NUMBER)]["bulletin"]["matches"][6]["kickoff"] = iso_z(minutes(-60))
        state_mod.save(self.state, st)
        self.step(KICK - timedelta(days=2))
        self.assertEqual(self.matches()[6]["kickoff"], iso_z(minutes(-60)))


class HeartbeatTest(Base):
    """A7 / B-6: generated_at is not refreshed when the live source gave nothing."""

    def test_no_heartbeat_while_the_live_source_fails(self):
        self.step(minutes(10), {DAY: all_events()})
        first = self.read()
        for n in (45, 80):
            res, _ = self.step(minutes(n), fail=("live-score", "sportoto"))
            self.assertFalse(res.changed, n)
        self.assertEqual(self.read(), first)
        res, _ = self.step(minutes(85), {DAY: all_events()})
        self.assertTrue(res.changed)


class FarDateAndLostStateTest(Base):
    """A8: the operator is still asked."""

    def test_a_far_new_date_from_the_operator_does_not_stop_asking(self):
        moved = d.op_payload({15: d.op_item(15, kick=KICK + timedelta(days=30))})
        self.step(minutes(120), {OP: moved})
        _, client = self.step(minutes(60 * 72), {OP: moved})
        self.assertIn(OP, client.counts)

    def test_the_previous_file_alone_is_enough_to_ask(self):
        self.step(minutes(120), {OP: d.op_payload({1: (1, 1, 0)})})
        with open(self.state, "w") as f:
            f.write("{broken")
        res, client = self.step(minutes(60 * 72), {OP: d.op_payload(
            {n: (1, 1, 0) for n in range(1, 16)})})
        self.assertIn(OP, client.counts)
        self.assertEqual(res.doc["programs"][0]["state"], "final")


class JoinCheckTest(Base):
    """A9 / A10: an entry of another match gives no live data."""

    def need(self, no=1, ext=None, program=1, home=None, away=None):
        return results.Need(program, no, KICK, ext, home or d.team(no, 0), away or d.team(no, 1))

    def join(self, needs, *events, report=None):
        return results.join_live(needs, livescore.parse(d.live_payload(*events)), report)

    def test_join_by_id_checks_the_teams(self):
        report = Report()
        need = self.need(ext=d.ext(1))
        swapped = d.event(1, home=d.team(1, 1), away=d.team(1, 0))
        other = d.event(1, home="Baska", away="Diger", kick=minutes(-360))
        for event in (swapped, other):
            self.assertEqual(self.join([need], event, report=report), {})
        self.assertEqual(len(report.warnings), 2)
        self.assertIn((1, 1), self.join([need], d.event(1, away="Diger")))

    def test_an_early_finish_is_ignored(self):
        old = d.entry(status="LIVE", home_goals=0, away_goals=0)
        m, report = merge(old, live=d.live("PLAYED", "MS", (0, 5)), now=minutes(30))
        self.assertEqual(m, old)
        self.assertTrue(report.warnings)

    def test_join_without_id_needs_a_word_on_both_sides(self):
        for home, away in (("Baska", d.team(1, 1)), (d.team(1, 0), "Diger"),
                           (d.team(1, 1), d.team(1, 0))):
            self.assertEqual(self.join([self.need()], d.event(1, ext_id=5, home=home, away=away)),
                             {}, (home, away))

    def test_the_same_match_in_two_programmes_gets_data_in_both(self):
        got = self.join([self.need(program=1), self.need(program=2)], d.event(1, ext_id=5))
        self.assertEqual(sorted(got), [(1, 1), (2, 1)])

    def test_two_matches_of_one_programme_for_one_event_are_rivals(self):
        needs = [self.need(1, home="Akmar Spor", away="Bozova"),
                 self.need(2, home="Akmar Birlik", away="Bozova")]
        self.assertEqual(self.join(needs, d.event(1, ext_id=5, home="Akmar", away="Bozova")), {})


class StaleExtraTimeScoreTest(Base):
    """A11: a score read before the end of the 90 minutes is not shown as theirs in extra time."""

    def test_an_old_decisive_score_becomes_unknown(self):
        old = d.entry(status="LIVE", home_goals=2, away_goals=3)
        for live in (d.live("PLAYING", "105'", (3, 3)), d.live("PLAYED", "UZS", (4, 3))):
            m, _ = merge(old, live=live, seen=minutes(100))
            self.assertEqual((m["status"], goals(m), m["extra_time"]), ("LIVE", (None, None), True))

    def test_a_level_score_or_a_late_one_stays(self):
        level = d.entry(status="LIVE", home_goals=1, away_goals=1)
        late = d.entry(status="LIVE", home_goals=2, away_goals=0)
        m, _ = merge(level, live=d.live("PLAYING", "105'", (2, 1)), seen=minutes(60))
        self.assertEqual(goals(m), (1, 1))
        m, _ = merge(late, live=d.live("PLAYING", "105'", (2, 1)), seen=minutes(115))
        self.assertEqual(goals(m), (2, 0))


class OperatorSignTypeTest(Base):
    """A12."""

    def test_strings_are_read_and_other_values_warned(self):
        self.step(minutes(120), {OP: d.op_payload({1: ("1", 1, 0), 2: ("0", 1, 1),
                                                   3: ("2", 0, 1)})})
        self.assertEqual([m["result"] for m in self.matches()[:3]], ["1", "0", "2"])
        for bad in (1.0, True, "X", 3):
            state_mod.save(self.state, d.state())
            res, _ = self.step(minutes(240), {OP: d.op_payload({5: (bad, 1, 0)})}, force=True)
            self.assertIsNone(self.matches()[4]["result"], bad)
            self.assertTrue(any("sign" in w and "match 5" in w for w in res.report.warnings), bad)


class BrokenLiveDateTest(Base):
    """A13."""

    def test_one_absurd_date_leaves_the_rest_of_the_day(self):
        odd = d.event(9)
        odd["matchDate"] = "0001-01-01T00:00:00"
        got = livescore.parse(d.live_payload(d.event(1), odd))
        self.assertEqual(sorted(got), [d.ext(1), d.ext(9)])
        self.assertIsNone(got[d.ext(9)].kickoff)
