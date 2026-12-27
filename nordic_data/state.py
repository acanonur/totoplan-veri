"""data/nordic/state.json: what was read from the sources.

{"version": 1, "countries": {"no": {"rounds": {id: round}, "tried_at", "ok"}}}

A stored round is a round of the model plus "source", "results", "done",
"prizes", "listed" (in the last open list) and "tried_at" (results asked).
Typed rounds are not stored: their file is the truth.
"""

import json
import os

from totoplan_data.timeutil import parse_z

VERSION = 1


def empty():
    return {"version": VERSION, "countries": {}}


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return empty()
    if (not isinstance(d, dict) or d.get("version") != VERSION
            or not isinstance(d.get("countries"), dict)):
        return empty()
    return d


def save(path, state):
    write_json(path, state, sort_keys=True)


def write_json(path, doc, sort_keys=False):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, sort_keys=sort_keys, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def country(state, code):
    entry = state["countries"].setdefault(code, {})
    entry.setdefault("rounds", {})
    return entry


def prune(entry, now, keep):
    for key, r in list(entry["rounds"].items()):
        if now - parse_z(r["closes_at"]) >= keep:
            del entry["rounds"][key]
