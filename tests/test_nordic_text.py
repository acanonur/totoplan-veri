"""Rounds typed as plain text: nordic/manual/fi.txt."""

import json
import os
import re
import string
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import run_nordic
from nordic_data.sources import manual_text
from tests.nordic_fixtures import CLUBS, LIVE_INFO, SALE_STOP, Job, game, live_info, z

DAY = timedelta(days=1)
FRIDAY = SALE_STOP - DAY
LATER = SALE_STOP + timedelta(hours=2)
AT = "6.3.2027 16:55"               # SALE_STOP in Helsinki
NEXT = "13.3.2027 16:55"            # a week later
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pairs(n=12, rid=1):
    """Each round has its own matches."""
    return [(CLUBS[2 * i], CLUBS[(2 * (i + rid) - 1) % (2 * n)]) for i in range(n)]


def lines_of(teams, shape="%s - %s"):
    return [shape % ((i + 1, h, a) if "%d" in shape else (h, a)) for i, (h, a) in enumerate(teams)]


def block(rid=1, n=12, name="Vakio testi", closes=AT, lines=None, extra=(), count=None):
    """The first match stands in line 5."""
    return "\n".join(["round: %d" % rid, "name: %s" % name, "closes: %s" % closes,
                      "matches: %s" % (n if count is None else count), *extra,
                      *(lines_of(pairs(n, rid)) if lines is None else lines)]) + "\n"


def with_line(line, no=8):
    """A round with another line `no`."""
    lines = block().split("\n")
    lines[no - 1] = line
    return "\n".join(lines)


def read(text, now=FRIDAY, *known):
    return manual_text.parse(text, now, *known)


def teams(r):
    return [(m["home"], m["away"]) for m in r["matches"]]


