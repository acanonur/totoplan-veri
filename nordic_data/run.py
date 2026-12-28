"""One run: ask what is due, keep it in the state, build, check and write the files."""

import copy
import os
import traceback
from datetime import timedelta

from totoplan_data.timeutil import iso_z, parse_z

from . import build, config, model, schedule, state, validate
from .sources import manual, norsk_tipping, veikkaus

MAX_REQUESTS = 3                            # Norway, per run
HEARTBEAT = timedelta(hours=6)              # generated_at must stay young
HEARTBEAT_PLAY = timedelta(minutes=30)      # the apps call older results late while matches run
TOLD = timedelta(minutes=20)                # a source that spoke this lately is not silent
PLAYED = timedelta(minutes=100)             # by now a match should be over
NAMES = ("coupons", "results")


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
    """An open round that the list no longer has, while another one took its place.

    The next coupon of the same day of the week does not take its place: the list may
    already show it some minutes before the sale of this one ends.
    """
    for key, old in list(entry["rounds"].items()):
        if (old["round_id"] not in listed and parse_z(old["closes_at"]) > now
                and any(same(old, new) for new in rounds)):
            report.warn("round %s left the list before it closed; removed" % key)
            del entry["rounds"][key]


def _same_coupon(a, b):
    """Two Norwegian coupons for one game day: the operator made it anew under another id."""
    apart = parse_z(a["closes_at"]) - parse_z(b["closes_at"])
    return a["kind"] == b["kind"] and abs(apart) < timedelta(days=1)


def _rank(seen):
    """Final beats withdrawn (to be drawn by lot) beats a running score beats not started."""
    return 2 if seen["postponed"] else {"NS": 0, "LIVE": 1, "FT": 3}[seen["status"]]


def _combine(answers):
    """What the answers say about a round: {no: observation}.

    Of two equal ones that differ, a finished coupon's counts, else the second
    (the results address).
    """
    out = {}
    for answer in sorted(answers, key=lambda a: a["done"]):
        for no, seen in answer["matches"].items():
            if no not in out or _rank(seen) >= _rank(out[no]):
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
        if (r["status"] == "LIVE" and seen["status"] == "NS" and not seen["postponed"]
                and r["kickoff"] and parse_z(r["kickoff"]) <= now):
            continue        # one address may simply not carry running scores
        new = {k: seen[k] for k in ("status", "home_goals", "away_goals", "result",
                                    "official", "postponed", "drawn")}
        if r["official"] and any(r[k] != v for k, v in new.items()):
            report.warn("coupon %d match %d: the operator corrected %s to %s"
                        % (round_["round_id"], r["no"], r["result"], new["result"]))
        r.update(new)
        if (seen["drawn"] or seen["postponed"]) and round_["matches"]:
            round_["matches"][r["no"] - 1]["cancelled"] = True


def _final(round_):
    return all(r["status"] == "FT" for r in round_["results"])


def _covers(round_, answer, now):
    """Does this answer say enough that the other address need not be asked?

    Not when a confirmed sign may be waiting there: the coupon is finished, the match is
    withdrawn (drawn right after the sale stop) or it should be over by now.
    """
    if not answer:
        return False
    if _final(round_):
        return answer["done"] and bool(answer["prizes"])
    for r in round_["results"]:
        seen = answer["matches"].get(r["no"], {})
        if "FT" in (r["status"], seen.get("status")):
            continue
        since = now - parse_z(r["kickoff"] or round_["closes_at"])
        if (answer["done"] or seen.get("postponed") or since >= PLAYED
                or (since >= timedelta(0) and seen.get("status") != "LIVE")):
            return False
    return True


