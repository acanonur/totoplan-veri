"""Norway: the public information interface of the pool game (GET, no key, no login).

Two addresses, never the one for buying:
- live-info: the open coupons, one for each of three game days;
- resulted-and-closest-before-date?date=D: the coupon whose sale stop is the
  nearest one before D, with its results.

Which of the two carries a coupon while it is played has never been observed,
so both are read with the same code and may say nothing.
"""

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
NOT_STARTED, ENDED = 0, 100         # the only status ids seen so far
MATCHES = model.GAMES["no"]["tipping"][0]


def url_before(closes_at):
    after = parse_z(closes_at) + timedelta(seconds=1)
    return URL_BEFORE % quote(after.strftime("%Y-%m-%dT%H:%M:%S.000Z"), safe=":")


def _dict(x):
    return x if isinstance(x, dict) else {}


def _sorted_matches(game):
    """The 12 matches in coupon order, or ValueError."""
    matches = game.get("matches")
    if not (isinstance(matches, list) and len(matches) == MATCHES
            and all(isinstance(m, dict) for m in matches)):
        raise ValueError("not %d matches" % MATCHES)
    numbers = [m.get("gameEngineSortingNumber") for m in matches]
    if not (all(model.is_int(n) for n in numbers)
            and sorted(numbers) == list(range(1, MATCHES + 1))):
        raise ValueError("the matches are not numbered 1..%d" % MATCHES)
    return sorted(matches, key=lambda m: m["gameEngineSortingNumber"])


def _percentages(game, key):
    """One list per match; all None when the rows cannot be placed by position."""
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
    if not (model.is_int(rid) and rid > 0):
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
    for i, m in enumerate(_sorted_matches(game)):
        teams = _dict(m.get("teams"))
        home = model.text(_dict(teams.get("home")).get("webName"))
        away = model.text(_dict(teams.get("away")).get("webName"))
        kickoff = model.utc_time(m.get("date"))
        if not (home and away and kickoff):
            raise ValueError("match %d lacks a team or its time" % (i + 1))
        matches.append(model.coupon_match(
            i + 1, home, away, league=model.text(_dict(m.get("arrangement")).get("name")),
            kickoff=kickoff, play_pct=play[i], expert_pct=expert[i]))
        matches[-1]["cancelled"] = _dict(m.get("withdraws")).get("fullTime") is True
    return {"game": "tipping", "round_id": rid, "kind": kind, "title": TITLES[kind],
            "week": model.iso_week(closes, "no"), "opens_at": None, "closes_at": closes,
            "row_price": model.GAMES["no"]["tipping"][1], "turnover": turnover,
            "carryover": None, "cancelled": False, "matches": matches}


def _status_name(status):
    words = [status.get("gameEngineId"), status.get("value"),
             _dict(status.get("description")).get("mainText")]
    return " / ".join(str(w)[:60] for w in words if w is not None) or "none"


def _score(entry):
    score = _dict(entry.get("score"))
    goals = score.get("home"), score.get("away")
    ok = all(model.is_int(g) and 0 <= g < 100 for g in goals)
    return goals if ok else None


def observe_match(match, now, report, where):
    """What one answer says about a match: a dict of result fields, or None.

    Never a half-time value and never a guessed sign.
    """
    results = _dict(match.get("results"))
    full, current = _dict(results.get("fullTime")), _dict(results.get("current"))
    status = _dict(match.get("status"))
    code = status.get("gameEngineId")
    if code not in (NOT_STARTED, ENDED):
        report.info("%s: unknown status %s" % (where, _status_name(status)))
    kickoff = model.utc_time(match.get("date"))
    started = bool(kickoff) and parse_z(kickoff) <= now
    seen = {"status": "FT", "official": True, "drawn": False,
            "home_goals": None, "away_goals": None, "kickoff": kickoff}
    sign = SIGNS.get(full.get("outcome"))
    if _dict(match.get("withdraws")).get("fullTime") is True:
        if sign:
            return dict(seen, result=sign, drawn=True)
    elif full.get("gameEngineConfirmation") is True:
        goals = _score(full)
        fits = goals is None or sign == ("1" if goals[0] > goals[1]
                                         else "2" if goals[1] > goals[0] else "X")
        if sign and fits and started:
            if goals:
                seen.update(home_goals=goals[0], away_goals=goals[1])
            return dict(seen, result=sign)
        report.warn("%s: the confirmed result cannot be right (%r); not used"
                    % (where, full.get("outcome")))
        return None
    else:
        goals = _score(current) or _score(full)
        if goals and started:
            return dict(seen, status="LIVE", official=False, result=None,
                        home_goals=goals[0], away_goals=goals[1])
    if code == NOT_STARTED:
        return dict(seen, status="NS", official=False, result=None)
    if code == ENDED:
        report.info("%s: ended without a usable result" % where)
    return None


def parse_prizes(game):
    """[{correct, winners, amount}] of a finished coupon, highest first. amount None: not paid."""
    groups = _dict(_dict(game.get("prizes")).get("fullTime"))
    out = []
    for correct, key in ((12, "twelveGroup"), (11, "elevenGroup"), (10, "tenGroup")):
        group = _dict(groups.get(key))
        winners = group.get("numberOfWinners")
        if not (model.is_int(winners) and winners >= 0):
            return None
        paid = model.amount(_dict(group.get("amount")).get("amount"))
        out.append({"correct": correct, "winners": winners, "amount": paid or None})
    return out


def parse_results(game, now, report):
    """{round_id, done, matches: {no: observation}, prizes} of one `game` object."""
    rid = game.get("gameEngineBetObjectId")
    if not (model.is_int(rid) and rid > 0):
        raise ValueError("no coupon id")
    status = game.get("status")
    if status not in ("OPENED", "DONE"):
        report.info("coupon %d: unknown coupon status %r" % (rid, str(status)[:40]))
    matches = {}
    for m in _sorted_matches(game):
        no = m["gameEngineSortingNumber"]
        seen = observe_match(m, now, report, "coupon %d match %d" % (rid, no))
        if seen:
            matches[no] = seen
    done = status == "DONE"
    return {"round_id": rid, "done": done, "matches": matches,
            "prizes": parse_prizes(game) if done else None}


def parse_live_info(doc, now, report):
    """(rounds, {round_id: results}, ids listed). ValueError when it is not such an answer."""
    days = doc.get("gameDays") if isinstance(doc, dict) else None
    if not isinstance(days, list):
        raise ValueError("no gameDays")
    rounds, results, listed, broken = [], {}, set(), 0
    for day in days:
        game = _dict(day).get("game")
        if not isinstance(game, dict):
            continue
        rid = game.get("gameEngineBetObjectId")
        if model.is_int(rid):
            listed.add(rid)
        try:
            rounds.append(parse_coupon(game, day.get("dayType")))
            results[rid] = parse_results(game, now, report)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
            broken += 1
            report.warn("coupon %s is skipped: %s" % (str(rid)[:20], exc))
    if broken and not rounds:
        raise ValueError("no coupon of the answer is usable")
    return rounds, results, listed
