"""Rounds typed as plain text: nordic/manual/fi.txt."""

import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from nordic_data.sources import manual_text
from tests.nordic_fixtures import CLUBS, SALE_STOP, Job, z

FRIDAY = SALE_STOP - timedelta(days=1)
LATER = SALE_STOP + timedelta(hours=1)
AT = "6.3.2027 16:55"               # SALE_STOP in Helsinki
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pairs(n=12):
    return [(CLUBS[2 * i], CLUBS[2 * i + 1]) for i in range(n)]


def block(rid=1, n=12, name="Vakio testi", closes=AT, lines=None, extra=()):
    matches = ["%s - %s" % p for p in pairs(n)] if lines is None else lines
    return "\n".join(["round: %s" % rid, "name: %s" % name, "closes: %s" % closes,
                      *extra, *matches]) + "\n"


def read(text, now=LATER):
    return manual_text.parse(text, now)


class ReadTest(unittest.TestCase):
    def mistake(self, text, now=LATER):
        """The mistake of the only round."""
        found = read(text, now)
        self.assertEqual(len(found), 1)
        self.assertIn("mistake", found[0])
        return found[0]["mistake"]

    def test_the_clock_of_the_tests(self):
        self.assertEqual(datetime.fromisoformat(read(block())[0]["closes_at"]), SALE_STOP)

    def test_every_size(self):
        for n, game in ((10, "vakio10"), (11, "vakio11"), (12, "vakio12"), (13, "vakio"),
                        (14, "vakio14")):
            r = read(block(7, n))[0]
            self.assertEqual((r["game"], r["round_id"], r["title"]), (game, 7, "Vakio testi"))
            self.assertEqual([(m["home"], m["away"]) for m in r["matches"]], pairs(n))
            self.assertNotIn("row_price", r)
            self.assertNotIn("results", r)
        for n in (0, 1, 9, 15):
            self.assertIn("line 1: %d matches are read" % n, self.mistake(block(7, n)))

    def test_summer_and_winter_time(self):
        for typed, utc in (("2.1.2027 15:58", "2027-01-02T13:58:00Z"),
                           ("02.01.2027 15.58", "2027-01-02T13:58:00Z"),
                           ("la 2.1.2027 klo 15.58", "2027-01-02T13:58:00Z"),
                           ("Cmt 2.1.2027 saat 15:58", "2027-01-02T13:58:00Z"),
                           ("3.7.2027 15:58", "2027-07-03T12:58:00Z")):
            at = datetime.fromisoformat(read(block(closes=typed))[0]["closes_at"])
            self.assertEqual(z(at.astimezone(timezone.utc)), utc, typed)

    def test_wrong_times(self):
        for typed in ("2.1. 15:58", "2.1.27 15:58", "2.1.2027", "15:58", "1/2/2027 15:58",
                      "2027-01-02 15:58", "2.1.2027 15:58:00", "soon"):
            self.assertIn("line 3: the closing time must look like",
                          self.mistake(block(closes=typed)))
        for typed in ("31.2.2027 15:58", "2.13.2027 15:58", "2.1.2027 24:00", "2.1.2027 15:60",
                      "2.1.0027 15:58", "2.1.9999 15:58"):
            self.assertIn("line 3: there is no such day", self.mistake(block(closes=typed)), typed)

    def test_the_price(self):
        for typed, cents in (("0,10", 10), ("0.25", 25), ("0,1", 10), ("0,05 €", 5),
                             ("1,00 EUR", 100)):
            self.assertEqual(read(block(extra=["price: " + typed]))[0]["row_price"], cents)
        for typed in ("10", "10 c", "0,1 snt", "0,100", "free"):
            self.assertIn("line 4: the price", self.mistake(block(extra=["price: " + typed])))

    def test_words_in_turkish_and_in_capitals(self):
        lines = "\n".join("%s - %s" % p for p in pairs())
        for text in ("tur: 3\nad: Vakio testi\nkapanış: %s\nfiyat: 0,10\n%s\nsonuç: %s\n",
                     "TUR: 3\nAD: Vakio testi\nKAPANIŞ: %s\nFİYAT: 0,10\n%s\nSONUÇ: %s\n",
                     "Tur : 3\nAd :Vakio testi\nKapanis: %s\nFiyat:0,10\n%s\nSonuc:%s\n",
                     "Round: 3\nName: Vakio testi\nCloses: %s\nPrice: 0,10\n%s\nRow: %s\n"):
            r = read(text % (AT, lines, "1X2 1X2 1X2 1X2"))[0]
            self.assertEqual((r.get("mistake"), r["round_id"], r["row_price"], len(r["results"])),
                             (None, 3, 10, 12))

    def test_numbers_and_dashes(self):
        for shape in ("%d %s - %s", "%d. %s - %s", "%d) %s – %s", "%d.%s—%s", "%d\t%s\t%s",
                      "%d\t%s\t-\t%s", "%d. %s -%s", "  %d   %s  −  %s  "):
            lines = [shape % (i + 1, h, a) for i, (h, a) in enumerate(pairs())]
            r = read(block(lines=lines))[0]
            self.assertIsNone(r.get("mistake"), shape)
            self.assertEqual([(m["home"], m["away"]) for m in r["matches"]], pairs(), shape)

    def test_numbers_that_do_not_count_up(self):
        lines = ["%d. %s - %s" % (i + 1, h, a) for i, (h, a) in enumerate(pairs())]
        lines[4], lines[5] = lines[5], lines[4]
        self.assertIn("line 8: match number 5 is expected", self.mistake(block(lines=lines)))
        lines = ["%d. %s - %s" % (i + 1, h, a) for i, (h, a) in enumerate(pairs())]
        lines[6] = lines[6][3:]
        self.assertIn("line 10: match number 7 is expected", self.mistake(block(lines=lines)))

    def test_names_with_figures_and_hyphens_stay_whole(self):
        special = [("1. FC Köln", "Schalke 04"), ("1. FC Nürnberg", "TSV 1860"),
                   ("Paris Saint-Germain", "Mainz 05"), ("Hannover 96", "SJK-j")]
        teams = special + pairs(9)
        for shape in ("%s - %s", "%s – %s", "%s–%s"):
            r = read(block(lines=[shape % p for p in teams]))[0]
            self.assertIsNone(r.get("mistake"), shape)
            self.assertEqual([(m["home"], m["away"]) for m in r["matches"]], teams, shape)
        numbered = ["%d. %s - %s" % (i + 1, h, a) for i, (h, a) in enumerate(teams)]
        matches = read(block(lines=numbered))[0]["matches"]
        self.assertEqual([(m["home"], m["away"]) for m in matches], teams)

    def test_a_copied_page_with_one_name_per_line(self):
        for shape in ("%s\n%s", "%d\n%s\n%s", "%d.\n%s\n-\n%s\n45 %%\n30 %%\n25 %%", "%d %s\n%s",
                      "%s\n\n%s\n\n21.30\n"):
            lines = [shape % ((i + 1, h, a) if "%d" in shape else (h, a))
                     for i, (h, a) in enumerate(pairs())]
            r = read(block(lines=lines))[0]
            self.assertIsNone(r.get("mistake"), shape)
            self.assertEqual([(m["home"], m["away"]) for m in r["matches"]], pairs(), shape)
        lines = [name for p in pairs() for name in p]
        for broken in (lines[:-1], lines + ["TV: Kanava"], ["Arsenal"] + lines[1:-1] + ["Arsenal"]):
            self.assertTrue(self.mistake(block(lines=broken)))

    def test_lines_that_are_not_only_two_teams(self):
        def with_line(line):
            lines = ["%s - %s" % p for p in pairs()]
            lines[3] = line
            return self.mistake(block(lines=lines))

        home, away = pairs()[3]
        for more in ("45 % 30 % 25 %", "45 30 25", "1.50 4,20 6.00", "21:30", "21.30", "2.1."):
            self.assertIn("line 7: only the two teams",
                          with_line("%s - %s %s" % (home, away, more)))
        for line in (home + " " + away, home + "-" + away, home + " - ", "- " + away,
                     "%s - %s - %s" % (home, away, home)):
            self.assertIn("line 7: a match must look like", with_line(line), line)
        self.assertIn("line 7: %s is there twice" % CLUBS[0], with_line(CLUBS[0] + " - " + away))
        self.assertIn("line 7: %s is there twice" % home, with_line(home + " - " + home.upper()))

    def test_header_mistakes(self):
        self.assertIn("line 4: the word before the colon is not known: clsoes",
                      self.mistake(block(extra=["clsoes: 1"])))
        self.assertIn("line 4: this is there twice in one round: name",
                      self.mistake(block(extra=["ad: Other"])))
        self.assertIn("line 4: nothing stands after the colon",
                      self.mistake(block(extra=["price:"])))
        self.assertIn("line 1: this round has no line \"name:\"",
                      self.mistake(block().replace("name: Vakio testi\n", "")))
        self.assertIn("line 1: this round has no line \"closes:\"",
                      self.mistake(block().replace("closes: %s\n" % AT, "")))
        for rid in ("", "0", "x", "1234567890", "-1", "1.5", "٣"):
            self.assertIn("line 1: after \"round:\" comes a number", self.mistake(block(rid)), rid)

    def test_the_row(self):
        def row(typed, now=LATER):
            return read(block() + "row: " + typed, now)[0]

        for typed in ("1X21X21X21X2", "1x2 1x2 1x2 1x2", "1,X,2,1,X,2,1,X,2,1,X,2",
                      "1-X-2-1-X-2-1-X-2-1-X-2"):
            self.assertEqual("".join(m["result"] for m in row(typed)["results"]), "1X2" * 4)
        self.assertEqual(row("1? ?? ?? ?? ?? ?2")["results"],
                         [{"no": 1, "status": "FT", "result": "1"},
                          {"no": 12, "status": "FT", "result": "2"}])
        self.assertIn("line 16: the row has 11 signs, the round has 12 matches",
                      row("1X21X21X21X")["mistake"])
        self.assertIn("line 16: a row has only", row("1X21X21X21X0")["mistake"])
        # before the close it can only be the row of another round
        self.assertIn("line 16: this round has not closed yet", row("1X2" * 4, FRIDAY)["mistake"])

    def test_a_line_that_belongs_to_no_round(self):
        for text in ("Arsenal - Chelsea\n" + block(), "name: Vakio\n" + block(), "raund: 1\n"):
            with self.assertRaisesRegex(ValueError, "line 1: the first line of a round"):
                read(text)

    def test_comments_empty_lines_and_line_ends(self):
        text = "# note: a\n\n  # b - c\n" + block(1) + "\n\n#round: 9\n" + block(2) + "# end"
        for shape in (text, text.replace("\n", "\r\n"), text.replace(" - ", "\u00a0- ")):
            self.assertEqual([(r["round_id"], r.get("mistake")) for r in read(shape)],
                             [(1, None), (2, None)])
        self.assertEqual(read(""), [])
        self.assertEqual(read("# only a note\n"), [])


class JobTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self, {"no": {"data": "off", "source": "norsk_tipping"},
                              "fi": {"data": "on", "source": "manual"}})

    def run_fi(self, text, now=FRIDAY):
        self.job.manual_text(text)
        return self.job.run(now, countries="fi")

    def ids(self, name="coupons"):
        return [r["round_id"] for r in self.job.doc("fi", name)["rounds"]]

    def test_a_typed_round_is_published(self):
        self.assertEqual(self.run_fi(block(3, 14, extra=["price: 0,10"])), 0, self.job.log)
        self.assertEqual(self.job.client.urls, [])
        r = self.job.round(3, country="fi")
        self.assertEqual((r["game"], r["title"], r["closes_at"], r["row_price"], r["status"],
                          r["is_default"], r["turnover"]),
                         ("vakio14", "Vakio testi", z(SALE_STOP), 10, "open", True, None))
        self.assertEqual([m["play_pct"] for m in r["matches"]], [None] * 14)
        self.assertIn("fi: typed: round 3, Vakio testi, 14 matches (%s - %s ... %s - %s), closes "
                      "Sat 06.03.2027 16:55 (Europe/Helsinki)" % (*pairs(14)[0], *pairs(14)[-1]),
                      self.job.log)
        self.assertNotIn("WARNING", self.job.log)

    def test_from_the_first_round_to_its_row(self):
        """Without an open round the apps ask for the matches; the results are there."""
        self.assertEqual(self.run_fi("# nothing yet\n"), 0)
        first = self.job.doc("fi")
        self.assertEqual((first["data"], first["rounds"], first["next_check_after_s"]),
                         ("off", [], 3600))
        self.assertEqual(self.job.doc("fi", "results")["data"], "on")
        self.run_fi(block())
        self.assertEqual((self.job.doc("fi")["data"], self.ids()), ("on", [1]))
        self.run_fi(block(), LATER)
        self.assertEqual(self.job.round(1, country="fi")["status"], "closed")
        self.run_fi(block() + "row: 1X2 1X2 1X2 1X2", SALE_STOP + timedelta(hours=5))
        self.assertEqual((self.job.doc("fi")["data"], self.ids()), ("off", []))
        done = self.job.round(1, "results", "fi")
        self.assertEqual("".join(m["result"] for m in done["matches"]), "1X2" * 4)
        self.assertTrue(all(m["official"] and m["status"] == "FT" for m in done["matches"]))
        # the same file at the next tick: nothing is written again
        before = self.job.text("fi"), self.job.text("fi", "results")
        self.job.run(SALE_STOP + timedelta(hours=5, minutes=15), countries="fi")
        self.assertEqual((self.job.text("fi"), self.job.text("fi", "results")), before)

    def test_a_mistake_in_one_round_leaves_the_others(self):
        self.run_fi(block(1))
        self.assertEqual(self.run_fi(block(1, 9) + block(2, name="Toinen") + block(3, 15)), 0)
        self.assertEqual(sorted(self.ids()), [1, 2])
        self.assertIn("fi: typed round 1 stays as it was before: fi.txt line 1: 9 matches are read",
                      self.job.log)
        self.assertIn("fi: typed round 3 is left out: fi.txt line 28: 15 matches are read",
                      self.job.log)
        self.run_fi(block(2))                   # taken out of the file: gone
        self.assertEqual(self.ids(), [2])

    def test_a_line_before_the_first_round_changes_nothing(self):
        self.run_fi(block())
        before = self.job.text("fi")
        self.assertEqual(self.run_fi("hello\n" + block(2)), 2)
        self.assertEqual(self.job.text("fi"), before)
        self.assertIn("fi.txt line 1: the first line of a round", self.job.log)

    def test_beside_the_json_file(self):
        self.job.manual("fi", {"rounds": [{
            "game": "vakio10", "round_id": 1, "title": "Json", "closes_at": z(SALE_STOP),
            "matches": [{"home": h, "away": a} for h, a in pairs(10)]}]})
        self.run_fi(block(1) + block(2))
        self.assertEqual({r["round_id"]: r["title"] for r in self.job.doc("fi")["rounds"]},
                         {1: "Json", 2: "Vakio testi"})
        self.assertIn("this round_id is there twice", self.job.log)
        self.job.manual("fi", "null")           # not a file with rounds
        self.assertEqual(self.run_fi(block(2)), 2)

    def test_a_file_in_another_encoding(self):
        self.job.manual_text("")
        path = os.path.join(self.job.root, "nordic", "manual", "fi.txt")
        with open(path, "wb") as f:
            f.write(block().encode("utf-8-sig"))
        self.assertEqual(self.job.run(FRIDAY, countries="fi"), 0, self.job.log)
        self.assertEqual(self.ids(), [1])
        with open(path, "wb") as f:
            f.write(block().encode("utf-16"))
        self.assertEqual(self.job.run(FRIDAY, countries="fi"), 2)
        self.assertEqual(self.ids(), [1])

    def test_the_page_of_the_run_says_what_was_read(self):
        page = os.path.join(self.job.root, "summary.md")
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": page}):
            self.run_fi(block(1) + block(2, 9, name="~~~ ::error::"))
        with open(page, encoding="utf-8") as f:
            lines = f.read().split("\n")
        self.assertEqual(lines[:3], ["### Norway and Finland", "", "~~~"])
        self.assertEqual(lines[-2:], ["~~~", ""])
        self.assertTrue(lines[3].startswith("WARNING: fi: typed round 2 is left out: "), lines)
        self.assertTrue(lines[4].startswith("info: fi: typed: round 1, Vakio testi, 12 matches"),
                        lines)
        self.assertEqual(len(lines), 7)
        os.remove(page)
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": page}):
            self.job.configure({"fi": {"data": "off", "source": "manual"}})
            self.job.run(FRIDAY, countries="fi")
        self.assertFalse(os.path.exists(page))      # nothing to say

    def test_a_page_that_cannot_be_written_stops_nothing(self):
        """The files are written by then, and the job must hear that there is something new."""
        output = os.path.join(self.job.root, "output")
        for i, page in enumerate((os.path.join(self.job.root, "gone", "summary.md"),
                                  self.job.root, "/dev/full")):
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": page,
                                              "GITHUB_OUTPUT": output}):
                self.assertEqual(self.run_fi(block(1, name="Vakio %d" % i)), 0, self.job.log)
            self.assertEqual(self.job.round(1, country="fi")["title"], "Vakio %d" % i)
        with open(output, encoding="utf-8") as f:
            self.assertEqual(f.read(), "changed=true\n" * 3)

    def test_off_reads_no_typed_file(self):
        self.job.configure({"fi": {"data": "off", "source": "manual"}})
        self.assertEqual(self.run_fi("hello"), 0)
        self.assertNotIn("typed", self.job.log)


class TheFileTest(unittest.TestCase):
    """The committed file explains itself."""

    def setUp(self):
        with open(os.path.join(ROOT, "nordic", "manual", "fi.txt"), encoding="utf-8") as f:
            self.text = f.read()

    def test_the_typed_rounds_are_right(self):
        for r in read(self.text, datetime.now(timezone.utc)):
            self.assertIsNone(r.get("mistake"))

    def test_the_example_in_it_works(self):
        lines = [line[2:] for line in self.text.split("\n") if line.startswith("#   ")]
        rounds = read("\n".join(lines), datetime(2027, 6, 1, tzinfo=timezone.utc))
        self.assertEqual([(r.get("mistake"), r["game"]) for r in rounds], [(None, "vakio")])
        self.assertEqual((rounds[0]["row_price"], len(rounds[0]["results"])), (25, 13))


if __name__ == "__main__":
    unittest.main()
