"""One run: ask what is due, keep it in the state, build, check and write the files."""

import copy
import json
import os
from datetime import timedelta

from totoplan_data.timeutil import iso_z, parse_z

from . import build, config, model, schedule, state, validate
from .sources import manual, norsk_tipping, veikkaus

MAX_REQUESTS = 3                    # Norway, per run
HEARTBEAT = timedelta(hours=6)      # generated_at must stay young


def _ask(client, url, report, headers=None):
    """The decoded answer, or None with a warning. A source may fail in any way."""
    try:
        return client.get_json(url, headers=headers)
    except Exception as exc:        # network, status, size, JSON, anything
        report.warn("request failed: %s: %s" % (url.split("?")[0], exc))
        return None


def _results_of(round_):
    return [model.new_result(m["no"], m["kickoff"]) for m in round_["matches"]]


# --- Norway ------------------------------------------------------------------

def _store(entry, fresh, source):
    """Put a loaded coupon into the state; what is known of its results stays."""
    key = str(fresh["round_id"])
    old = entry["rounds"].get(key, {})
    stored = dict(old, **fresh)
    stored["source"] = source
    stored["listed"] = True
    if source == "norsk_tipping":
        results = old.get("results") or _results_of(fresh)
        for r, m in zip(results, fresh["matches"]):
            r["kickoff"] = m["kickoff"]
        stored["results"] = results
    else:
        stored["results"] = None
    entry["rounds"][key] = stored


def _drop_replaced(entry, rounds, listed, now, report, same):
    """An open round that the list no longer has, while another one took its place."""
    for key, old in list(entry["rounds"].items()):
        if (old["round_id"] not in listed and parse_z(old["closes_at"]) > now
                and any(same(old, new) for new in rounds)):
            report.warn("round %s left the list before it closed; removed" % key)
            del entry["rounds"][key]


def _combine(first, second):
    """What two answers say about a round: {no: observation}.

    A final result beats a running score, which beats "not started". Of two
    equal ones that differ, a finished coupon's counts, else the second (the
    results address).
    """
    rank = {"NS": 0, "LIVE": 1, "FT": 2}
    out = {}
    for answer in sorted([a for a in (first, second) if a], key=lambda a: a["done"]):
        for no, seen in answer["matches"].items():
            if no not in out or rank[seen["status"]] >= rank[out[no]["status"]]:
                out[no] = seen
    return out


def _apply(round_, seen_by_no, now, report):
    for r in round_["results"]:
        seen = seen_by_no.get(r["no"])
        if not seen:
            continue
        if seen["kickoff"]:
            r["kickoff"] = seen["kickoff"]
        if r["official"] and not seen["official"]:
            continue        # nothing weaker takes a confirmed result away
        if (r["status"] == "LIVE" and seen["status"] == "NS"
                and r["kickoff"] and parse_z(r["kickoff"]) <= now):
            continue        # one address may simply not carry running scores
        new = {k: seen[k] for k in ("status", "home_goals", "away_goals", "result",
                                    "official", "drawn")}
        if r["official"] and any(r[k] != v for k, v in new.items()):
            report.warn("coupon %d match %d: the operator corrected %s to %s"
                        % (round_["round_id"], r["no"], r["result"], new["result"]))
        r.update(new)
        if seen["drawn"]:
            round_["matches"][r["no"] - 1]["cancelled"] = True


def _covers(round_, answer, now):
    """Does this answer say enough that the other address need not be asked?"""
    if not answer:
        return False
    if answer["done"]:
        return True
    waiting = [r for r in round_["results"]
               if r["status"] != "FT" and r["kickoff"] and parse_z(r["kickoff"]) <= now]
    all_over = all(r["status"] == "FT" for r in round_["results"])
    return not all_over and all(
        answer["matches"].get(r["no"], {}).get("status") in ("LIVE", "FT") for r in waiting)


def update_norway(entry, client, now, force, report):
    rounds = entry["rounds"]
    due = [r for r in rounds.values()
           if r.get("source") == "norsk_tipping"
           and (schedule.followed(r, now) if force else schedule.results_due(r, now))]
    # matches being played first, then the one that waited longest
    due.sort(key=lambda r: (not schedule.playing(r, now), r.get("tried_at") or ""))
    due_ids = {r["round_id"] for r in due}
    used, answers = 0, {}
    if (force or schedule.coupons_due(list(rounds.values()), entry.get("tried_at"),
                                      entry.get("ok"), now)
            or any(r.get("listed") for r in due)):
        used += 1
        entry["tried_at"] = iso_z(now)
        entry["ok"] = False
        doc = _ask(client, norsk_tipping.URL_LIVE, report)
        if doc is not None:
            try:
                fresh, answers, listed = norsk_tipping.parse_live_info(doc, now, report)
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                report.warn("the list of open coupons is not usable: %s" % exc)
            else:
                entry["ok"] = True
                _drop_replaced(entry, fresh, listed, now, report,
                               lambda a, b: a["kind"] == b["kind"])
                for old in rounds.values():
                    old["listed"] = old["round_id"] in listed
                for r in fresh:
                    _store(entry, r, "norsk_tipping")
    turns = [r["round_id"] for r in due]
    for r in sorted(rounds.values(), key=lambda r: (turns.index(r["round_id"])
                                                    if r["round_id"] in turns else len(turns))):
        live = answers.get(r["round_id"])
        second = None
        waiting = r["round_id"] in due_ids
        if waiting and used < MAX_REQUESTS and not _covers(r, live, now):
            used += 1
            r["tried_at"] = iso_z(now)
            doc = _ask(client, norsk_tipping.url_before(r["closes_at"]), report)
            if doc is not None:
                second = _other(doc, r, now, report)
        elif waiting and live:
            r["tried_at"] = iso_z(now)
        if not r.get("results"):
            continue
        _apply(r, _combine(live, second), now, report)
        for answer in (live, second):
            if answer and answer["done"]:
                r["done"] = True
                r["prizes"] = answer["prizes"] or r.get("prizes")


