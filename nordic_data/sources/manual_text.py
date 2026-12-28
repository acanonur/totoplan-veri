"""Rounds typed as plain text: nordic/manual/fi.txt (see nordic/README.md).

    round: 1
    name: Lauantaivakio 1
    closes: 2.1.2027 15:58
    matches: 13
    Arsenal - Chelsea
    (one line per match)
    row: 1X2 ...                (once the matches are over)

parse gives the rounds in the shape of the JSON file, so manual.py checks both alike. Whoever
types them is no programmer: what may be wrong is refused and not guessed, and each mistake
names its line in English and in Turkish.
"""

import os
import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from totoplan_data.timeutil import iso_z, parse_z

from .. import build, model

COUNTRY = "fi"
GAME_OF = {count: game for game, (count, _) in model.GAMES[COUNTRY].items()}
WORDS = {"round": "round", "tur": "round", "name": "name", "ad": "name", "closes": "closes",
         "kapanis": "closes", "matches": "matches", "mac": "matches", "price": "price",
         "fiyat": "price", "row": "row", "sonuc": "row"}
NEEDED = {"name": "name: Lauantaivakio 1", "closes": "closes: 2.1.2027 15:58",
          "matches": "matches: 13"}

MAX_BYTES, MAX_LINE = 1_000_000, 300    # a round has about 500 characters, a match about 40
MAX_ROUNDS = 100                        # not older than OLD; the state must stay small
AHEAD = timedelta(days=21)              # no round is open for longer
OVER = timedelta(minutes=100)           # after the close; until then no match can be over
OLD = timedelta(days=40)                # the apps follow a played round for 36 days

# every mistake, in English and in Turkish
SAYS = {
    "first": ('the first line of a round must be "round:" and a number, but this line says: {0}',
              'bir turun ilk satırı "round:" ve numarası olmalı, ama bu satırda şu yazıyor: {0}'),
    "number": ('after "round:" comes a number (at most 9 digits)',
               '"round:" sözcüğünden sonra bir sayı gelir (en çok 9 haneli)'),
    "again": ("round {0} is there twice; a new round needs a new number",
              "{0} numaralı tur iki kez var; yeni tura yeni bir numara verin"),
    "word": ("the word before the colon is not known: {0} (known: {1})",
             "iki noktadan önceki sözcük bilinmiyor: {0} (bilinenler: {1})"),
    "colon": ('a colon is missing after "{0}"', '"{0}" sözcüğünden sonra iki nokta (:) eksik'),
    "twice": ('"{0}:" is there twice in one round; a new round starts with "round:"',
              'bir turda iki kez "{0}:" var; yeni tur "round:" satırıyla başlar'),
    "empty": ("nothing stands after the colon", "iki noktadan sonrası boş"),
    "needed": ('this round has no line "{0}:", for example {1}',
               'bu turda "{0}:" satırı eksik, örneğin {1}'),
    "closes": ("the closing time must look like 2.1.2027 15:58 (day.month.year hour:minute, in "
               "Finnish time, without the day of the week)", "kapanış şöyle yazılır: 2.1.2027 "
               "15:58 (gün.ay.yıl saat:dakika, Finlandiya saatiyle, haftanın günü olmadan)"),
    "day": ("there is no such day or time", "böyle bir gün ya da saat yok"),
    "ahead": ("this is more than 3 weeks ahead; are the day, the month and the year right?",
              "bu tarihe 3 haftadan fazla var; gün, ay ve yıl doğru mu?"),
    "past": ('this time is over; are the day, the month and the year right? If they are, add the '
             '"row:" line or take the round out', 'bu saat geçmiş; gün, ay ve yıl doğru mu? '
             'Doğruysa "row:" satırını ekleyin ya da turu silin'),
    "price": ("the price of a row must look like 0,10", "bir kolonun fiyatı şöyle yazılır: 0,10"),
    "count": ('after "matches:" comes the number of matches, {0} to {1}',
              '"matches:" sözcüğünden sonra maç sayısı gelir, {0} ile {1} arası'),
    "read": ("{0} matches are read in this round (lines with # in front are not read), this line "
             "says {1}", "bu turda {0} maç okundu (# ile başlayan satırlar okunmaz), bu satırda "
             "{1} yazıyor"),
    "match": ("a match must look like Arsenal - Chelsea (a space before and after the dash), but "
              "this line says: {0}", "maç şöyle yazılır: Arsenal - Chelsea (tirenin iki yanında "
              "boşluk), ama bu satırda şu yazıyor: {0}"),
    "only": ("only the two teams may be in this line: {0}",
             "bu satırda takımların adından başka bir şey olmamalı: {0}"),
    "bracket": ("at most 3 letters may stand in brackets, for example (N) or (U21): {0}",
                "parantez içinde en çok 3 harf olabilir, örneğin (N) ya da (U21): {0}"),
    "order": ("match number {0} is expected here, but this line says: {1}",
              "burada {0} numaralı maç bekleniyor, ama bu satırda şu yazıyor: {1}"),
    "end": ("match number {0} was the last one, this line is too much: {1}",
            "son maç {0} numaralı maçtı, bu satır fazla: {1}"),
    "two": ("match number {0} needs two teams", "{0} numaralı maçın iki takımı olmalı"),
    "team": ("{0} is there twice (also in line {1})", "{0} iki kez var (diğeri: satır {1})"),
    "signs": ("a row has only 1, X, 2 and ? (X is a draw, ? is not known yet)",
              "doğru kolonda yalnızca 1, X, 2 ve ? olur (X beraberlik, ? henüz belli değil)"),
    "length": ("the row has {0} signs, the round has {1} matches",
               "doğru kolonda {0} işaret var, turda {1} maç var"),
    "early": ("the matches of this round are not over yet, so it has no row",
              "bu turun maçları daha bitmedi, doğru kolon henüz yazılamaz"),
    "used": ("number {0} belongs to other matches (the round that closes {1}); give this round a "
             "new number", "{0} numarası başka maçlara verilmişti (kapanışı {1} olan tur); bu tura "
             "yeni bir numara verin"),
    "same": ("most of these matches are those of round {0}; the same round keeps its number, a "
             "new round has its own matches", "bu maçların çoğu {0} numaralı turun maçları; aynı "
             "tursa numarası {0} kalmalı, yeni tursa kendi maçlarını yazın"),
    "long": ("this line is too long", "bu satır çok uzun"),
    "big": ("this file is too big; take out the rounds that closed more than 35 days ago",
            "dosya çok büyük; kapanışının üzerinden 35 gün geçmiş turları silin"),
    "open": ("the file cannot be opened: {0}", "dosya açılamıyor: {0}"),
    "plain": ("this is not plain text; type the rounds in the browser, or save the file as "
              "plain text (UTF-8)", "bu düz metin değil; turları tarayıcıda yazın ya da dosyayı "
              "düz metin (UTF-8) olarak kaydedin"),
}

