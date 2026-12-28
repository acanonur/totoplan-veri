"""Rounds typed by hand: nordic/manual/<country>.json (see nordic/README.md).

The same shape as "rounds" of coupons.json without the computed fields
(status, is_default), plus optional "results", a list of the results that are
known (build.merge fills in the others). Finland also has a plain text file, fi.txt
(manual_text.py).
"""

import json
import os
from zoneinfo import ZoneInfo

from totoplan_data.timeutil import parse_z

from .. import model
from . import manual_text

ROUND_EXTRA = ("results",)
MATCH_COMPUTED = ("no",)


def _need(condition, what):
    if not condition:
        raise ValueError(what)


def _optional_text(x, what):
    if x is None:
        return None
    _need(model.text(x), what)
    return model.text(x)


def _optional_time(x, what):
    if x is None:
        return None
    _need(model.utc_time(x), what + " must be an ISO time with a zone")
    return model.utc_time(x)


def _optional_money(x, what):
    _need(x is None or model.is_count(x, model.MAX_MONEY), what + " must be a whole number")
    return x


def _match(no, m):
    _need(isinstance(m, dict) and set(m) <= set(model.MATCH_KEYS),
          "match %d: unknown field" % no)
    _need(m.get("no", no) == no, "match %d: wrong number" % no)
    home, away = model.text(m.get("home")), model.text(m.get("away"))
    _need(home and away, "match %d: a team name is missing" % no)
    out = model.coupon_match(no, home, away)
    for key in ("home_short", "away_short", "league"):
        out[key] = _optional_text(m.get(key), "match %d: %s" % (no, key))
    out["kickoff"] = _optional_time(m.get("kickoff"), "match %d: kickoff" % no)
    for key in ("play_pct", "expert_pct"):
        if m.get(key) is not None:
            out[key] = model.percent_triple(m[key])
            _need(out[key], "match %d: %s must be 3 numbers that add to 97..103" % (no, key))
    prob = m.get("prob")
    if prob is not None:
        _need(isinstance(prob, list) and len(prob) == 3
              and all(model.is_num(p) and 0 < p < 1 for p in prob) and 0.98 <= sum(prob) <= 1.02,
              "match %d: prob must be 3 shares that add to 1" % no)
        out["prob"], out["prob_src"] = list(prob), "odds"
    _need(m.get("prob_src") in (None, out["prob_src"]), "match %d: prob_src" % no)
    _need(isinstance(m.get("cancelled", False), bool), "match %d: cancelled" % no)
    out["cancelled"] = m.get("cancelled", False)
    return out


def _result(r, matches):
    _need(isinstance(r, dict) and set(r) <= set(model.RESULT_KEYS), "results: unknown field")
    no = r.get("no")
    _need(model.is_int(no) and 1 <= no <= len(matches), "results: wrong match number")
    out = model.new_result(no, matches[no - 1]["kickoff"])
    out.update({k: v for k, v in r.items() if k != "no"})
    out["kickoff"] = _optional_time(out["kickoff"], "results %d: kickoff" % no)
    status, sign = out["status"], out["result"]
    goals = out["home_goals"], out["away_goals"]
    _need(status in ("NS", "LIVE", "FT"), "results %d: status" % no)
    if status == "FT":
        out["official"] = r.get("official", True)
    _need(all(isinstance(out[k], bool) for k in ("official", "postponed", "drawn", "extra_time")),
          "results %d: a yes/no field" % no)
    _need(goals == (None, None) or all(model.is_count(g, model.MAX_GOALS) for g in goals),
          "results %d: give both scores (0 to 99) or none" % no)
    _need((sign in model.SIGNS) if status == "FT" else sign is None,
          "results %d: result is \"1\", \"X\" or \"2\" for FT, else null" % no)
    _need(status != "NS" or goals == (None, None), "results %d: NS has no score" % no)
    _need(status == "FT" or not (out["official"] or out["drawn"]),
          "results %d: official and drawn only for FT" % no)
    _need(status == "NS" or not out["postponed"], "results %d: postponed only for NS" % no)
    _need(not out["drawn"] or goals == (None, None), "results %d: a drawn sign has no score" % no)
    if status == "FT" and goals != (None, None):
        _need(sign == model.sign_of(goals), "results %d: the sign does not fit the score" % no)
    return out