def _other(doc, round_, now, report):
    """The answer of the results address, only when it is about this coupon."""
    if not isinstance(doc, dict) or doc.get("gameEngineBetObjectId") != round_["round_id"]:
        report.info("coupon %d is not at the results address yet" % round_["round_id"])
        return None
    try:
        return norsk_tipping.parse_results(doc, now, report)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        report.warn("coupon %d: the answer is not usable: %s" % (round_["round_id"], exc))
        return None


# --- Finland -----------------------------------------------------------------

def update_finland(entry, client, now, force, report):
    """Only with the written permission (config.resolve)."""
    rounds = entry["rounds"]
    if not (force or schedule.coupons_due(list(rounds.values()), entry.get("tried_at"),
                                          entry.get("ok"), now)):
        return
    entry["tried_at"] = iso_z(now)
    entry["ok"] = False
    doc = _ask(client, veikkaus.URL_DRAWS, report, veikkaus.HEADERS)
    if doc is None:
        return
    try:
        fresh = veikkaus.parse_draws(doc, report)
    except ValueError as exc:
        report.warn("the list of open rounds is not usable: %s" % exc)
        return
    entry["ok"] = True
    listed = {d.get("id") for d in doc if isinstance(d, dict)}
    _drop_replaced(entry, fresh, listed, now, report, lambda a, b: a["game"] == b["game"])
    asked = 0
    for r in sorted(fresh, key=lambda r: r["closes_at"]):
        old = entry["rounds"].get(str(r["round_id"]))
        answered = False
        # the operator says these figures are meant to be read only until the round closes
        if parse_z(r["closes_at"]) > now and asked < veikkaus.MAX_ROUNDS:
            asked += 1
            pop = _ask(client, veikkaus.URL_POPULARITY % r["round_id"], report, veikkaus.HEADERS)
            if pop is not None:
                try:
                    veikkaus.add_popularity(r, pop, report)
                    answered = True
                except (ValueError, TypeError, AttributeError) as exc:
                    report.warn("round %d: percentages not usable: %s" % (r["round_id"], exc))
        if not answered and old and len(old["matches"]) == len(r["matches"]):
            r["turnover"] = old["turnover"]
            for m, before in zip(r["matches"], old["matches"]):
                if (m["home"], m["away"]) == (before["home"], before["away"]):
                    m["play_pct"] = before["play_pct"]
        _store(entry, r, "veikkaus")


UPDATE = {"norsk_tipping": update_norway, "veikkaus": update_finland}


# --- writing -----------------------------------------------------------------

def _old(path, check, country):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        return None if check(doc, country) else doc
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


def should_write(doc, old, now, force, fresh):
    """fresh: the source answered at its last try, so a new time is honest."""
    if old is None or (force and doc["data"] == "on"):
        return True

    def content(d):
        return {k: v for k, v in d.items() if k != "generated_at"}

    if content(doc) != content(old):
        return True
    return (doc["data"] == "on" and fresh
            and now - parse_z(old["generated_at"]) >= HEARTBEAT - timedelta(seconds=schedule.SLACK))


def run_country(country, entry, st, client, now, out_dir, manual_dir, force, report):
    """(exit code, changed). The state entry is only kept when the files are good."""
    on, source = config.resolve(country, entry, report)
    work = copy.deepcopy(state.country(st, country))
    fresh = True
    if on:
        try:
            typed = manual.load(manual_dir, country, report)
        except ValueError as exc:
            report.warn("%s: %s; the old files stay" % (country, exc))
            return 2, False
        if source in UPDATE:
            UPDATE[source](work, client, now, force, report)
            fresh = work.get("ok") is not False
        state.prune(work, now, build.KEEP)
        loaded = [r for r in work["rounds"].values() if r.get("source") == source]
        rounds = build.merge(loaded, typed)
        docs = (build.coupons(country, rounds, now), build.results(country, rounds, now))
    else:
        docs = build.off(country, now)

    files = []
    for name, doc, check in (("coupons", docs[0], validate.coupons),
                             ("results", docs[1], validate.results)):
        errors = check(doc, country)
        if errors:
            report.warn("%s: the built %s.json is invalid, the old files stay: %s"
                        % (country, name, "; ".join(errors[:5])))
            # keep the time of the try, so that a bad answer is not asked again at once
            before = state.country(st, country)
            before.update({k: work[k] for k in ("tried_at",) if k in work})
            return 2, False
        files.append((os.path.join(out_dir, country, "v1", name + ".json"), doc, check))
    changed = False
    for path, doc, check in files:
        if should_write(doc, _old(path, check, country), now, force, fresh):
            state.write_json(path, doc)
            report.info("wrote %s (%d rounds)" % (path, len(doc["rounds"])))
            changed = True
    st["countries"][country] = work
    return 0, changed
