"""Norway: the public information interface of the pool game (GET, no key, no login).

Two addresses, never the one for buying:
- live-info: the open coupons, one for each of three game days;
- resulted-and-closest-before-date?date=D: the coupon whose sale stop is the
  nearest one before D, with its results.

While a coupon is played the second one carries it; live-info drops it after the
sale stop and lists the next coupon of that day (seen on 30 December 2026). That is
one evening, so both are read with the same code and may say nothing. A sign is
final when results.fullTime has gameEngineConfirmation true; the operator's own page
goes by the same flag, also for a match that was withdrawn and drawn by lot.
"""

import json
from datetime import timedelta
from urllib.parse import quote

from totoplan_data.timeutil import parse_z

from .. import model

BASE = "https://api.norsk-tipping.no/PoolGamesSportInfo/v1/api/tipping"
URL_LIVE = BASE + "/live-info"
URL_BEFORE = BASE + "/game/resulted-and-closest-before-date?date=%s"

DAYS = {"MIDWEEK": "midweek", "SATURDAY": "saturday", "SUNDAY": "sunday"}
GAME_IDS = {8: "saturday", 9: "sunday", 10: "midweek"}
TITLES = {"midweek": "Midtukekupongen", "saturday": "Lørdagskupongen",
          "sunday": "Søndagskupongen", None: "Tipping"}
SIGNS = {"HOME": "1", "DRAW": "X", "AWAY": "2"}
# the status ids seen so far; a match with any other one is told in the log
NOT_STARTED, FIRST_HALF, HALF_TIME, SECOND_HALF, ENDED = 0, 6, 31, 7, 100
KNOWN = (NOT_STARTED, FIRST_HALF, HALF_TIME, SECOND_HALF, ENDED)
COUPON_STATES = ("OPENED", "RESULTED", "DONE")      # in this order; the prizes are final when DONE
SAMPLES = 2                         # matches of an answer whose raw values are logged
MATCHES = model.GAMES["no"]["tipping"][0]
UNUSABLE = (ValueError, TypeError, AttributeError, KeyError, OverflowError)


def url_before(closes_at):
    after = parse_z(closes_at) + timedelta(seconds=1)
    return URL_BEFORE % quote(after.strftime("%Y-%m-%dT%H:%M:%S.000Z"), safe=":")


def _dict(x):
    return x if isinstance(x, dict) else {}


def _withdrawn(match):
    return _dict(match.get("withdraws")).get("fullTime") is True


def _in_order(game):
    """[(number, place in the answer, match)] by number, or ValueError."""
    matches = game.get("matches")
    if not (isinstance(matches, list) and len(matches) == MATCHES
            and all(isinstance(m, dict) for m in matches)):
        raise ValueError("not %d matches" % MATCHES)
    numbers = [m.get("gameEngineSortingNumber") for m in matches]
    if not (all(model.is_int(n) for n in numbers)
            and sorted(numbers) == list(range(1, MATCHES + 1))):
        raise ValueError("the matches are not numbered 1..%d" % MATCHES)
    return sorted((no, place, m) for place, (no, m) in enumerate(zip(numbers, matches)))


def _percentages(game, key):
    """One list per place in the answer; all None when there are not 12 rows."""
    rows = _dict(_dict(game.get("tips")).get("fullTime")).get(key)
    if not (isinstance(rows, list) and len(rows) == MATCHES):
        return [None] * MATCHES
    return [model.percent_triple([row.get("home"), row.get("draw"), row.get("away")])
            if isinstance(row, dict)
            and all(model.is_int(row.get(k)) for k in ("home", "draw", "away")) else None
            for row in rows]


def parse_coupon(game, day):
    """A round in the common shape from one `game` object. ValueError when incomplete."""
    rid = game.get("gameEngineBetObjectId")
    if not model.is_id(rid):
        raise ValueError("no coupon id")
    kind = DAYS.get(day) if isinstance(day, str) else None
    if kind is None:
        kind = GAME_IDS.get(game.get("gameEngineFullTimeGameId"))
    sales = _dict(_dict(game.get("sales")).get("fullTime"))
    closes = model.utc_time(sales.get("saleStopDate"))
    if not closes:
        raise ValueError("no sale stop")
    money = _dict(sales.get("saleAmount"))
    turnover = model.amount(money.get("amount")) if money.get("currency") == "NOK" else None
    play, expert = _percentages(game, "peoples"), _percentages(game, "expert")
    matches = []
    for no, place, m in _in_order(game):
        teams = _dict(m.get("teams"))
        home = model.text(_dict(teams.get("home")).get("webName"))
        away = model.text(_dict(teams.get("away")).get("webName"))
        kickoff = model.utc_time(m.get("date"))
        if not (home and away and kickoff):
            raise ValueError("match %d lacks a team or its time" % no)
        # the operator's page takes the percentages by the place in the list, not by the number
        matches.append(model.coupon_match(
            no, home, away, league=model.text(_dict(m.get("arrangement")).get("name")),
            kickoff=kickoff, play_pct=play[place], expert_pct=expert[place]))
        matches[-1]["cancelled"] = _withdrawn(m)
    return {"game": "tipping", "round_id": rid, "kind": kind, "title": TITLES[kind],
            "week": model.iso_week(closes, "no"), "opens_at": None, "closes_at": closes,
            "row_price": model.GAMES["no"]["tipping"][1], "turnover": turnover,
            "carryover": None, "cancelled": False, "matches": matches}


def _status_name(status):
    words = [status.get("gameEngineId"), status.get("value"),
             _dict(status.get("description")).get("mainText")]
    return " / ".join(str(w)[:60] for w in words if w is not None) or "none"