class ReadTest(unittest.TestCase):
    def mistake(self, text, now=FRIDAY):
        """The mistake of the only round. In Turkish it names the same line."""
        found = read(text, now)
        self.assertEqual(len(found), 1)
        self.assertIn("mistake", found[0], text)
        english, turkish = found[0]["mistake"]
        self.assertEqual(english.split(":")[0], turkish.split(":")[0].replace("satır", "line"))
        return english

    def right(self, text, expected=None, why=None):
        found = read(text)
        self.assertEqual([r.get("mistake") for r in found], [None], why)
        self.assertEqual(teams(found[0]), expected or pairs(), why)
        return found[0]

    def test_the_clock_of_the_tests(self):
        self.assertEqual(datetime.fromisoformat(read(block())[0]["closes_at"]), SALE_STOP)

    def test_every_size(self):
        for n, game_id in ((10, "vakio10"), (11, "vakio11"), (12, "vakio12"), (13, "vakio"),
                           (14, "vakio14")):
            r = self.right(block(7, n), pairs(n, 7))
            self.assertEqual((r["game"], r["round_id"], r["title"]), (game_id, 7, "Vakio testi"))
            self.assertNotIn("row_price", r)
            self.assertNotIn("results", r)
        for n in (0, 1, 9, 15, "13 maç", "on üç", "-12", "1.2", "٣"):
            self.assertIn("line 4: after \"matches:\" comes the number of matches, 10 to 14",
                          self.mistake(block(count=n)), n)

    def test_a_match_that_is_missing_or_too_much(self):
        """12 and 14 matches are a game too, so the count alone shows the slip."""
        for no in (0, 6, 12):
            lines = lines_of(pairs(13))
            del lines[no]
            self.assertIn("line 4: 12 matches are read in this round",
                          self.mistake(block(count=13, lines=lines)))
            for more in ("Oldham - Bury", "Lauantai - Lördag"):
                lines = lines_of(pairs(13))
                lines.insert(no, more)
                self.assertIn("line 4: 14 matches are read",
                              self.mistake(block(count=13, lines=lines)))
        self.assertIn("line 4: 12 matches are read",
                      self.mistake(block(count=13, lines=lines_of(pairs(13), "%d. %s - %s")[:-1])))

    def test_summer_and_winter_time(self):
        for typed, utc in (("2.1.2027 15:58", "2027-01-02T13:58:00Z"),
                           ("02.01.2027 15.58", "2027-01-02T13:58:00Z"),
                           ("2.1.2027 Klo 15.58", "2027-01-02T13:58:00Z"),
                           ("2.1.2027 saat 15:58", "2027-01-02T13:58:00Z"),
                           ("3.7.2027 15:58", "2027-07-03T12:58:00Z")):
            at = datetime.fromisoformat(utc.replace("Z", "+00:00"))
            r = read(block(closes=typed), at - DAY)[0]
            self.assertEqual((r.get("mistake"), r.get("closes_at")), (None, utc), typed)

    def test_wrong_times(self):
        for typed in ("2.1. 15:58", "2.1.27 15:58", "2.1.2027", "15:58", "1/2/2027 15:58",
                      "2027-01-02 15:58", "2.1.2027 15:58:00", "soon",
                      # another clock, and a day of the week that may not fit the date
                      "2.1.2027 TSİ 16:58", "2.1.2027 16:58 TSİ", "su 2.1.2027 15:58"):
            self.assertIn("line 3: the closing time must look like",
                          self.mistake(block(closes=typed)), typed)
        for typed in ("31.2.2027 15:58", "2.13.2027 15:58", "2.1.2027 24:00", "2.1.2027 15:60",
                      "2.1.0027 15:58", "2.1.9999 15:58"):
            self.assertIn("line 3: there is no such day", self.mistake(block(closes=typed)), typed)

    def test_a_slip_in_the_day_the_month_or_the_year(self):
        """These days exist, but no round closes then."""
        for typed in ("6.3.2028 16:55", "6.3.2072 16:55", "6.4.2027 16:55", "26.3.2027 20:55"):
            self.assertIn("line 3: this is more than 3 weeks ahead",
                          self.mistake(block(closes=typed)), typed)
        for typed in ("6.3.2026 16:55", "6.2.2027 16:55", "3.3.2027 16:55", "5.3.2027 16:54"):
            self.assertIn("line 3: this time is over", self.mistake(block(closes=typed)), typed)
        self.right(block(closes="26.3.2027 16:55"))
        row = "row: " + "1X2" * 4                   # who knows the row means a round that is over
        self.assertEqual(len(read(block(closes="27.2.2027 16:55") + row)[0]["results"]), 12)

    def test_the_price(self):
        for typed, cents in (("0,10", 10), ("0.25", 25), ("0,1", 10), ("0,05 €", 5),
                             ("1,00 EUR", 100)):
            self.assertEqual(self.right(block(extra=["price: " + typed]))["row_price"], cents)
        for typed in ("10", "10 c", "0,1 snt", "0,100", "free", "0,00"):
            self.assertIn("line 5: the price", self.mistake(block(extra=["price: " + typed])))

    def test_words_in_turkish_and_in_capitals(self):
        lines, row = "\n".join(lines_of(pairs())), "1X2 1X2 1X2 1X2"
        for text in ("tur: 3\nad: Vakio testi\nkapanış: %s\nmaç: 12\nfiyat: 0,10\n%s\nsonuç: %s\n",
                     "TUR: 3\nAD: Vakio testi\nKAPANIŞ: %s\nMAÇ: 12\nFİYAT: 0,10\n%s\nSONUÇ: %s\n",
                     "Tur : 3\nAd :Vakio testi\nKapanis: %s\nMac:12\nFiyat:0,10\n%s\nSonuc:%s\n",
                     "Round: 3\nName: Vakio testi\nCloses: %s\nMatches: 12\nPrice: 0,10\n%s\n"
                     "Row: %s\n"):
            r = read(text % (AT, lines, row), LATER)[0]
            self.assertEqual((r.get("mistake"), r["round_id"], r["row_price"], len(r["results"])),
                             (None, 3, 10, 12))

    def test_numbers_and_dashes(self):
        for shape in ("%d %s - %s", "%d. %s - %s", "%d) %s – %s", "%d.%s—%s", "%d\t%s\t%s",
                      "%d\t%s\t-\t%s", "%d. %s -%s", "  %d   %s  −  %s  ", "%d: %s - %s",
                      "%d- %s - %s", "%d - %s - %s", "(%d) %s - %s", "%d.) %s -- %s",
                      "Kohde %d %s - %s", "Kohde %d: %s - %s", "No. %d %s - %s", "%s — %s",
                      "%s -%s", "%s\t%s"):
            self.right(block(lines=lines_of(pairs(), shape)), why=shape)

    def test_numbers_that_do_not_count_up(self):
        lines = lines_of(pairs(), "%d. %s - %s")
        swapped = lines[:4] + [lines[5], lines[4]] + lines[6:]
        self.assertIn("line 9: match number 5 is expected here, but this line says: 6. ",
                      self.mistake(block(lines=swapped)))
        bare = lines_of(pairs())
        for text, no, number in ((lines[:6] + bare[6:7] + lines[7:], 11, 7),
                                 (lines[:6] + bare[6:], 11, 7), (bare[:6] + lines[6:], 5, 1),
                                 (lines[:6] + lines[7:] + ["13. Oldham - Bury"], 11, 7)):
            self.assertIn("line %d: match number %d is expected here" % (no, number),
                          self.mistake(block(lines=text)))
        self.assertIn("line 17: match number 12 was the last one, this line is too much: 13. Old",
                      self.mistake(block(lines=lines + ["13. Oldham - Bury"])))
        self.assertIn("line 5: match number 1 is expected here, but this line says: Kohde Ottelu",
                      self.mistake(block(lines=["Kohde Ottelu"] + lines)))
        self.assertIn("line 7: a match must look like",
                      self.mistake(block(lines=lines[:2] + [lines[2] + " - Oldham"] + lines[3:])))
        for shape in ("Kohde %d\n%d. %s - %s", "%d\n%d) %s\n%s"):
            twice = [shape % (i + 1, i + 1, h, a) for i, (h, a) in enumerate(pairs())]
            self.assertIn("only the two teams", self.mistake(block(lines=twice)), shape)

    def test_names_with_figures_and_signs_stay_whole(self):
        special = [("1. FC Köln", "Schalke 04"), ("1. FC Nürnberg", "TSV 1860"),
                   ("Paris Saint-Germain", "Mainz 05"), ("Hannover 96", "SJK-j"),
                   ("Brighton & Hove A.", "Queen's Park"), ("Nott’m Forest", "Bodø/Glimt"),
                   ("Suomi (n)", "Ranska U21 (n)"), ("Al Hilal (KSA)", "Ruotsi (U21)")]
        both = special + pairs(12)[:4]
        for shape in ("%s - %s", "%s – %s", "%s–%s", "%d. %s - %s", "%d\n%s\n%s"):
            self.right(block(lines=lines_of(both, shape)), both, shape)

    def test_a_copied_page_with_one_name_per_line(self):
        for shape in ("%d\n%s\n%s", "%d.\n%s\n-\n%s\n45 %%\n30 %%\n25 %%", "%d %s\n%s",
                      "%d\n%s\n\n%s\n\n21.30\n", "Kohde %d\n%s - %s\n1 X 2\n1,85\n3,40\n4,20",
                      "%d\n%s\n%s\n1\nX\n2", "%s - %s\n1\nX\n2"):
            self.right(block(lines=lines_of(pairs(), shape)), why=shape)

    def test_one_name_per_line_needs_the_numbers(self):
        """Without them one line too much shifts every pair behind it."""
        lines = [name for p in pairs() for name in p]
        for text in (lines, ["Kohde"] + lines[:-1], lines[:5] + ["Valioliiga"] + lines[5:-1]):
            self.assertIn("line 5: a match must look like Arsenal - Chelsea",
                          self.mistake(block(lines=text)))
        for more, no in (("Valioliiga", 8), ("TV: Kanava", 8), ("la 17.00", 8)):
            lines = lines_of(pairs(), "%d\n%s\n%s")
            lines[1] = more + "\n" + lines[1]
            self.assertIn("line %d: " % no, self.mistake(block(lines=lines)), more)
        lines = lines_of(pairs(), "%d\n%s\n%s")
        lines[1] = "2\nChelsea"
        self.assertIn("line 8: match number 2 needs two teams", self.mistake(block(lines=lines)))
        lines[1] = "2\nChelsea\nEverton\nFulham"
        self.assertIn("line 11: match number 3 is expected here, but this line says: Fulham",
                      self.mistake(block(lines=lines)))
        lines = lines_of(pairs(), "%d\n%s\n%s")
        lines[11] = "12\nBristol"
        self.assertIn("line 38: match number 12 needs two teams", self.mistake(block(lines=lines)))

    def test_lines_that_are_not_only_two_teams(self):
        home, away = pairs()[3]
        for more in ("45 % 30 % 25 %", "45 30 25", "45 30", "1.50 4,20 6.00", "1,85", "21:30",
                     "21.30", "la 17.00", "2.1.", "2-1", "2:1", "1", "X", "1X", "0", "# note",
                     ", siirretty", "10 €", "*", "?", "TV: Kanava", "[1]", "| Liiga", "/ Liiga"):
            self.assertIn("line 8: only the two teams may be in this line: " + home,
                          self.mistake(with_line("%s - %s %s" % (home, away, more))), more)
        for more in ("(2-1)", "(siirretty)", "(naiset)", "("):
            self.assertIn("line 8: at most 3 letters may stand in brackets",
                          self.mistake(with_line("%s - %s %s" % (home, away, more))), more)
        for more in ("17:00", "17.00", "la 2.1. 17.00", "45 %", "17.00 Liiga", "(TV)"):
            self.assertIn("line 8: only the two teams",
                          self.mistake(with_line("%s %s - %s" % (more, home, away))), more)
        for line in (home + " " + away, home + "-" + away, home + " - ", "- " + away,
                     "%s - %s - %s" % (home, away, home), "%s vs %s" % (home, away), "???",
                     home + " - 45", "7 - " + away, "%s - %s\tLiiga" % (home, away)):
            self.assertIn("line 8: a match must look like", self.mistake(with_line(line)), line)
        for line, name, other in ((CLUBS[0] + " - " + away, CLUBS[0], 5),
                                  (home + " - " + home.upper(), home.upper(), 8)):
            self.assertIn("line 8: %s is there twice (also in line %d)" % (name, other),
                          self.mistake(with_line(line)))

    def test_header_mistakes(self):
        for line, words in (
                ("clsoes: 1", "the word before the colon is not known: clsoes (known: round, "),
                ("Not: siirretty", "the word before the colon is not known: Not"),
                ("ad: Other", "\"name:\" is there twice in one round"),
                ("price:", "nothing stands after the colon"),
                ("price: \u200b", "nothing stands after the colon"),
                ("price 0,10", "a colon is missing after \"price\""),
                ("row; 1X2", "a colon is missing after \"row\"")):
            self.assertIn("line 5: " + words, self.mistake(block(extra=[line])), line)
        for no, word in ((2, "name"), (3, "closes"), (4, "matches")):
            lines = block().split("\n")
            bare = "\n".join(lines[:no - 1] + [lines[no - 1].replace(":", "", 1)] + lines[no:])
            self.assertIn("line %d: a colon is missing after \"%s\"" % (no, word),
                          self.mistake(bare))
            del lines[no - 1]
            self.assertIn("line 1: this round has no line \"%s:\", for example %s: " % (word, word),
                          self.mistake("\n".join(lines)))
        self.assertIn("line 2: nothing stands after the colon", self.mistake(block(name="<b>")))
        for rid in ("", "0", "x", "1234567890", "-1", "1.5", "٣", "1 2", "No 1"):
            self.assertIn("line 1: after \"round:\" comes a number",
                          self.mistake(block().replace("round: 1", "round: " + rid)), rid)

    def test_a_new_round_without_its_first_line(self):
        """It then looks like a part of the round above it, which is not published either."""
        for first, no, words in (("", 17, "\"name:\" is there twice in one round; a new round"),
                                 ("round 2\n", 17, "a colon is missing after \"round\""),
                                 ("raund: 2\n", 17, "the word before the colon is not known")):
            text = block(1) + block(2).replace("round: 2\n", first)
            self.assertIn("line %d: %s" % (no, words), self.mistake(text), first)

    def test_the_row(self):
        def row(typed, now=LATER):
            return read(block() + "row: " + typed, now)[0]

        for typed in ("1X21X21X21X2", "1x2 1x2 1x2 1x2", "1,X,2,1,X,2,1,X,2,1,X,2",
                      "1-X-2-1-X-2-1-X-2-1-X-2"):
            self.assertEqual("".join(m["result"] for m in row(typed)["results"]), "1X2" * 4)
        self.assertEqual(row("1? ?? ?? ?? ?? ?2")["results"],
                         [{"no": 1, "status": "FT", "result": "1"},
                          {"no": 12, "status": "FT", "result": "2"}])
        self.assertIn("line 17: the row has 11 signs, the round has 12 matches",
                      row("1X21X21X21X")["mistake"][0])
        self.assertIn("line 17: a row has only", row("1X21X21X21X0")["mistake"][0])
        # while the matches are played it can only be the row of another round
        for now in (FRIDAY, SALE_STOP + timedelta(minutes=99)):
            self.assertIn("line 17: the matches of this round are not over yet",
                          row("1X2" * 4, now)["mistake"][0])

    def test_a_line_that_belongs_to_no_round(self):
        for text in ("Arsenal - Chelsea\n" + block(), "name: Vakio\n" + block(), "raund: 1\n",
                     "round 1\n"):
            with self.assertRaisesRegex(ValueError, "line 1: the first line of a round") as caught:
                read(text)
            self.assertIn("satır 1: bir turun ilk satırı", caught.exception.args[1])

    def test_comments_empty_lines_and_line_ends(self):
        text = "# note: a\n\n  # b - c\n" + block(1) + "\n\n#round: 9\n" + block(2) + "# end"
        for shape in (text, text.replace(" - ", "\u00a0- "), text.replace("\n", "\n\n")):
            self.assertEqual([(r["round_id"], r.get("mistake")) for r in read(shape)],
                             [(1, None), (2, None)])
        self.assertEqual(read(""), [])
        self.assertEqual(read("# only a note\n"), [])

    def test_characters_that_nobody_sees(self):
        text = block().replace("Arsenal", "\u200bAr\u00adse\u200enal\u2060").replace("8", "\ufeff8")
        self.right("\ufeff" + text)
        marks = [("Ko\u0308ln", "Malmo\u0308")] + pairs()[1:]       # one letter, two characters
        self.right(block(lines=lines_of(marks)), [("Köln", "Malmö")] + pairs()[1:])

    def test_a_line_without_end_is_not_read(self):
        """The time for it would grow with the square of its length."""
        for fill in (" ", "\u00a0", "\t ", " -", "a", "1 "):
            self.assertIn("line 8: this line is too long",
                          self.mistake(with_line("a" + fill * 100_000 + "b")))

    def test_every_mistake_is_told_in_two_languages(self):
        for key, (english, turkish) in manual_text.SAYS.items():
            fields = [{field for _, field, *_ in string.Formatter().parse(text) if field}
                      for text in (english, turkish)]
            self.assertEqual(fields[0], fields[1], key)


