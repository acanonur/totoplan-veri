"""The two documents of a country from the loaded and the typed rounds."""

from datetime import timedelta

from totoplan_data.timeutil import iso_z, parse_z

from . import model, schedule, state

SCHEMA = 1
NEXT_CHECK, NEXT_CHECK_SOON, NEXT_CHECK_OFF = 900, 300, 21600
NEXT_CHECK_TYPED = 3600                 # no typed round is open; one may come at any time
CLOSED_STAYS = timedelta(hours=3)       # a closed round stays in coupons.json
KEEP = timedelta(days=35)               # ... and in results.json
WINDOW_AFTER = timedelta(hours=3)
MAX_WINDOWS = 40
MAX_ROUNDS = 40                         # five weeks have about 18


def merge(loaded, typed):
    """Typed rounds win over loaded ones with the same round_id.

    Typed results win match by match; of the other matches the loaded results stay.
    """
    by_id = {r["round_id"]: r for r in loaded}
    for r in typed:
        old = by_id.get(r["round_id"], {})
        if old.get("game") != r["game"]:
            old = {}
        new = dict(r, **{k: old.get(k) for k in ("results", "prizes", "done", "told_at")})
        if r["results"] is not None:
            by_no = {m["no"]: m for m in r["results"]}
            known = new["results"] or [model.new_result(m["no"], m["kickoff"])
                                       for m in r["matches"]]
            new["results"] = [_typed_over(m, by_no.get(m["no"])) for m in known]
        by_id[r["round_id"]] = new
    return list(by_id.values())


def _typed_over(known, typed):
    if not typed:
        return known
    return dict(typed, kickoff=typed["kickoff"] or known["kickoff"])


def off(country, now):
    head = {"schema": SCHEMA, "country": country, "data": "off", "generated_at": iso_z(now),
            "next_check_after_s": NEXT_CHECK_OFF}
    return dict(head, rounds=[]), dict(head, live_windows=[], rounds=[])


def coupons(country, rounds, now):
    out = []
    for r in sorted(rounds, key=lambda r: (r["closes_at"], r["round_id"])):
        since = now - parse_z(r["closes_at"])
        if since >= CLOSED_STAYS or not r["matches"]:
            continue
        status = ("cancelled" if r["cancelled"]
                  else "open" if since < timedelta(0) else "closed")
        entry = {k: r[k] for k in model.ROUND_KEYS if k not in ("cancelled", "matches")}
        entry.update(status=status, is_default=False, matches=r["matches"])
        out.append(entry)
    for entry in out:
        if entry["status"] == "open":
            entry["is_default"] = True
            break
    soon = schedule.closing_soon([r for r in out if r["status"] == "open"], now)
    return {"schema": SCHEMA, "country": country, "data": "on", "generated_at": iso_z(now),
            "next_check_after_s": NEXT_CHECK_SOON if soon else NEXT_CHECK,
            "rounds": out[:MAX_ROUNDS]}


def running(matches, now):
    """Those that kicked off less than 3 hours ago and have no final result."""
    return [m for m in matches
            if m["status"] != "FT" and not m["postponed"] and m["kickoff"]
            and timedelta(0) <= now - parse_z(m["kickoff"]) < WINDOW_AFTER]


def live_windows(rounds, now):
    """Merged [kick-off - 5 min, kick-off + 3 h] of the matches still to be decided."""
    spans = sorted(
        (parse_z(m["kickoff"]) - schedule.START_EARLY, parse_z(m["kickoff"]) + WINDOW_AFTER)
        for r in rounds if not r.get("done") and not r.get("cancelled")
        for m in r["results"] if m["kickoff"] and m["status"] != "FT" and not m["postponed"])
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [{"from": iso_z(a), "to": iso_z(b)} for a, b in merged if b > now][:MAX_WINDOWS]


def results(country, rounds, now):
    """Rounds that have results (a results source, or typed ones), newest close first."""
    kept = state.nearest([r for r in rounds
                          if r.get("results") and now - parse_z(r["closes_at"]) < KEEP],
                         now, MAX_ROUNDS)
    kept.sort(key=lambda r: (r["closes_at"], r["round_id"]), reverse=True)
    out = []
    for r in kept:
        entry = {"game": r["game"], "round_id": r["round_id"], "closes_at": r["closes_at"],
                 "matches": [{k: m[k] for k in model.RESULT_KEYS} for m in r["results"]]}
        if r.get("prizes"):
            entry["prizes"] = r["prizes"]
        out.append(entry)
    return {"schema": SCHEMA, "country": country, "data": "on", "generated_at": iso_z(now),
            "live_windows": live_windows(kept, now), "rounds": out}
