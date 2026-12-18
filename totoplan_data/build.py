"""Assemble bulletins and the bulten.json document (schema v1)."""

import hashlib
import json

from .timeutil import iso_z

PCT_FLOOR = 0.1  # percent; avoids dividing by zero in value


def compute_value(prob, pct):
    return [round(p / (max(c, PCT_FLOOR) / 100.0), 2) for p, c in zip(prob, pct)]


def crowd_prob(pct):
    """Fallback probabilities: the public's shares as fractions, each share floored at
    PCT_FLOOR so no sign gets 0 (the validator and the app reject prob <= 0)."""
    f = [max(c, PCT_FLOOR) for c in pct]
    s = sum(f)
    return [round(c / s, 4) for c in f]


def build_match(m, teammap, pct=None, n_sources=None, odds=None):
    """One match object. pct: (p1,p0,p2); odds: {'prob': [...], 'src': 'odds'}."""
    prob, prob_src = None, None
    if odds:
        prob, prob_src = list(odds["prob"]), "odds"
    elif pct:
        prob, prob_src = crowd_prob(pct), "crowd"
    value = compute_value(prob, pct) if (prob and pct) else None
    return {
        "no": m.no,
        "home": m.home[:40],
        "away": m.away[:40],
        "home_short": teammap.short(m.home),
        "away_short": teammap.short(m.away),
        "league": m.league,
        "kickoff": iso_z(m.kickoff),
        "cancelled": False,
        "play_pct": list(pct) if pct else None,
        "play_pct_sources": n_sources if pct else None,
        "prob": prob,
        "prob_src": prob_src,
        "value": value,
    }


def build_bulletin(rnd, matches, program_no, teammap, *, pct_by_ext, pct_at,
                   odds_by_ext, odds_at, turnover, carryover, opens_at):
    """pct_by_ext: {ext: (triple, n)}; odds_by_ext: {ext: {'prob', 'src'}}."""
    ms = []
    for m in matches:
        p = pct_by_ext.get(m.ext_id)
        ms.append(build_match(m, teammap,
                              pct=tuple(p[0]) if p else None,
                              n_sources=p[1] if p else None,
                              odds=odds_by_ext.get(m.ext_id)))
    return {
        "id": "sportoto-%d" % program_no,
        "program_no": program_no,
        "week": rnd.week,
        "season": rnd.season,
        "title": rnd.title[:40],
        "opens_at": iso_z(opens_at) if opens_at else None,
        "closes_at": iso_z(rnd.closes_at),
        "status": "open",
        "is_default": False,
        "estimated_turnover_try": turnover,
        "carryover_try": None if carryover is None else int(round(carryover)),
        "percentages_at": pct_at,
        "odds_at": odds_at if any(m["prob_src"] == "odds" for m in ms) else None,
        "matches": ms,
    }


def finalize(bulletins, now):
    """Set status by time, sort, mark the default, cap at 4."""
    for b in bulletins:
        closed = b["closes_at"] <= iso_z(now)
        if b["status"] != "cancelled":
            b["status"] = "closed" if closed else "open"
        b["is_default"] = False
    bulletins.sort(key=lambda b: b["closes_at"])
    open_ones = [b for b in bulletins if b["status"] == "open"]
    closed_ones = [b for b in bulletins if b["status"] != "open"]
    while len(open_ones) + len(closed_ones) > 4 and closed_ones:
        closed_ones.pop(0)  # oldest closed first
    open_ones = open_ones[:4]
    out = sorted(closed_ones + open_ones, key=lambda b: b["closes_at"])
    first_open = next((b for b in out if b["status"] == "open"), None)
    if first_open:
        first_open["is_default"] = True
    return out


def build_document(bulletins, now, next_check_s):
    return {
        "schema": 1,
        "generated_at": iso_z(now),
        "next_check_after_s": next_check_s,
        "notice_tr": None,
        "active_bulletins": bulletins,
    }


def dumps(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))


def content_hash(doc):
    """sha256 of the document without generated_at."""
    d = {k: v for k, v in doc.items() if k != "generated_at"}
    canon = json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


INDEX_HTML = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Toto Plan veri</title></head>
<body style="font-family:sans-serif;max-width:32em;margin:2em auto;padding:0 1em">
<h1>Toto Plan veri</h1>
<p>Son g&uuml;ncelleme: %s</p>
<p><a href="%s">bulten.json</a></p>
</body></html>
"""