class NumberTest(unittest.TestCase):
    """The apps know a round by its number alone, also one that somebody played weeks ago."""

    def then(self, text, now=FRIDAY, before=None):
        """The mistakes of the rounds in a text that is read after another one."""
        known = {r["round_id"]: r for r in read(before or block())}
        return [r.get("mistake", [None])[0] for r in read(text, now, known)]

    def test_a_number_is_used_once(self):
        """The old round is overwritten with the new one, or the new one gets its number."""
        lines = lines_of(pairs(rid=2))
        for now in (FRIDAY, LATER):
            for closes in (NEXT, AT):               # AT: the closing time is forgotten too
                mistake, = self.then(block(closes=closes, lines=lines), now)
                self.assertIn("line 1: number 1 belongs to other matches (the round that closes "
                              "06.03.2027 16:55)", mistake)
            first, second = self.then(block() + block(closes=NEXT, lines=lines), now)
            self.assertIsNone(first)
            self.assertIn("line 17: round 1 is there twice", second)
        for days, mistakes in ((39, 1), (41, 0)):   # no app follows the old round any more
            now = SALE_STOP + days * DAY
            text = block(closes=(now + DAY).strftime("%d.%m.%Y 12:00"), lines=lines)
            self.assertEqual(sum(m is not None for m in self.then(text, now)), mistakes, days)

    def test_a_round_keeps_its_number(self):
        """The number is changed later, or a round is copied and its matches are forgotten."""
        same = "most of these matches are those of round 1"
        for now in (FRIDAY, LATER):
            changed = block(closes=AT if now == FRIDAY else NEXT).replace("round: 1", "round: 7")
            self.assertIn("line 1: " + same, self.then(changed, now)[0])
            most = pairs()[:7] + [(away, home) for home, away in pairs()[7:]]
            first, second = self.then(block() + block(2, closes=NEXT, lines=lines_of(most)), now)
            self.assertIsNone(first)
            self.assertIn("line 17: " + same, second)
        first, second = read(block() + block(2, lines=lines_of(most)))      # both are new
        self.assertIn("line 17: " + same, second["mistake"][0])
        half = most[:6] + [(away, home) for home, away in pairs()[6:]]
        self.assertEqual(self.then(block() + block(2, lines=lines_of(half))), [None, None])

    def test_corrections_are_taken(self):
        fewer = lines_of([("Oldham", "Bury"), ("Leyton", "Torquay")] + pairs()[2:])
        for text in (block(closes="6.3.2027 15:55"), block(closes=NEXT), block(name="Other"),
                     block(lines=fewer), block(n=13), block(extra=["price: 0,20"])):
            self.assertEqual(self.then(text), [None], text)
        row = "row: " + "1X2" * 4
        for text in (block(), block() + row, block(lines=fewer) + row, block(closes=NEXT),
                     block(closes="6.3.2027 15:55") + row):
            self.assertEqual(self.then(text, LATER), [None], text)
        for text in (block(closes="6.3.2027 15:55"), block(closes="6.3.2026 16:55") + row):
            self.assertIn("line 3: this time is over", self.then(text, LATER)[0], text)


class JobTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(self, {"no": {"data": "off", "source": "norsk_tipping"},
                              "fi": {"data": "on", "source": "manual"}})
        self.page = os.path.join(self.job.root, "summary.md")

    def run_fi(self, text, now=FRIDAY):
        self.job.manual_text(text)
        return self.job.run(now, countries="fi")

    def ids(self, name="coupons"):
        return [r["round_id"] for r in self.job.doc("fi", name)["rounds"]]

    def shown(self, text, now=FRIDAY):
        """The lines on the page of the run"""
        if os.path.exists(self.page):
            os.remove(self.page)
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": self.page}):
            self.run_fi(text, now)
        with open(self.page, encoding="utf-8") as f:
            lines = f.read().split("\n")
        self.assertEqual((lines[:3], lines[-2:]),
                         (["### Norway and Finland", "", "~~~"], ["~~~", ""]))
        return lines[3:-2]

    def test_a_typed_round_is_published(self):
        self.assertEqual(self.run_fi(block(3, 14, extra=["price: 0,10"])), 0, self.job.log)
        self.assertEqual(self.job.client.urls, [])
        r = self.job.round(3, country="fi")
        self.assertEqual((r["game"], r["title"], r["closes_at"], r["row_price"], r["status"],
                          r["is_default"], r["turnover"]),
                         ("vakio14", "Vakio testi", z(SALE_STOP), 10, "open", True, None))
        self.assertEqual(teams(r), pairs(14, 3))
        self.assertEqual([m["play_pct"] for m in r["matches"]], [None] * 14)
        self.assertIn("fi: typed: round 3, Vakio testi, 14 matches (%s - %s ... %s - %s), closes "
                      "Sat 06.03.2027 16:55 (Europe/Helsinki)"
                      % (*pairs(14, 3)[0], *pairs(14, 3)[-1]), self.job.log)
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
        before = self.job.round(1, country="fi")
        self.assertEqual(self.run_fi(block(1, 11, count=12) + block(2, name="Toinen")
                                     + block(3, count=15)), 0)
        self.assertEqual(sorted(self.ids()), [1, 2])
        self.assertEqual(self.job.round(1, country="fi"), before)
        self.assertIn("fi: 1 numaralı tur önceki gibi kaldı: fi.txt satır 4: bu turda 11 maç oku",
                      self.job.log)
        self.assertIn("fi: typed round 1 stays as it was before: fi.txt line 4: 11 matches are r",
                      self.job.log)
        self.assertIn("fi: 3 numaralı tur yayınlanmadı: fi.txt satır 35: ", self.job.log)
        self.assertIn("fi: typed round 3 is left out: fi.txt line 35: after \"matches:\" comes",
                      self.job.log)

    def test_a_round_that_is_taken_out(self):
        """Its number stays in use, or its players would get the results of another round."""
        both = block(1) + block(2)
        self.run_fi(both)
        for _ in range(2):                          # this run and the next ones say it
            self.run_fi(block(2))
            self.assertEqual(self.ids(), [2])
            self.assertIn("WARNING: fi: 1 numaralı tur artık dosyada yok", self.job.log)
            self.assertIn("WARNING: fi: typed round 1 is not in the file any more", self.job.log)
        other = block(1, lines=lines_of(pairs(rid=3)))
        self.run_fi(block(2) + other)
        self.assertEqual(self.ids(), [2])
        self.assertIn("line 17: number 1 belongs to other matches", self.job.log)
        self.run_fi(both)                           # a slip: it is put back
        self.assertEqual(sorted(self.ids()), [1, 2])
        self.assertNotIn("WARNING", self.job.log)
        self.assertEqual(self.job.kept("fi")["gone"], [])
        self.run_fi("")
        self.run_fi("", SALE_STOP + 34 * DAY)
        self.assertIn("typed round 1 is not in the file any more", self.job.log)
        self.run_fi("", SALE_STOP + 35 * DAY)       # now it may go
        self.assertNotIn("WARNING", self.job.log)
        self.assertEqual(len(self.job.kept("fi")["gone"]), 2)
        self.run_fi("", SALE_STOP + 40 * DAY)
        self.assertEqual(self.job.kept("fi")["gone"], [])

    def test_a_slip_in_the_first_line_of_a_published_round(self):
        """Nobody took the round out, so it stays until the line is right again."""
        both = block(1) + block(2, name="Toinen")
        for slip in ("round 2", "raund: 2", "round:", "round: l", "#round: 2", ""):
            self.run_fi(both)
            self.assertEqual(self.run_fi(both.replace("round: 2", slip)), 0)
            self.assertEqual(sorted(self.ids()), [1, 2], slip)
            self.assertIn("typed: round 2 is not in the file any more, but it stays", self.job.log)
        self.run_fi(both.replace("round: 2", "round: 22"))
        self.assertEqual(sorted(self.ids()), [1, 2])
        self.assertIn("typed round 22 is left out: fi.txt line 17: most of these matches",
                      self.job.log)

    def test_rounds_that_closed_long_ago(self):
        row = "row: " + "1X2" * 4 + "\n"
        self.run_fi(block() + row, SALE_STOP + 39 * DAY)
        self.assertEqual(len(self.job.kept("fi")["typed"]), 1)
        self.assertEqual(self.run_fi(block() + row, SALE_STOP + 40 * DAY), 0)
        self.assertEqual(self.job.kept("fi")["typed"], [])
        self.assertIn("closed long ago, not published any more, may be deleted: 1", self.job.log)
        self.assertNotIn("WARNING", self.job.log)
        self.run_fi(block() + row, SALE_STOP + 39 * DAY)
        self.run_fi(block(2, count=99), SALE_STOP + 40 * DAY)       # nor does a mistake keep it
        self.assertEqual(self.job.kept("fi")["typed"], [])

    def test_a_file_that_belongs_to_nobody(self):
        """A line before the first round, a folder, a far too big file: all stays as it was."""
        self.run_fi(block())
        before = self.job.text("fi"), self.job.kept("fi")["typed"]
        path = os.path.join(self.job.root, "nordic", "manual", "fi.txt")
        for text, words in (("hello\n" + block(2), "fi.txt satır 1: bir turun ilk satırı"),
                            (block() + "# " + "-" * 1_000_000, "fi.txt: dosya çok büyük"),
                            ("".join(block(i + 2, lines=["t%dx%d - o%dx%d" % (i, k, i, k)
                                                         for k in range(12)])
                                     for i in range(101)), "fi.txt: dosya çok büyük"),
                            (None, "fi.txt: dosya açılamıyor")):
            if text is None:
                os.remove(path)
                os.mkdir(path)
                self.assertEqual(self.job.run(FRIDAY, countries="fi"), 2)
            else:
                self.assertEqual(self.run_fi(text), 2)
            self.assertIn(words, self.job.log)
            self.assertIn("the rounds of the last good file count", self.job.log)
            self.assertEqual((self.job.text("fi"), self.job.kept("fi")["typed"]), before)

    def test_norway_goes_on_beside_a_broken_file(self):
        self.job.configure({c: {"data": "on", "source": s}
                            for c, s in (("no", "norsk_tipping"), ("fi", "manual"))})
        routes, output = {LIVE_INFO: live_info(game())}, os.path.join(self.job.root, "output")
        most = "".join(block(i + 1, 14, name="N" * 200, closes="27.2.2027 16:55", lines=[
            "%s %d - %s %d" % ("ö" * 35, 100 + 20 * i + k, "ü" * 35, 100 + 20 * i + k)
            for k in range(14)])
            + "row: " + "1X" * 7 + "\n" for i in range(100))
        for i, text in enumerate(("hello", block(count=99), "\n" * 900_000, most)):
            self.job.manual_text(text)
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": output}):
                self.job.run(FRIDAY + i * timedelta(hours=1), routes, force=True)
            self.assertEqual(self.job.doc()["generated_at"], z(FRIDAY + i * timedelta(hours=1)))
            self.assertEqual(self.job.round()["status"], "open")
            self.assertEqual(self.job.kept("no")["written_at"], self.job.doc()["generated_at"])
        self.assertEqual(len(self.job.kept("fi")["typed"]), 100)    # the state holds them all
        self.run_fi("")
        self.assertEqual(len(self.job.kept("fi")["gone"]), 20)
        with open(output, encoding="utf-8") as f:
            self.assertEqual(f.read(), "changed=true\n" * 4)

    def test_beside_the_json_file(self):
        self.job.manual("fi", {"rounds": [{
            "game": "vakio10", "round_id": 1, "title": "Json", "closes_at": z(SALE_STOP),
            "matches": [{"home": h, "away": a} for h, a in pairs(10)]}]})
        self.run_fi(block(1) + block(2))
        self.assertEqual({r["round_id"]: r["title"] for r in self.job.doc("fi")["rounds"]},
                         {1: "Json", 2: "Vakio testi"})
        self.assertIn("fi.txt line 1: round 1 is there twice", self.job.log)
        self.job.manual("fi", "null")           # not a file with rounds
        self.assertEqual(self.run_fi(block(2)), 2)

    def test_a_file_from_another_program(self):
        """A byte order mark and other line ends are read, other encodings are told."""
        self.job.manual_text("")
        path = os.path.join(self.job.root, "nordic", "manual", "fi.txt")

        def write(name, encoding="utf-8", end="\n"):
            text = block(name=name, lines=["Beşiktaş - Göztepe"] + lines_of(pairs())[1:])
            with open(path, "wb") as f:
                f.write(text.replace("\n", end).encode(encoding))
            return self.job.run(FRIDAY, countries="fi")

        for name, style in (("Mark", {"encoding": "utf-8-sig"}), ("Windows", {"end": "\r\n"}),
                            ("Old", {"end": "\r"})):
            self.assertEqual(write(name, **style), 0, self.job.log)
            self.assertNotIn("WARNING", self.job.log)
            r = self.job.round(1, country="fi")
            self.assertEqual((r["title"], teams(r)[0]), (name, ("Beşiktaş", "Göztepe")))
        for encoding, no in (("cp1254", 5), ("utf-16", 1)):
            self.assertEqual(write("Other", encoding), 2)
            self.assertIn("fi.txt satır %d: bu düz metin değil" % no, self.job.log)
            self.assertIn("fi.txt line %d: this is not plain text" % no, self.job.log)
            self.assertEqual(self.job.round(1, country="fi")["title"], "Old")

    def test_the_page_of_the_run_says_what_was_read(self):
        lines = self.shown(block(1) + block(2, count=13, name="~~~ ::error::"))
        self.assertEqual(lines[:4], [
            "WARNING: fi: 2 numaralı tur yayınlanmadı: fi.txt satır 20: bu turda 12 maç okundu "
            "(# ile başlayan satırlar okunmaz), bu satırda 13 yazıyor",
            "WARNING: fi: typed round 2 is left out: fi.txt line 20: 12 matches are read in this "
            "round (lines with # in front are not read), this line says 13",
            "info: fi: typed: 1 numaralı tur, Vakio testi: 12 maç, kapanış Cumartesi 06.03.2027 "
            "16:55 (Finlandiya saati), bir kolon 0,10 avro",
            "info: fi: typed: round 1, Vakio testi, 12 matches (Arsenal - Brentford ... Bristol - "
            "Oxford), closes Sat 06.03.2027 16:55 (Europe/Helsinki)"])
        self.assertEqual(lines[4:], ["info: fi: typed: %d. %s - %s" % (i + 1, h, a)
                                     for i, (h, a) in enumerate(pairs())])
        lines = self.shown(block() + "row: 1X2?" + "1X21" * 2, LATER)
        self.assertEqual(len(lines), 2)             # no list of matches: the round is closed
        self.assertIn("doğru kolon 1X2?1X211X21", lines[0])

    def test_the_newest_round_is_on_top_of_the_page(self):
        lines = self.shown(block(1) + block(2, closes=NEXT) + block(3, count=9) + block(4, count=9))
        self.assertEqual([re.sub(".* (\\d) numaralı tur.*", r"\1", x) for x in lines if "tur" in x],
                         ["4", "3", "2", "1"])

    def test_a_page_without_a_round(self):
        for text, words in (("", "dosyada tur yok"), ("# round: 1\n", "dosyada tur yok"),
                            ("round: 7\n", "7 numaralı tur yayınlanmadı")):
            self.job = Job(self, {"fi": {"data": "on", "source": "manual"}})
            lines = self.shown(text)
            self.assertEqual(len(lines), 2)
            self.assertIn(words, lines[0])

    def test_with_finland_off_the_page_says_nothing(self):
        self.job.configure({"fi": {"data": "off", "source": "manual"}})
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": self.page}):
            self.assertEqual(self.run_fi("hello"), 0)
        self.assertNotIn("typed", self.job.log)
        self.assertFalse(os.path.exists(self.page))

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


class TheFileTest(unittest.TestCase):
    """The committed file explains itself."""

    def setUp(self):
        with open(os.path.join(ROOT, "nordic", "manual", "fi.txt"), encoding="utf-8") as f:
            self.text = f.read()

    def test_each_line_belongs_to_a_round(self):
        """What is wrong inside of a round depends on the day, and the job tells it."""
        for r in read(self.text, datetime.now(timezone.utc)):
            self.assertIsNotNone(r["round_id"])

    def test_the_example_in_it_works(self):
        lines = [line[2:] for line in self.text.split("\n") if line.startswith("#   ")]
        rounds = read("\n".join(lines), datetime(2027, 1, 3, tzinfo=timezone.utc))
        self.assertEqual([(r.get("mistake"), r["game"]) for r in rounds], [(None, "vakio")])
        self.assertEqual(len(rounds[0]["results"]), 13)


if __name__ == "__main__":
    unittest.main()