def _sample(match, report, where):
    """Two log lines with what the source says of a match in a state never seen before.

    Extra time, a stopped match or one that was moved: nobody knows yet how the source
    tells of them, so the log has to show the values a reader can be built on.
    """
    results = _dict(match.get("results"))
    for name, value in (("status", match.get("status")),
                        ("results", {k: results.get(k) for k in ("current", "fullTime")})):
        try:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (ValueError, RecursionError):
            continue
        report.info("%s: %s %s" % (where, name, text[:240]))


def _score(entry):
    score = _dict(entry.get("score"))
    goals = score.get("home"), score.get("away")
    return goals if all(model.is_count(g, model.MAX_GOALS) for g in goals) else None


def observe_match(match, now, report, where):
    """What one answer says about a match: a dict of result fields, or None.

    A sign needs the operator's confirmation, and then it counts whatever else is odd.
    Never a half-time value and never a guessed sign.
    """
    results = _dict(match.get("results"))
    full, current = _dict(results.get("fullTime")), _dict(results.get("current"))
    status = _dict(match.get("status"))
    code = status.get("gameEngineId")
    if code not in KNOWN:
        report.info("%s: unknown status %s" % (where, _status_name(status)))
    withdrawn, goals = _withdrawn(match), _score(full)
    seen = {"status": "NS", "home_goals": None, "away_goals": None, "result": None,
            "official": False, "postponed": False, "drawn": False,
            "kickoff": model.utc_time(match.get("date"))}
    if full.get("gameEngineConfirmation") is True:
        sign = SIGNS.get(full.get("outcome"))
        if not sign:
            report.warn("%s: confirmed without a sign (%r); not used"
                        % (where, full.get("outcome")))
            return None
        seen.update(status="FT", official=True, result=sign, drawn=withdrawn)
        if goals and not withdrawn:
            if sign == model.sign_of(goals):
                seen.update(home_goals=goals[0], away_goals=goals[1])
            else:
                report.warn("%s: the confirmed %s does not fit the score %d-%d, which is left out"
                            % ((where, sign) + goals))
        return seen
    if withdrawn:
        # cancelled, stopped or moved: the sign will be drawn by lot, so a score says nothing
        return dict(seen, postponed=True)
    goals = goals or _score(current)        # current may go on into extra time
    if goals and seen["kickoff"] and parse_z(seen["kickoff"]) <= now:
        return dict(seen, status="LIVE", home_goals=goals[0], away_goals=goals[1])
    if code == NOT_STARTED:
        return seen
    if code == ENDED:
        report.info("%s: ended without a confirmed result" % where)
    return None


def parse_prizes(game):
    """[{correct, winners, amount}] of a finished coupon, highest first. amount None: not paid.

    Only for a coupon that is DONE: before that the same fields hold a forecast (the operator's
    page calls it "Premieprognose"). None while there is no winner in any class: a coupon has
    these zeros until its first match.
    """
    groups = _dict(_dict(game.get("prizes")).get("fullTime"))
    out = []
    for correct, key in ((12, "twelveGroup"), (11, "elevenGroup"), (10, "tenGroup")):
        group = _dict(groups.get(key))
        winners = group.get("numberOfWinners")
        if not model.is_count(winners):
            return None
        paid = model.amount(_dict(group.get("amount")).get("amount"))
        out.append({"correct": correct, "winners": winners, "amount": paid or None})
    return out if any(p["winners"] for p in out) else None


def parse_results(game, now, report):
    """{round_id, done, matches: {no: observation}, prizes} of one `game` object."""
    rid = game.get("gameEngineBetObjectId")
    if not model.is_id(rid):
        raise ValueError("no coupon id")
    status = game.get("status")
    if status not in COUPON_STATES:
        report.info("coupon %d: unknown coupon status %r" % (rid, str(status)[:40]))
    matches, samples = {}, 0
    for no, _, m in _in_order(game):
        where = "coupon %d match %d" % (rid, no)
        try:
            if (samples < SAMPLES
                    and _dict(m.get("status")).get("gameEngineId") not in KNOWN):
                samples += 1
                _sample(m, report, where)
            seen = observe_match(m, now, report, where)
        except UNUSABLE as exc:         # the other matches still count
            report.warn("%s is not usable: %s" % (where, exc))
            continue
        if seen:
            matches[no] = seen
    done = status == "DONE"
    return {"round_id": rid, "done": done, "matches": matches,
            "prizes": parse_prizes(game) if done else None}


def parse_live_info(doc, now, report):
    """(rounds, {round_id: results}, ids listed). ValueError when nothing in it is usable.

    The two parts of a coupon are read apart: once closed it may lack what is needed to
    play it and still have results.
    """
    days = doc.get("gameDays") if isinstance(doc, dict) else None
    if not isinstance(days, list):
        raise ValueError("no gameDays")
    rounds, results, listed, broken = [], {}, set(), False
    for day in days:
        game = _dict(day).get("game")
        if not isinstance(game, dict):
            continue
        rid = game.get("gameEngineBetObjectId")
        if model.is_int(rid):
            listed.add(rid)
        try:
            results[rid] = parse_results(game, now, report)
        except UNUSABLE as exc:
            broken = True
            report.warn("coupon %s: no results are read: %s" % (str(rid)[:20], exc))
        try:
            rounds.append(parse_coupon(game, day.get("dayType")))
        except UNUSABLE as exc:
            broken = True
            report.warn("coupon %s is skipped: %s" % (str(rid)[:20], exc))
    if broken and not rounds and not results:
        raise ValueError("no coupon of the answer is usable")
    return rounds, results, listed
