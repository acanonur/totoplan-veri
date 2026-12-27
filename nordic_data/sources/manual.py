"""Rounds typed by hand: nordic/manual/<country>.json (see nordic/README.md).

The same shape as "rounds" of coupons.json without the computed fields
(status, is_default), plus optional "results". A round with a mistake is left
out with a warning; a file that is not readable raises ValueError.
"""

import json
import os

from .. import model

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
    _need(x is None or (model.is_int(x) and x >= 0), what + " must be a whole number")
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
    _need(goals == (None, None) or all(model.is_int(g) and g >= 0 for g in goals),
          "results %d: give both scores or none" % no)
    _need((sign in model.SIGNS) if status == "FT" else sign is None,
          "results %d: result is \"1\", \"X\" or \"2\" for FT, else null" % no)
    _need(status != "NS" or goals == (None, None), "results %d: NS has no score" % no)
    _need(status == "FT" or not (out["official"] or out["drawn"]),
          "results %d: official and drawn only for FT" % no)
    _need(status == "NS" or not out["postponed"], "results %d: postponed only for NS" % no)
    _need(not out["drawn"] or goals == (None, None), "results %d: a drawn sign has no score" % no)
    if status == "FT" and goals != (None, None):
        _need(sign == ("1" if goals[0] > goals[1] else "2" if goals[1] > goals[0] else "X"),
              "results %d: the sign does not fit the score" % no)
    return out


def _round(country, r):
    _need(isinstance(r, dict), "not an object")
    unknown = set(r) - set(model.ROUND_KEYS) - set(ROUND_EXTRA)
    _need(not unknown, "unknown field %s" % ", ".join(sorted(unknown)))
    _need(r.get("game") in model.GAMES[country], "unknown game %r" % r.get("game"))
    count, price = model.GAMES[country][r["game"]]
    rid = r.get("round_id")
    _need(model.is_int(rid) and rid > 0, "round_id must be a positive number")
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
    _need(model.is_int(row_price) and row_price > 0, "row_price")
    _need(isinstance(r.get("cancelled", False), bool), "cancelled")
    results = None
    if r.get("results") is not None:
        _need(isinstance(r["results"], list), "results must be a list")
        given = [_result(x, matches) for x in r["results"]]
        by_no = {x["no"]: x for x in given}
        _need(len(by_no) == len(given), "results: a match twice")
        results = [by_no.get(m["no"]) or model.new_result(m["no"], m["kickoff"]) for m in matches]
    return {"game": r["game"], "round_id": rid, "kind": kind, "title": title, "week": week,
            "opens_at": _optional_time(r.get("opens_at"), "opens_at"), "closes_at": closes,
            "row_price": row_price, "turnover": _optional_money(r.get("turnover"), "turnover"),
            "carryover": _optional_money(r.get("carryover"), "carryover"),
            "cancelled": r.get("cancelled", False), "matches": matches, "results": results}


def load(folder, country, report):
    """The typed rounds of a country; [] when there is no file."""
    path = os.path.join(folder, country + ".json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError("%s is not readable: %s" % (path, exc)) from exc
    rounds = doc.get("rounds") if isinstance(doc, dict) else None
    if not isinstance(rounds, list):
        raise ValueError("%s has no list \"rounds\"" % path)
    out, seen = [], set()
    for i, r in enumerate(rounds):
        try:
            parsed = _round(country, r)
            _need(parsed["round_id"] not in seen, "this round_id is there twice")
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
            report.warn("%s: typed round %d is left out: %s" % (country, i + 1, exc))
            continue
        seen.add(parsed["round_id"])
        out.append(parsed)
    return out
