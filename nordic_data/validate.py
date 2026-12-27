"""The contract with the apps. Both return a list of errors; empty means valid.

Strict on purpose: no unknown field and no missing one. A file that fails is
not written and the old one stays.
"""

import json
import re

from . import model

MAX_BYTES = 256 * 1024
_Z = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
_HEAD = {"schema", "country", "data", "generated_at", "rounds"}
_COUPON_ROUND = set(model.ROUND_KEYS) - {"cancelled"} | {"status", "is_default"}


def _z(x):
    return isinstance(x, str) and bool(_Z.match(x)) and model.utc_time(x) == x


def _str(x, optional=False):
    if x is None:
        return optional
    return isinstance(x, str) and x == model.text(x)


def _count(x, optional=False):
    if x is None:
        return optional
    return model.is_int(x) and x >= 0


def _keys(errs, where, obj, wanted, optional=()):
    if not isinstance(obj, dict):
        errs.append("%s: not an object" % where)
        return False
    missing, unknown = wanted - set(obj), set(obj) - wanted - set(optional)
    if missing or unknown:
        errs.append("%s: missing %s, unknown %s" % (where, sorted(missing), sorted(unknown)))
    return not missing


def _head(doc, country, extra, optional=()):
    errs = []
    if not _keys(errs, "root", doc, _HEAD | extra, optional):
        return errs, None
    if not (model.is_int(doc["schema"]) and doc["schema"] == 1):
        errs.append("schema must be 1")
    if doc["country"] != country or country not in model.GAMES:
        errs.append("wrong country")
    if doc["data"] not in ("on", "off"):
        errs.append("data must be on or off")
    if not _z(doc["generated_at"]):
        errs.append("generated_at must be UTC with Z")
    n = doc.get("next_check_after_s", 1)
    if not (model.is_int(n) and n > 0):
        errs.append("next_check_after_s must be a positive integer")
    if not isinstance(doc["rounds"], list):
        errs.append("rounds must be a list")
    elif doc["data"] == "off" and doc["rounds"]:
        errs.append("off has no rounds")
    try:
        if len(json.dumps(doc, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_BYTES:
            errs.append("the file is too large")
    except (TypeError, ValueError) as exc:
        errs.append("not JSON: %s" % exc)
    return errs, None if errs else doc["rounds"]


def _round_id(errs, where, country, r, seen):
    """The count of matches of the round's game, or None."""
    rid = r["round_id"]
    if not (model.is_int(rid) and rid > 0) or rid in seen:
        errs.append("%s: round_id must be a positive integer, once" % where)
    else:
        seen.add(rid)
    if r["game"] not in model.GAMES[country]:
        errs.append("%s: unknown game" % where)
        return None
    if not _z(r["closes_at"]):
        errs.append("%s: closes_at" % where)
        return None
    count = model.GAMES[country][r["game"]][0]
    ms = r["matches"]
    if not (isinstance(ms, list) and len(ms) == count
            and all(isinstance(m, dict) for m in ms)
            and [m.get("no") for m in ms] == list(range(1, count + 1))):
        errs.append("%s: needs matches 1..%d" % (where, count))
        return None
    return count


def _coupon_match(errs, where, m):
    if not _keys(errs, where, m, set(model.MATCH_KEYS)):
        return
    ok = (_str(m["home"]) and _str(m["away"]) and _str(m["home_short"], True)
          and _str(m["away_short"], True) and _str(m["league"], True)
          and (m["kickoff"] is None or _z(m["kickoff"])) and isinstance(m["cancelled"], bool))
    if not ok:
        errs.append("%s: a name, time or flag is wrong" % where)
    for key in ("play_pct", "expert_pct"):
        if m[key] is not None and model.percent_triple(m[key]) is None:
            errs.append("%s: %s" % (where, key))
    prob = m["prob"]
    if prob is None:
        if m["prob_src"] is not None:
            errs.append("%s: prob_src without prob" % where)
    elif not (m["prob_src"] == "odds" and isinstance(prob, list) and len(prob) == 3
              and all(model.is_num(p) and 0 < p < 1 for p in prob)
              and 0.98 <= sum(prob) <= 1.02):
        errs.append("%s: prob" % where)


def coupons(doc, country):
    errs, rounds = _head(doc, country, {"next_check_after_s"})
    if rounds is None:
        return errs
    seen, defaults, open_ids = set(), [], []
    for i, r in enumerate(rounds):
        where = "rounds[%d]" % i
        if not _keys(errs, where, r, _COUPON_ROUND):
            continue
        if _round_id(errs, where, country, r, seen) is None:
            continue
        if not (r["kind"] is None or (country == "no" and r["kind"] in model.KINDS)):
            errs.append("%s: kind" % where)
        if not _str(r["title"]):
            errs.append("%s: title" % where)
        if not (r["week"] is None or (model.is_int(r["week"]) and 1 <= r["week"] <= 53)):
            errs.append("%s: week" % where)
        if not (r["opens_at"] is None or _z(r["opens_at"])):
            errs.append("%s: opens_at" % where)
        if not (model.is_int(r["row_price"]) and r["row_price"] > 0):
            errs.append("%s: row_price" % where)
        if not (_count(r["turnover"], True) and _count(r["carryover"], True)):
            errs.append("%s: money must be a whole number or null" % where)
        clock = "open" if r["closes_at"] > doc["generated_at"] else "closed"
        if r["status"] not in (clock, "cancelled"):
            errs.append("%s: status does not fit the clock" % where)
        if r["status"] == "open":
            open_ids.append((r["closes_at"], r["round_id"]))
        if r["is_default"] is True:
            defaults.append((r["closes_at"], r["round_id"]))
        elif r["is_default"] is not False:
            errs.append("%s: is_default" % where)
        for m in r["matches"]:
            _coupon_match(errs, "%s match %d" % (where, m["no"]), m)
    if not errs and defaults != sorted(open_ids)[:1]:
        errs.append("is_default belongs to the open round that closes first")
    return errs


def _result(errs, where, m):
    if not _keys(errs, where, m, set(model.RESULT_KEYS)):
        return
    if not all(isinstance(m[k], bool) for k in ("official", "postponed", "drawn", "extra_time")):
        errs.append("%s: a flag is not yes or no" % where)
        return
    status, sign, goals = m["status"], m["result"], (m["home_goals"], m["away_goals"])
    if not (goals == (None, None) or all(_count(g) for g in goals)):
        errs.append("%s: goals must be two numbers or two nulls" % where)
        return
    if status == "FT":
        if sign not in model.SIGNS:
            errs.append("%s: FT needs a sign" % where)
        elif m["drawn"]:
            if goals != (None, None):
                errs.append("%s: a drawn sign has no score" % where)
        elif goals != (None, None) and sign != (
                "1" if goals[0] > goals[1] else "2" if goals[1] > goals[0] else "X"):
            errs.append("%s: the sign does not fit the score" % where)
    elif status not in ("NS", "LIVE"):
        errs.append("%s: status" % where)
    else:
        if sign is not None or m["official"] or m["drawn"]:
            errs.append("%s: a sign only with FT" % where)
        if status == "NS" and goals != (None, None):
            errs.append("%s: NS has no score" % where)
    if m["postponed"] and status != "NS":
        errs.append("%s: postponed only with NS" % where)
    if not (m["kickoff"] is None or _z(m["kickoff"])):
        errs.append("%s: kickoff" % where)


def results(doc, country):
    errs, rounds = _head(doc, country, {"live_windows"}, ("next_check_after_s",))
    if rounds is None:
        return errs
    windows = doc["live_windows"]
    if not (isinstance(windows, list) and len(windows) <= 40 and all(
            isinstance(w, dict) and set(w) == {"from", "to"} and _z(w["from"]) and _z(w["to"])
            and w["from"] < w["to"] for w in windows)):
        errs.append("live_windows")
    seen = set()
    for i, r in enumerate(rounds):
        where = "rounds[%d]" % i
        if not _keys(errs, where, r, {"game", "round_id", "closes_at", "matches"}, ("prizes",)):
            continue
        if _round_id(errs, where, country, r, seen) is None:
            continue
        for m in r["matches"]:
            _result(errs, "%s match %d" % (where, m["no"]), m)
        prizes = r.get("prizes", [])
        if not (isinstance(prizes, list) and all(
                isinstance(p, dict) and set(p) == {"correct", "winners", "amount"}
                and _count(p["correct"]) and _count(p["winners"]) and _count(p["amount"], True)
                for p in prizes)):
            errs.append("%s: prizes" % where)
    return errs
