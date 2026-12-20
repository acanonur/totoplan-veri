"""Schema v1 validator. Mirrors the app parser rules (DESIGN-app-bulletin 1).

validate(doc) returns a list of error strings; empty means valid. The run
refuses to publish an invalid file and keeps the old one.
"""

import json
import re

from .timeutil import parse_z

MAX_BYTES = 512 * 1024
MATCHES = 15
_Z = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _z(x):
    return isinstance(x, str) and bool(_Z.match(x))


def _check_triple(errs, where, vals, lo, hi, sum_lo, sum_hi, strict_low=False):
    if not (isinstance(vals, list) and len(vals) == 3 and all(_is_num(v) for v in vals)):
        errs.append("%s: must be three numbers" % where)
        return
    for v in vals:
        if v < lo or v > hi or (strict_low and v <= lo):
            errs.append("%s: value %s out of range" % (where, v))
    s = sum(vals)
    if not (sum_lo <= s <= sum_hi):
        errs.append("%s: sum %.4f outside %s..%s" % (where, s, sum_lo, sum_hi))


def validate(doc):
    errs = []
    if not isinstance(doc, dict):
        return ["root is not an object"]
    if doc.get("schema") != 1 or not _is_int(doc.get("schema")):
        errs.append("schema must be the integer 1")
    if not _z(doc.get("generated_at")):
        errs.append("generated_at must be UTC ISO-8601 with Z")
    n = doc.get("next_check_after_s")
    if n is not None and not (_is_int(n) and n > 0):
        errs.append("next_check_after_s must be a positive integer")
    notice = doc.get("notice_tr")
    if notice is not None and not (isinstance(notice, str) and len(notice) <= 140):
        errs.append("notice_tr must be a string of at most 140 characters")
    bl = doc.get("active_bulletins")
    if not isinstance(bl, list):
        return errs + ["active_bulletins must be an array"]
    if len(bl) > 4:
        errs.append("more than 4 bulletins")
    prev_close = None
    defaults = opens = 0
    seen_no, seen_id = set(), set()
    for i, b in enumerate(bl):
        w = "bulletin[%d]" % i
        if not isinstance(b, dict):
            errs.append(w + ": not an object")
            continue
        if not (isinstance(b.get("id"), str) and b["id"].strip()):
            errs.append(w + ": id missing")
        elif b["id"] in seen_id:
            errs.append(w + ": duplicate id")
        else:
            seen_id.add(b["id"])
        pn = b.get("program_no")
        if not (_is_int(pn) and pn > 0):
            errs.append(w + ": program_no must be an integer > 0")
        elif pn in seen_no:
            errs.append(w + ": duplicate program_no")
        else:
            seen_no.add(pn)
        if b.get("week") is not None and not (_is_int(b["week"]) and b["week"] > 0):
            errs.append(w + ": week must be null or an integer > 0")
        t = b.get("title")
        if not (isinstance(t, str) and t.strip() and len(t) <= 40):
            errs.append(w + ": title must be 1..40 characters")
        c = b.get("closes_at")
        if not _z(c):
            errs.append(w + ": closes_at must be UTC ISO-8601 with Z")
        else:
            cd = parse_z(c)
            if prev_close is not None and cd < prev_close:
                errs.append(w + ": bulletins are not sorted by closes_at")
            prev_close = cd
        for f in ("opens_at", "percentages_at", "odds_at"):
            if b.get(f) is not None and not _z(b[f]):
                errs.append("%s: %s must be UTC ISO-8601 with Z" % (w, f))
        st = b.get("status")
        if st not in ("open", "closed", "cancelled"):
            errs.append(w + ": bad status")
        if b.get("is_default") is True:
            defaults += 1
            if st != "open":
                errs.append(w + ": default bulletin must be open")
        if st == "open":
            opens += 1
        for f in ("estimated_turnover_try", "carryover_try"):
            v = b.get(f)
            if v is not None and not (_is_num(v) and v >= 0):
                errs.append("%s: %s must be null or >= 0" % (w, f))
        ms = b.get("matches")
        if not isinstance(ms, list) or len(ms) != MATCHES:
            errs.append(w + ": matches must be exactly %d" % MATCHES)
            continue
        if sorted(m.get("no") if isinstance(m, dict) else None for m in ms
                  if isinstance(m, dict) and _is_int(m.get("no"))) != list(range(1, MATCHES + 1)):
            errs.append(w + ": match numbers must be 1..%d once each" % MATCHES)
        for m in ms:
            if not isinstance(m, dict):
                errs.append(w + ": match is not an object")
                continue
            mw = "%s.match[%s]" % (w, m.get("no"))
            for f in ("home", "away"):
                if not (isinstance(m.get(f), str) and m[f].strip()):
                    errs.append("%s: %s is blank" % (mw, f))
                elif len(m[f]) > 40:
                    errs.append("%s: %s longer than 40" % (mw, f))
            for f in ("home_short", "away_short"):
                v = m.get(f)
                if v is not None and not (isinstance(v, str) and v.strip() and len(v) <= 20):
                    errs.append("%s: %s must be null or 1..20 characters" % (mw, f))
            if m.get("kickoff") is not None and not _z(m["kickoff"]):
                errs.append(mw + ": kickoff must be UTC ISO-8601 with Z")
            if m.get("play_pct") is not None:
                _check_triple(errs, mw + ".play_pct", m["play_pct"], 0, 100, 97, 103)
            if m.get("prob") is not None:
                _check_triple(errs, mw + ".prob", m["prob"], 0, 1, 0.98, 1.02, strict_low=True)
            if m.get("value") is not None:
                v = m["value"]
                if not (isinstance(v, list) and len(v) == 3 and all(_is_num(x) and x >= 0 for x in v)):
                    errs.append(mw + ".value: must be three numbers >= 0")
            if m.get("prob_src") not in (None, "odds"):
                errs.append(mw + ": prob_src must be odds or null")
            if (m.get("prob") is None) != (m.get("prob_src") is None):
                errs.append(mw + ": prob and prob_src must be both set or both null")
            if m.get("prob") is None and m.get("value") is not None:
                errs.append(mw + ": value needs prob")
            ps = m.get("play_pct_sources")
            if ps is not None and not (_is_int(ps) and 0 <= ps <= 10):
                errs.append(mw + ": play_pct_sources must be a small integer")
    if opens and defaults != 1:
        errs.append("exactly one open bulletin must carry is_default (found %d)" % defaults)
    if not opens and defaults:
        errs.append("is_default set without an open bulletin")
    try:
        size = len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if size > MAX_BYTES:
            errs.append("document larger than 512 KB")
    except (TypeError, ValueError):
        errs.append("document is not serialisable")
    return errs
