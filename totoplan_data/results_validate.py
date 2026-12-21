"""Validator of results.json (schema v1), in the style of validate.py.

validate(doc) returns a list of error strings; empty means valid. An invalid
document is never written, and an invalid old file counts as missing.
"""

import json

from .results import MATCHES, MAX_PROGRAMS, MAX_WINDOWS, SCHEMA_VERSION
from .timeutil import parse_z
from .validate import _is_int, _z

MAX_BYTES = 256 * 1024


def _goals_ok(home, away):
    if home is None and away is None:
        return True
    return all(_is_int(x) and x >= 0 for x in (home, away))


def _time(x):
    """A real UTC time with Z."""
    if not _z(x):
        return False
    try:
        parse_z(x)
    except ValueError:
        return False
    return True


def _check_match(errs, w, m):
    for f in ("home", "away"):
        if not (isinstance(m.get(f), str) and m[f].strip() and len(m[f]) <= 40):
            errs.append("%s: %s must be 1..40 characters" % (w, f))
    if not _time(m.get("kickoff")):
        errs.append(w + ": kickoff must be UTC ISO-8601 with Z")
    if m.get("changed_at") is not None and not _time(m["changed_at"]):
        errs.append(w + ": changed_at must be null or UTC ISO-8601 with Z")
    for f in ("official", "postponed", "drawn", "extra_time"):
        if not isinstance(m.get(f), bool):
            errs.append("%s: %s must be true or false" % (w, f))
    status, result = m.get("status"), m.get("result")
    home, away = m.get("home_goals"), m.get("away_goals")
    if not _goals_ok(home, away):
        errs.append(w + ": goals must be two numbers or both null")
        return
    if status not in ("NS", "LIVE", "FT"):
        errs.append(w + ": status must be NS, LIVE or FT")
        return
    if status != "FT":
        if result is not None:
            errs.append(w + ": result needs status FT")
        if m.get("official") or m.get("drawn"):
            errs.append(w + ": official and drawn need status FT")
        if status == "NS" and (home is not None or m.get("extra_time")):
            errs.append(w + ": NS has no score and no extra time")
        if status == "LIVE" and m.get("postponed"):
            errs.append(w + ": LIVE cannot be postponed")
        return
    if result not in ("1", "0", "2"):
        errs.append(w + ": result must be \"1\", \"0\" or \"2\"")
    if m.get("postponed") or m.get("extra_time"):
        errs.append(w + ": FT cannot be postponed or in extra time")
    if m.get("drawn") and (home is not None or not m.get("official")):
        errs.append(w + ": drawn needs the operator's sign and no score")
    if not m.get("official"):
        if home is None:
            errs.append(w + ": a provisional FT needs a score")
        elif result != ("1" if home > away else "2" if away > home else "0"):
            errs.append(w + ": result does not fit the score")


def _check_windows(errs, windows):
    if not isinstance(windows, list):
        errs.append("live_windows must be an array")
        return
    if len(windows) > MAX_WINDOWS:
        errs.append("more than %d live windows" % MAX_WINDOWS)
    prev = None
    for i, x in enumerate(windows):
        if not (isinstance(x, dict) and _time(x.get("from")) and _time(x.get("to"))
                and x["from"] < x["to"]):
            errs.append("live_windows[%d]: needs from < to" % i)
            continue
        if prev is not None and x["from"] <= prev:
            errs.append("live_windows[%d]: windows are not sorted and apart" % i)
        prev = x["to"]


def validate(doc):
    errs = []
    if not isinstance(doc, dict):
        return ["root is not an object"]
    if doc.get("schema_version") != SCHEMA_VERSION or not _is_int(doc.get("schema_version")):
        errs.append("schema_version must be the integer %d" % SCHEMA_VERSION)
    if not _time(doc.get("generated_at")):
        errs.append("generated_at must be UTC ISO-8601 with Z")
    _check_windows(errs, doc.get("live_windows"))
    programs = doc.get("programs")
    if not isinstance(programs, list):
        return errs + ["programs must be an array"]
    if len(programs) > MAX_PROGRAMS:
        errs.append("more than %d programmes" % MAX_PROGRAMS)
    seen, prev_close = set(), None
    for i, p in enumerate(programs):
        w = "programs[%d]" % i
        if not isinstance(p, dict):
            errs.append(w + ": not an object")
            continue
        no = p.get("program_no")
        if not (_is_int(no) and no > 0):
            errs.append(w + ": program_no must be an integer > 0")
        elif no in seen:
            errs.append(w + ": duplicate program_no")
        else:
            seen.add(no)
        if p.get("season") is not None and not isinstance(p["season"], str):
            errs.append(w + ": season must be null or a string")
        if p.get("week") is not None and not _is_int(p["week"]):
            errs.append(w + ": week must be null or an integer")
        if p.get("round_id") is not None and not _is_int(p["round_id"]):
            errs.append(w + ": round_id must be an integer")
        closes = p.get("closes_at")
        if not _time(closes):
            errs.append(w + ": closes_at must be UTC ISO-8601 with Z")
        else:
            if prev_close is not None and closes > prev_close:
                errs.append(w + ": programmes are not sorted by closes_at, newest first")
            prev_close = closes
        ms = p.get("matches")
        if not (isinstance(ms, list) and len(ms) == MATCHES
                and all(isinstance(m, dict) and _is_int(m.get("no")) for m in ms)
                and [m["no"] for m in ms] == list(range(1, MATCHES + 1))):
            errs.append(w + ": matches must be the numbers 1..%d in order" % MATCHES)
            continue
        for m in ms:
            _check_match(errs, "%s.match[%d]" % (w, m["no"]), m)
        state = p.get("state")
        if state not in ("upcoming", "running", "final"):
            errs.append(w + ": bad state")
        elif (state == "final") != all(m.get("official") is True for m in ms):
            errs.append(w + ": final means that all matches are official")
        elif state == "upcoming" and any(m.get("status") != "NS" for m in ms):
            errs.append(w + ": upcoming means that all matches are NS")
    try:
        if len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_BYTES:
            errs.append("document larger than 256 KB")
    except (TypeError, ValueError):
        errs.append("document is not serialisable")
    return errs
