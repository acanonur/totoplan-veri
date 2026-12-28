"""data/nordic/state.json: what was read from the sources.

{"version": 1, "countries": {"no": {"rounds": {id: round}, "tried_at", "ok", "typed",
"gone", "written_at"}}}

A stored round is a round of the model plus "source", "results", "done",
"prizes", "listed" (in the last open list), "tried_at" (results asked) and
"told_at" (a source spoke of every match in play). "typed" are the typed rounds
of the last run, "gone" those that were taken out of the Finnish files lately:
their numbers are not free yet. "written_at" is the time of the last published
files: newer files mean that this state is an old copy.
"""

import json
import os

from totoplan_data.timeutil import parse_z

VERSION = 1


def empty():
    return {"version": VERSION, "countries": {}}


def read_json(path):
    """The document of a file, or None when there is none or it is broken."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


def load(path):
    d = read_json(path)
    if (not isinstance(d, dict) or d.get("version") != VERSION
            or not isinstance(d.get("countries"), dict)):
        return empty()
    return d


def save(path, state):
    write_json(path, state, sort_keys=True, indent=1)


def write_json(path, doc, **style):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    # half a character pair (from a damaged file) becomes its JSON escape, not an error
    with open(tmp, "w", encoding="utf-8", errors="backslashreplace") as f:
        json.dump(doc, f, ensure_ascii=False, **style)
        f.write("\n")
    os.replace(tmp, path)


def country(state, code):
    entry = state["countries"].get(code)
    if not (isinstance(entry, dict) and isinstance(entry.get("rounds"), dict)):
        return {"rounds": {}}
    return entry


def nearest(rounds, now, most):
    """The `most` rounds that close or closed nearest to now.

    A long list of coupons to come must not push out the results of the last weeks.
    """
    return sorted(rounds, key=lambda r: abs(now - parse_z(r["closes_at"])))[:most]


def prune(entry, now, keep, most):
    near = [r["round_id"] for r in nearest(entry["rounds"].values(), now, most)
            if now - parse_z(r["closes_at"]) < keep]
    entry["rounds"] = {str(rid): entry["rounds"][str(rid)] for rid in near}