_DASHES = str.maketrans("\u2010\u2011\u2012\u2014\u2015\u2212", "--––––")
_WORD = re.compile(r"([^\W\d_]+(?:\s+[^\W\d_]+){0,2})\s*:\s*(.*)")
_FIRST = re.compile(r"([^\W\d_]*)(.*)")
_DAY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s+(?:(?:klo|saat)\s+)?(\d{1,2})[.:](\d\d)",
                  re.IGNORECASE)
_PRICE = re.compile(r"(\d)[.,](\d\d?)\s*(?:€|eur|euro)?", re.IGNORECASE)
# in front of a match: "1 ", "1.", "(1)", "1 -", "Kohde 1:"
_NUMBER = re.compile(r"(?:([^\W\d_]+)\.?\s*)?[(\[#]?(\d{1,2})(?!\d|[.,:/–-]\d)\s*[.):\]/°º–-]*\s*")
_BETWEEN = re.compile(r"\s*(?:–|--+)\s*|\s+-\s*|\s*-\s+|\t+")   # a hyphen in a name has no space
_FIGURES = re.compile(r"[\d\s.,:%€+/()–-]*|1?\s*[xX]\s*2?")     # "7", "45 %", "21.30", "X"
_SHORT = re.compile(r"\([^\W\d_][^\W_]{0,2}\)")           # "(N)" and "(U21)" belong to a name
_TEAM = re.compile(r"[^\W_](?:[^\W_]|[ .'’‘`´&/-]){0,39}")
_MORE = re.compile(r"\d\s*[./-]\s*\d|(?:\s\d+){2}$|\s(?:[01xX]|1[xX]|[xX]2)$|\s/|/\s")


class Mistake(ValueError):
    """args: what is wrong in English, and the same in Turkish"""


def _need(condition, no, key, *values):
    """no: the line in the file, 0 for the file as a whole"""
    if not condition:
        raise Mistake(*("%s.txt%s: %s" % (COUNTRY, " %s %d" % (line, no) if no else "",
                                          text.format(*values))
                        for line, text in zip(("line", "satır"), SAYS[key])))


def local(at):
    """A closing time as it is typed"""
    at = parse_z(at).astimezone(ZoneInfo(model.ZONES[COUNTRY]))
    return at.strftime("%d.%m.%Y %H:%M")


def _plain(word):
    """Small letters without marks: Kapanış, KAPANIŞ and kapanis are one word."""
    word = unicodedata.normalize("NFKD", word.lower().replace("ı", "i"))
    return " ".join("".join(c for c in word if not unicodedata.combining(c)).split())