def update_norway(entry, client, now, force, report):
    rounds = entry["rounds"]
    for r in rounds.values():
        r["results"] = r.get("results") or _results_of(r)
    due = [r for r in rounds.values()
           if r.get("source") == "norsk_tipping"
           and (schedule.followed(r, now) if force else schedule.results_due(r, now))]
    # matches being played first, then the one that waited longest
    due.sort(key=lambda r: (not schedule.playing(r, now), r.get("tried_at") or ""))
    due = [(str(r["round_id"]), r.get("listed")) for r in due]
    used, live, found = 0, {}, {}           # what the two addresses say, by coupon
    if (force or schedule.coupons_due(list(rounds.values()), entry.get("tried_at"),
                                      entry.get("ok"), now)
            or any(listed for _, listed in due)):
        used += 1
        entry["tried_at"] = iso_z(now)
        entry["ok"] = False
        doc = _ask(client, norsk_tipping.URL_LIVE, report)
        if doc is not None:
            try:
                fresh, live, listed = norsk_tipping.parse_live_info(doc, now, report)
            except norsk_tipping.UNUSABLE as exc:
                report.warn("the list of open coupons is not usable: %s" % exc)
            else:
                entry["ok"] = bool(fresh) or not listed
                _drop_replaced(entry, fresh, listed, now, report, _same_coupon)
                for old in rounds.values():
                    old["listed"] = old["round_id"] in listed
                for r in fresh:
                    _store(entry, r, "norsk_tipping")
    asked = set()
    for r in [rounds[key] for key, _ in due if key in rounds]:
        url = norsk_tipping.url_before(r["closes_at"])
        if url not in asked and not _covers(r, live.get(r["round_id"]), now):
            if used == MAX_REQUESTS:
                continue                    # its turn comes at the next tick
            used += 1
            asked.add(url)
            doc = _ask(client, url, report)
            if doc is not None:
                found.update(_other(doc, r, rounds, now, report))
        r["tried_at"] = iso_z(now)
    for r in rounds.values():
        # once all is known of a finished coupon, an answer that is not that far says nothing new
        answers = [a.get(r["round_id"]) for a in (live, found)]
        answers = [a for a in answers if a and (a["done"] or not r.get("done"))]
        seen = _combine(answers)
        _apply(r, seen, now, report)
        for answer in answers:
            if answer["done"]:
                r["prizes"] = answer["prizes"] or r.get("prizes")
                # a finished coupon may still lack a sign or its prizes: then the questions go on
                r["done"] = _final(r) and bool(r["prizes"])
        said = [seen.get(m["no"], {}).get("status") for m in build.running(r["results"], now)]
        if "LIVE" in said and None not in said:     # it carries scores and knows every match
            r["told_at"] = iso_z(now)


def _other(doc, round_, rounds, now, report):
    """{round_id: what the results address says}. It may be about another coupon of ours."""
    rid = doc.get("gameEngineBetObjectId") if isinstance(doc, dict) else None
    if rid != round_["round_id"]:
        report.info("coupon %d is not at the results address yet" % round_["round_id"])
    if not model.is_int(rid) or str(rid) not in rounds:
        return {}
    try:
        return {rid: norsk_tipping.parse_results(doc, now, report)}
    except norsk_tipping.UNUSABLE as exc:
        report.warn("coupon %d: the answer is not usable: %s" % (rid, exc))
        return {}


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
    listed = {d["id"] for d in doc if isinstance(d, dict) and model.is_int(d.get("id"))}
    # several rounds of one game may be open at a time, so the closing time decides here
    _drop_replaced(entry, fresh, listed, now, report,
                   lambda a, b: (a["game"], a["closes_at"]) == (b["game"], b["closes_at"]))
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


def _update(source, entry, client, now, force, report):
    """The entry after the questions to its source.

    A fault nobody foresaw must not keep a coupon open after its close or hold back the
    typed rounds: then the old entry counts, and the time of the try is kept, so that the
    source is not asked again at every tick.
    """
    new = copy.deepcopy(entry)
    try:
        UPDATE[source](new, client, now, force, report)
        return new
    except Exception:
        for line in traceback.format_exc().splitlines():
            report.info(line)
        report.warn("%s: the answers could not be read, the old values stay" % source)
        return dict(entry, tried_at=iso_z(now), ok=False)


# --- the state ---------------------------------------------------------------

def _sound(country, round_):
    """Can this round be published? Both files are looked at as they are just before its close."""
    try:
        at = parse_z(round_["closes_at"]) - timedelta(seconds=1)
        return isinstance(round_["matches"], list) and not (
            validate.coupons(build.coupons(country, [round_], at), country)
            or validate.results(build.results(country, [round_], at), country))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False


def _entry(st, country, report):
    """(a copy of the country's part of the state without damaged rounds, the keys of those)"""
    entry, lost = copy.deepcopy(state.country(st, country)), set()
    for name in ("tried_at", "written_at"):
        entry[name] = model.utc_time(entry.get(name))
    for key, r in list(entry["rounds"].items()):
        source = r.get("source") if isinstance(r, dict) else None
        if (_sound(country, r) and str(r["round_id"]) == key
                and (source == "veikkaus" or source == "norsk_tipping" and r.get("results"))):
            for name in ("tried_at", "told_at"):
                r[name] = model.utc_time(r.get(name))
        else:
            report.warn("%s: round %s of the state is damaged and left out" % (country, key))
            del entry["rounds"][key]
            lost.add(key)
    return entry, lost


