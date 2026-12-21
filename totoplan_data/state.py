"""Run state: data/state.json (committed to the data repo).

Layout (all times UTC ISO with Z):
  version, last_publish_at, last_odds_at, last_odds_try_at (last attempt, gates the
  odds cadence), last_deploy_at, content_hash,
  years / years_at          season list cache (refreshed once a day)
  offset {year: n}          gameCycleNo - operator number, last-resort mapping
  closes [iso, ...]         closing times of the published bulletins (gating)
  programs {program_no: {round_id, closes_at, ext, pct, odds, bulletin}}
  results {round_id: {tiers, close}}   operator results, kept for the chain
"""

import json
import os

VERSION = 1


def empty():
    return {"version": VERSION, "last_publish_at": None, "last_odds_at": None,
            "last_odds_try_at": None,
            "last_deploy_at": None, "content_hash": None, "years": [],
            "years_at": None, "offset": {}, "closes": [], "programs": {},
            "results": {}}


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return empty()
    if not isinstance(d, dict) or d.get("version") != VERSION:
        return empty()
    base = empty()
    base.update(d)
    return base


def save(path, state):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, sort_keys=True, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def program(state, program_no):
    return state["programs"].setdefault(str(program_no), {})


def prune(state, now, keep_days=30):
    """Drop programmes and results that closed long ago."""
    from .timeutil import parse_z
    cutoff = now.timestamp() - keep_days * 86400
    for key in list(state["programs"]):
        c = state["programs"][key].get("closes_at")
        if c and parse_z(c).timestamp() < cutoff:
            del state["programs"][key]
    keep = sorted(state["results"], key=lambda r: int(r))[-30:]
    for rid in list(state["results"]):
        if rid not in keep:
            del state["results"][rid]