def _clean(line):
    """Without the hidden characters that pages and phones bring; one kind of long dash."""
    line = unicodedata.normalize("NFC", line).translate(_DASHES)
    return "".join(c for c in line
                   if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Co")).strip()


def _closes(no, value):
    found = _DAY.fullmatch(value)
    _need(found, no, "closes")
    day, month, year, hour, minute = map(int, found.groups())
    try:
        at = datetime(year, month, day, hour, minute, tzinfo=ZoneInfo(model.ZONES[COUNTRY]))
    except ValueError:
        at = None
    _need(at and at.year in model.YEARS, no, "day")
    return at


def _price(no, value):
    found = _PRICE.fullmatch(value)
    cents = int(found[1]) * 100 + int(found[2].ljust(2, "0")) if found else 0
    _need(cents, no, "price")
    return cents


def _count(no, value):
    count = int(value) if re.fullmatch(r"[0-9]{1,2}", value) else None
    _need(count in GAME_OF, no, "count", min(GAME_OF), max(GAME_OF))
    return count


def _number(line):
    """("kohde", 3, "Arsenal - Chelsea") from "Kohde 3: Arsenal - Chelsea", else (None, 0, line)"""
    found = _NUMBER.match(line)
    return (_plain(found[1] or ""), int(found[2]), line[found.end():]) if found else (None, 0, line)


def _names(no, line, text):
    """The teams in a line (or in what stands behind its number), each with its place."""
    return [(no, line, " ".join(name.split())) for name in _BETWEEN.split(text)]


def _listed(lines):
    """Each line is a match: "Home - Away"."""
    numbers = {number for _, _, style, number, rest in lines if style == "" and rest}
    found = []
    for no, line, *_ in lines:
        if _FIGURES.fullmatch(line):
            continue
        # one number may belong to a name (1. FC Köln), two are numbers of matches
        _need(len(numbers) < 2, no, "order", len(found) + 1, line)
        found.append(_names(no, line, line))
        _need(len(found[-1]) == 2, no, "match", line)
    return found


def _counted(lines, style, count):
    """Each match begins with its number. Behind or below it stands "Home - Away", or one team
    and the other one below, as on a copied page."""
    found, at = [], 0
    for no, line, its, number, rest in lines:
        text = line
        if (its, number) == (style, len(found) + 1) and number <= count:
            _need(not found or len(found[-1]) == 2, at, "two", len(found))
            found.append([])
            at, text = no, rest
        elif rest and number == len(found) > 1:
            _need(False, no, "only", line)          # "Kohde 2" and "2. " below it
        if _FIGURES.fullmatch(text):
            continue                    # shares, times, odds, or the number stands alone
        _need(found, no, "order", 1, line)
        teams, names = found[-1], _names(no, line, text)
        if len(found) == count:
            _need(len(teams) < 2, no, "end", count, line)
        _need(len(teams) < 2, no, "order", len(found) + 1, line)
        above = (teams or names)[0]
        _need(len(teams) + len(names) <= 2, above[0], "match", above[1])
        teams += names
    _need(len(found[-1]) == 2, at, "two", len(found))
    return found


def _matches(lines, said, count):
    """The matches from the lines without a word in front; said: the line with their number."""
    lines = [(no, line, *_number(line)) for no, line in lines
             if _NUMBER.fullmatch(line) or not _FIGURES.fullmatch(line)]
    # The matches are numbered when a 1 stands before the first of them and there is a 2 too.
    # One team per line only works then: else nobody can tell which two belong together.
    style, number = next(((style, number) for _, line, style, number, _ in lines
                          if number == 1 or _BETWEEN.search(line)), (None, 0))
    if number == 1 and (style, 2) in [line[2:4] for line in lines]:
        found = _counted(lines, style, count)
    else:
        found = _listed(lines)
    seen = {}
    for no, line, name in [team for teams in found for team in teams]:
        bare = _SHORT.sub("", name)
        _need(any(map(str.isalpha, name)), no, "match", line)
        _need(not re.search("[()]", bare), no, "bracket", line)
        _need(_TEAM.fullmatch(bare) and not _MORE.search(bare), no, "only", line)
        _need(_plain(name) not in seen, no, "team", name, seen.get(_plain(name)))
        seen[_plain(name)] = no
    _need(len(found) == count, said, "read", len(found), count)
    return [{"home": home[2], "away": away[2]} for home, away in found]


def _row(no, value, count, closes, now):
    signs = re.sub(r"[\s,;.|/–-]", "", value).upper()
    _need(now - closes >= OVER, no, "early")
    _need(set(signs) <= set("1X2?"), no, "signs")
    _need(len(signs) == count, no, "length", len(signs), count)
    return [{"no": i + 1, "status": "FT", "result": s} for i, s in enumerate(signs) if s != "?"]


def _head(first, lines):
    """({word: (line, value)}, the other lines). A new round always starts with "round:"."""
    head, rest = {}, []
    for no, word, value in lines:
        _need(word != "", no, "long")
        if word is None:
            rest.append((no, value))
            word, more = _FIRST.match(value).groups()
            _need(WORDS.get(_plain(word)) != "round" or not re.fullmatch(r"\W*\d*", more),
                  no, "colon", word)
            continue
        key = WORDS.get(_plain(word))
        _need(key, no, "word", word, ", ".join(["round", *NEEDED, "price", "row"]))
        _need(key not in head, no, "twice", key)
        _need(value, no, "empty")
        head[key] = no, value
    for no, line in rest:
        word = _FIRST.match(line)[1]
        key = WORDS.get(_plain(word))
        _need(key in head or key in (None, "round") or _BETWEEN.search(line), no, "colon", word)
    for key, example in NEEDED.items():
        _need(key in head, first, "needed", key, example)
    return head, rest


def _pairs(r):
    return {(_plain(m["home"]), _plain(m["away"])) for m in r["matches"]}


def _alike(a, b):
    """Are more than half of the matches the same? Then it is one round, maybe corrected."""
    return 2 * len(a & b) > max(len(a), len(b))


def _beside(r, first, said, now, known):
    """What only shows beside the other rounds; said: the line with the closing time.

    The apps know a round by its number alone: with a number that was used before, a coupon
    played in the old round would get the results of the new one.
    """
    rid, closes, pairs = r["round_id"], r["closes_at"], _pairs(r)
    before, theirs = known.get(rid, (None, set()))
    since = now - parse_z(closes)
    _need(-since <= AHEAD, said, "ahead")
    if closes != before and since >= timedelta(0):
        # only somebody who knows the row speaks of a round that is over
        _need(r.get("results") and (before is None or since < OLD), said, "past")
    if not _alike(pairs, theirs):
        _need(before is None, first, "used", rid, before and local(before))
        for other, (_, theirs) in known.items():
            _need(not _alike(pairs, theirs), first, "same", other)


def _block(lines, now, known, taken):
    first, _, number = lines[0]
    rid = int(number) if re.fullmatch(r"[0-9]{1,9}", number) else None
    try:
        _need(model.is_id(rid), first, "number")
        _need(rid not in taken, first, "again", rid)
        head, rest = _head(first, lines[1:])
        _need(model.text(head["name"][1]), head["name"][0], "empty")
        closes, count = _closes(*head["closes"]), _count(*head["matches"])
        out = {"game": GAME_OF[count], "round_id": rid, "title": head["name"][1],
               "closes_at": iso_z(closes), "matches": _matches(rest, head["matches"][0], count)}
        if "price" in head:
            out["row_price"] = _price(*head["price"])
        if "row" in head:
            out["results"] = _row(*head["row"], count, closes, now)
        _beside(out, first, head["closes"][0], now, known)
        return out
    except Mistake as exc:
        return {"round_id": rid, "mistake": exc.args}


def read(path):
    """The text of the file, "" when there is none."""
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as exc:
        _need(False, 0, "open", exc)
    _need(len(data) <= MAX_BYTES, 0, "big")
    try:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        _need(False, data.count(b"\n", 0, exc.start) + 1, "plain")


def parse(text, now, known=None, taken=()):
    """The rounds of the text; one with a mistake is
    {"round_id": ..., "mistake": (English, Turkish)}.

    known: {round_id: round} of the last run and of those taken out since; taken: the numbers
    in the JSON file. A Mistake is raised when a line belongs to no round.
    """
    blocks = []
    for no, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        long, line = len(line) > MAX_LINE, _clean(line[:MAX_LINE])
        if not line or line.startswith("#"):
            continue
        found = _WORD.fullmatch(line)
        word, value = found.groups() if found else (None, line)
        if word and WORDS.get(_plain(word)) == "round":
            blocks.append([])
        _need(blocks, no, "first", line)
        blocks[-1].append((no, "" if long else word, value))
    known = {rid: (r["closes_at"], _pairs(r)) for rid, r in (known or {}).items()
             if now - parse_z(r["closes_at"]) < OLD}
    taken, out, count = set(taken), [], 0
    for lines in blocks:
        r = _block(lines, now, known, taken)
        out.append(r)
        taken.add(r["round_id"])
        if "mistake" not in r and now - parse_z(r["closes_at"]) < OLD:
            known[r["round_id"]] = r["closes_at"], _pairs(r)
            count += 1
            _need(count <= MAX_ROUNDS, 0, "big")
    return out