def _recover(entry, lost, source, old, report):
    """Take over what the published files know and the state does not.

    They are newer than the state when it was lost or comes from an older copy; of a sound
    state only the damaged rounds are missing. So a sign that was published once stays,
    and a round that was followed is followed on.
    """
    docs = {name: doc for name, doc in old.items() if doc and doc["data"] == "on"}
    newest = max([doc["generated_at"] for doc in docs.values()], default="")
    newer, taken = newest > (entry["written_at"] or ""), set()
    for name in [n for n in NAMES if n in docs]:
        for r in copy.deepcopy(docs[name]["rounds"]):
            key = str(r["round_id"])
            if not (newer or key in lost):
                continue
            taken.add(key)
            mine = entry["rounds"].setdefault(key, {
                **dict.fromkeys(model.ROUND_KEYS), "cancelled": False, "matches": [],
                "source": source, "listed": False, "results": None})
            if name == "coupons":
                mine.update({k: r[k] for k in model.ROUND_KEYS if k != "cancelled"},
                            cancelled=r["status"] == "cancelled")
                continue
            mine.update(game=r["game"], round_id=r["round_id"], closes_at=r["closes_at"],
                        prizes=r.get("prizes") or mine.get("prizes"))
            mine["results"] = [new if _rank(new) >= _rank(known) else known for new, known
                               in zip(r["matches"], mine["results"] or r["matches"])]
    if newer:
        entry["written_at"] = newest
    if taken:
        report.warn("the state is damaged or older than the published files; %d rounds are "
                    "taken from them" % len(taken))


# --- writing -----------------------------------------------------------------

def _errors(name, doc, country):
    return (validate.coupons if name == "coupons" else validate.results)(doc, country)


def _old(path, name, country):
    doc = state.read_json(path)
    try:
        return None if doc is None or _errors(name, doc, country) else doc
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        return None


def should_write(doc, old, now, force, fresh, heartbeat=HEARTBEAT):
    """fresh: the source answered at its last try, so a new time is honest."""
    if old is None or (force and doc["data"] == "on"):
        return True

    def content(d):
        return {k: v for k, v in d.items() if k != "generated_at"}

    if content(doc) != content(old):
        return True
    age = now - parse_z(old["generated_at"])
    slack = timedelta(seconds=schedule.SLACK)
    # a time to come: the clock was wrong when the old file was written
    return doc["data"] == "on" and (age < -slack or fresh and age >= heartbeat - slack)


def _told(rounds, now):
    """Did a source speak lately of every match that is being played?"""
    return all(r.get("told_at") and timedelta(0) <= now - parse_z(r["told_at"]) < TOLD
               for r in rounds if build.running(r["results"] or [], now))


def run_country(country, entry, st, client, now, out_dir, manual_dir, force, report):
    """(exit code, changed). The state entry is only kept when the files are good."""
    on, source = config.resolve(country, entry, now, report)
    paths = {name: os.path.join(out_dir, country, "v1", name + ".json") for name in NAMES}
    old = {name: _old(paths[name], name, country) for name in NAMES}
    (work, lost), code, rounds = _entry(st, country, report), 0, []
    if on:
        typed, readable = manual.load(manual_dir, country, work.get("typed"), now, report)
        if not readable:
            code = 2
            if source not in UPDATE and not isinstance(work.get("typed"), list):
                return code, False      # nobody knows what was typed: the old files stay
        work["typed"] = typed
        if source in UPDATE:
            _recover(work, lost, source, old, report)
            work = _update(source, work, client, now, force, report)
        state.prune(work, now, build.KEEP, 2 * build.MAX_ROUNDS)
        loaded = [r for r in work["rounds"].values() if r.get("source") == source]
        for r in build.merge(loaded, typed):
            if _sound(country, r):
                rounds.append(r)
            else:                       # one bad round must not hold back the others
                report.warn("%s: round %d is not published, it has a wrong value"
                            % (country, r["round_id"]))
        docs = {"coupons": build.coupons(country, rounds, now),
                "results": build.results(country, rounds, now)}
        if source not in UPDATE and not docs["coupons"]["rounds"]:
            # Nobody typed the next round yet. "There is no open round" would be wrong; with
            # "off" the apps ask for the matches, as they do without any data.
            docs["coupons"] = dict(build.off(country, now)[0],
                                   next_check_after_s=build.NEXT_CHECK_TYPED)
    else:
        docs = dict(zip(NAMES, build.off(country, now)))

    for name in NAMES:
        errors = _errors(name, docs[name], country)
        if errors:
            report.warn("%s: the built %s.json is invalid, the old files stay: %s"
                        % (country, name, "; ".join(errors[:5])))
            # keep the time of the try, so that a bad answer is not asked again at once
            st["countries"][country] = dict(state.country(st, country), **{
                k: work[k] for k in ("tried_at",) if k in work})
            return 2, False
    answered = source not in UPDATE or work.get("ok") is not False
    in_play = any(build.running(r["matches"], now) for r in docs["results"]["rounds"])
    changed = False
    for name in NAMES:
        beat, fresh = HEARTBEAT, answered
        if name == "results" and in_play:
            beat, fresh = HEARTBEAT_PLAY, _told(rounds, now)
        if should_write(docs[name], old[name], now, force, fresh, beat):
            state.write_json(paths[name], docs[name], separators=(",", ":"))
            report.info("wrote %s (%d rounds)" % (paths[name], len(docs[name]["rounds"])))
            changed = True
    if on and changed:
        work["written_at"] = iso_z(now)
    st["countries"][country] = work
    return code, changed
