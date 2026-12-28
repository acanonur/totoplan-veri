"""Rounds typed as plain text: nordic/manual/fi.txt (see nordic/README.md).

    round: 1
    name: Lauantaivakio 1
    closes: 2.1.2027 15:58
    Arsenal - Chelsea
    (one line per match)
    row: 1X2 ...                (once the matches are over)

parse gives the rounds in the shape of the JSON file, so manual.py checks both alike. A
block with a mistake becomes {"round_id": ..., "mistake": "fi.txt line 7: ..."}.
"""

import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import model

COUNTRY = "fi"
GAME_OF = {count: game for game, (count, _) in model.GAMES[COUNTRY].items()}
WORDS = {"round": "round", "tur": "round", "name": "name", "ad": "name", "closes": "closes",
         "kapanis": "closes", "price": "price", "fiyat": "price", "row": "row", "sonuc": "row"}

_WORD = re.compile(r"([^\W\d_]+)\s*:\s*(.*)")
_DAY = re.compile(r"(?:[^\W\d_]+\.?\s+)?(\d{1,2})\.(\d{1,2})\.(\d{4})\s+(?:[^\W\d_]+\.?\s+)?"
                  r"(\d{1,2})[.:](\d\d)")
_PRICE = re.compile(r"(\d)[.,](\d\d?)\s*(?:€|eur|euro)?", re.IGNORECASE)
_NUMBER = re.compile(r"(\d{1,2})(?:[.)]\s*|\s+)(?=\S)")   # before a match: "1 ", "1.", "1)"
_BETWEEN = re.compile(r"\s*[–—−]\s*|\s+-\s*|\s*-\s+|\t+")   # a hyphen in a name has no space
_NO_NAME = re.compile(r"[\W\d_]+")                        # "7", "45 %", "21.30"
_OTHER = re.compile(r"%|\d[.:]\d|(?:\s\d{1,3}){3}$")      # shares, days, times, odds


def _plain(word):
    """Small letters without marks: Kapanış, KAPANIŞ and kapanis are one word."""
    word = unicodedata.normalize("NFKD", word.lower().replace("ı", "i"))
    return "".join(c for c in word if not unicodedata.combining(c))


def _need(condition, no, what):
    if not condition:
        raise ValueError("%s.txt line %d: %s" % (COUNTRY, no, what))


def _closes(no, value):
    found = _DAY.fullmatch(value)
    _need(found, no, "the closing time must look like 2.1.2027 15:58")
    day, month, year, hour, minute = map(int, found.groups())
    try:
        at = datetime(year, month, day, hour, minute, tzinfo=ZoneInfo(model.ZONES[COUNTRY]))
    except ValueError:
        at = None
    _need(at and at.year in model.YEARS, no, "there is no such day or time")
    return at


def _price(no, value):
    found = _PRICE.fullmatch(value)
    _need(found, no, "the price of a row must look like 0,10")
    return int(found[1]) * 100 + int(found[2].ljust(2, "0"))


def _without_numbers(lines):
    """The lines without 1, 2, 3 ... in front. "1. FC Köln" keeps its number."""
    numbers = [_NUMBER.match(line) for _, line in lines]
    if sum(map(bool, numbers)) <= len(lines) / 2:
        return lines
    for i, ((no, _), number) in enumerate(zip(lines, numbers)):
        _need(number and int(number[1]) == i + 1, no, "match number %d is expected here" % (i + 1))
    return [(no, line[number.end():]) for (no, line), number in zip(lines, numbers)]


def _matches(first, lines):
    """[(line, home, away)] from "Home - Away" lines, or from a page with one name per line."""
    lines = [(no, line) for no, line in lines if not _NO_NAME.fullmatch(line)]
    if lines and not any(_BETWEEN.search(line) for _, line in lines) and len(lines) % 2 == 0:
        for no, line in lines:
            _need(not _OTHER.search(line), no, "only a team may be in this line: " + line)
        pairs = [(no, home, away) for (no, home), (_, away)
                 in zip(_without_numbers(lines[::2]), lines[1::2])]
    else:
        pairs = []
        for no, line in _without_numbers(lines):
            _need(not _OTHER.search(line), no, "only the two teams may be in this line: " + line)
            teams = _BETWEEN.split(line)
            _need(len(teams) == 2 and all(teams), no, "a match must look like Arsenal - Chelsea "
                  "(a space before and after the dash): " + line)
            pairs.append((no, *teams))
    seen = {}
    for no, *teams in pairs:
        for team in teams:
            _need(seen.setdefault(_plain(team), no) == no and _plain(teams[0]) != _plain(teams[1]),
                  no, "%s is there twice" % team)
    _need(len(pairs) in GAME_OF, first, "%d matches are read in this round, %d to %d are possible"
          % (len(pairs), min(GAME_OF), max(GAME_OF)))
    return pairs


def _row(no, value, count, closes, now):
    signs = re.sub(r"[\s,;.\-–|/]", "", value).upper()
    _need(set(signs) <= set("1X2?"), no, "a row has only 1, X, 2 and ? (not known yet)")
    _need(len(signs) == count, no, "the row has %d signs, the round has %d matches"
          % (len(signs), count))
    _need(closes <= now, no, "this round has not closed yet, so it has no row")
    return [{"no": i + 1, "status": "FT", "result": s} for i, s in enumerate(signs) if s != "?"]


def _block(lines, now):
    first, _, number = lines[0]
    rid = int(number) if re.fullmatch(r"[0-9]{1,9}", number) else None
    try:
        _need(model.is_id(rid), first, "after \"round:\" comes a number (at most 9 digits)")
        head, rest = {}, []
        for no, word, value in lines[1:]:
            if word is None:
                rest.append((no, value))
                continue
            _need(word in WORDS, no, "the word before the colon is not known: %s" % word)
            word = WORDS[word]
            _need(word not in head, no, "this is there twice in one round: %s" % word)
            _need(value, no, "nothing stands after the colon")
            head[word] = no, value
        for word in ("name", "closes"):
            _need(word in head, first, "this round has no line \"%s:\"" % word)
        closes = _closes(*head["closes"])
        matches = _matches(first, rest)
        out = {"game": GAME_OF[len(matches)], "round_id": rid, "title": head["name"][1],
               "closes_at": closes.isoformat(),
               "matches": [{"home": home, "away": away} for _, home, away in matches]}
        if "price" in head:
            out["row_price"] = _price(*head["price"])
        if "row" in head:
            out["results"] = _row(*head["row"], len(matches), closes, now)
        return out
    except ValueError as exc:
        return {"round_id": rid, "mistake": str(exc)}


def parse(text, now):
    """The rounds of the file. ValueError when a line belongs to no round."""
    blocks = []
    for no, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        found = _WORD.fullmatch(line)
        word, value = (_plain(found[1]), found[2]) if found else (None, line)
        if WORDS.get(word) == "round":
            blocks.append([])
        _need(blocks, no, "the first line of a round must be \"round:\" and a number")
        blocks[-1].append((no, word, value))
    return [_block(lines, now) for lines in blocks]