def _round(country, r):
    _need(isinstance(r, dict), "not an object")
    _need(r.get("mistake") is None, r.get("mistake"))       # found while the text was read
    unknown = set(r) - set(model.ROUND_KEYS) - set(ROUND_EXTRA)
    _need(not unknown, "unknown field %s" % ", ".join(sorted(unknown)))
    _need(r.get("game") in model.GAMES[country], "unknown game %r" % r.get("game"))
    count, price = model.GAMES[country][r["game"]]
    rid = r.get("round_id")
    _need(model.is_id(rid), "round_id must be a positive number of at most 9 digits")
    matches = r.get("matches")
    _need(isinstance(matches, list) and len(matches) == count, "%d matches are needed" % count)
    matches = [_match(i + 1, m) for i, m in enumerate(matches)]
    closes = _optional_time(r.get("closes_at"), "closes_at")
    _need(closes, "closes_at is missing")
    title = model.text(r.get("title"))
    _need(title, "title is missing")
    kind = r.get("kind")
    _need(kind is None or (country == "no" and kind in model.KINDS), "kind %r" % kind)
    week = r.get("week", model.iso_week(closes, country))
    _need(week is None or (model.is_int(week) and 1 <= week <= 53), "week")
    row_price = r.get("row_price")
    if row_price is None:
        row_price = price
    _need(model.is_count(row_price) and row_price > 0, "row_price")
    _need(isinstance(r.get("cancelled", False), bool), "cancelled")
    results = None
    if r.get("results") is not None:
        _need(isinstance(r["results"], list), "results must be a list")
        results = [_result(x, matches) for x in r["results"]]
        _need(len({x["no"] for x in results}) == len(results), "results: a match twice")
    return {"game": r["game"], "round_id": rid, "kind": kind, "title": title, "week": week,
            "opens_at": _optional_time(r.get("opens_at"), "opens_at"), "closes_at": closes,
            "row_price": row_price, "turnover": _optional_money(r.get("turnover"), "turnover"),
            "carryover": _optional_money(r.get("carryover"), "carryover"),
            "cancelled": r.get("cancelled", False), "matches": matches, "results": results}


def _file(path, read, without):
    """What read makes of the text of the file; without: when there is no file."""
    if not os.path.exists(path):
        return without
    try:
        with open(path, encoding="utf-8-sig") as f:
            return read(f.read())
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("%s is not readable: %s" % (path, exc)) from exc


def _read(folder, country, now):
    """The rounds as they are typed, of both files; [] when there is none."""
    path = os.path.join(folder, country + ".json")
    doc = _file(path, json.loads, {"rounds": []})
    rounds = doc.get("rounds") if isinstance(doc, dict) else None
    if not isinstance(rounds, list):
        raise ValueError("%s has no list \"rounds\"" % path)
    if country == manual_text.COUNTRY:
        rounds = rounds + _file(os.path.join(folder, country + ".txt"),
                                lambda text: manual_text.parse(text, now), [])
    return rounds


def _good(country, rounds):
    """{round_id: round} of those without a mistake, and [(place, round, mistake)]"""
    good, bad = {}, []
    for i, r in enumerate(rounds):
        try:
            parsed = _round(country, r)
            _need(parsed["round_id"] not in good, "this round_id is there twice")
            good[parsed["round_id"]] = parsed
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
            bad.append((i + 1, r, exc))
    return good, bad


def _tell(country, r, report):
    """What was understood, for the person who typed it."""
    at = parse_z(r["closes_at"]).astimezone(ZoneInfo(model.ZONES[country]))
    known = sum(m["status"] == "FT" for m in r["results"] or [])
    report.info("%s: typed: round %d, %s, %d matches (%s - %s ... %s - %s), closes %s (%s)%s" % (
        country, r["round_id"], r["title"], len(r["matches"]),
        r["matches"][0]["home"], r["matches"][0]["away"],
        r["matches"][-1]["home"], r["matches"][-1]["away"],
        at.strftime("%a %d.%m.%Y %H:%M"), model.ZONES[country],
        ", %d results" % known if known else ""))


def load(folder, country, last, now, report):
    """(rounds in the common shape, were the files readable?)

    `last` is what this gave in the last run. A slip in a file must not take away what
    is published: a round with a mistake stays as it was then, and so do all of them when
    a file is not readable.
    """
    before, _ = _good(country, last if isinstance(last, list) else [])
    try:
        rounds = _read(folder, country, now)
    except ValueError as exc:
        report.warn("%s: %s; the rounds of the last good file count" % (country, exc))
        return list(before.values()), False
    good, bad = _good(country, rounds)
    for r in good.values():
        _tell(country, r, report)
    for place, r, mistake in bad:
        rid = r.get("round_id") if isinstance(r, dict) else None
        stays = model.is_int(rid) and rid not in good and rid in before
        if stays:
            good[rid] = before[rid]
        report.warn("%s: typed round %d %s: %s" % (
            country, place, "stays as it was before" if stays else "is left out", mistake))
    return list(good.values()), True
