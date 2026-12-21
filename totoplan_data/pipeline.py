"""One pipeline run: fetch, join, build, validate, write.

run_pipeline() never prints and never touches the network by itself; it uses
the client it is given, so tests can pass a fake.
"""

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from . import build, schedule, state as state_mod, turnover, validate
from .report import Report
from .sources import dealers, odds, operator
from .timeutil import iso_z, parse_z

HEARTBEAT = timedelta(hours=6)
RESULT_WINDOW = 13          # closed rounds kept for turnover (12 + 1 for rollover)
RESULT_RETRY_DAYS = 7
ODDS_KEEP = timedelta(hours=36)
YEARS_TTL = timedelta(hours=24)


@dataclass
class RunResult:
    changed: bool = False
    ran: bool = True
    exit_code: int = 0
    message: str = ""
    doc: dict = None
    report: Report = field(default_factory=Report)


def _round_program(state, round_id):
    for key, p in state["programs"].items():
        if p.get("round_id") == round_id:
            return key, p
    return None, None


def _load_rounds(client, state, now, report, force):
    years = state.get("years") or []
    at = state.get("years_at")
    if force or not years or not at or now - parse_z(at) > YEARS_TTL:
        years = operator.fetch_years(client)
        state["years"], state["years_at"] = years, iso_z(now)
    rounds = []
    for y in operator.years_to_query(years, now):
        rounds.extend(operator.fetch_rounds(client, y))
    rounds.sort(key=lambda r: r.close_local)
    return rounds


def _resolve_program_no(rnd, matches, readings, state, report, dates):
    logo = operator.agreed_program_no(matches)
    seen = Counter(r.program_no for r in readings if isinstance(r.program_no, int))
    dealer = seen.most_common(1)[0][0] if seen else None
    if logo and dealer and logo != dealer:
        report.warn("round %d: logo number %d differs from dealer number %d"
                    % (rnd.id, logo, dealer))
    no = logo or dealer
    if no is None:
        d = dates()
        no = d.get(rnd.close_local)
    if no is None:
        off = (state.get("offset") or {}).get(rnd.year)
        if off is not None and rnd.week:
            no = rnd.week + off
            report.warn("round %d: program number from stored offset" % rnd.id)
    if no is not None and rnd.week and (logo or dealer):
        state.setdefault("offset", {})[rnd.year] = no - rnd.week
    return no


def _pct_equal(a, b):
    return a == b


def run_pipeline(*, client, now, state, out_dir, archive_dir, teammap, env=None,
                 force=False, report=None):
    report = report or Report()
    env = env or {}
    result = RunResult(report=report)
    go, reason, interval = schedule.should_run(now, state, force)
    if not go:
        result.ran = False
        result.message = "skipped: " + reason
        return result
    report.info("run: " + reason)

    out_json = os.path.join(out_dir, "v1", "bulten.json")
    have_old = os.path.exists(out_json)

    # 1. Operator programme ---------------------------------------------------
    try:
        all_rounds = _load_rounds(client, state, now, report, force)
    except Exception as exc:  # noqa: BLE001
        report.warn("operator API failed: %s" % exc)
        if have_old:
            result.ran = True
            result.message = "operator failed; the previous bulletin stays"
            return result
        result.exit_code = 1
        result.message = "operator failed and there is no previous bulletin"
        return result

    selected = operator.select_rounds(all_rounds, now)
    dates_cache = {}

    def dates():
        if "d" not in dates_cache:
            try:
                dates_cache["d"] = dealers.fetch_iddaa_dates(client)
            except Exception as exc:  # noqa: BLE001
                report.warn("iddaa dateFilter failed: %s" % exc)
                dates_cache["d"] = {}
        return dates_cache["d"]

    # 2. Matches per round (cached for closed rounds) -------------------------
    entries = []  # dicts: rnd, matches, cached bulletin, open
    for rnd in selected:
        is_open = rnd.closes_at > now
        key, prog = _round_program(state, rnd.id)
        cached = (prog or {}).get("bulletin")
        matches = None
        if is_open or not cached:
            try:
                matches = operator.fetch_matches(client, rnd.id, report.warnings)
                if len(matches) != 15:
                    report.warn("round %d has %d matches, not 15" % (rnd.id, len(matches)))
                    matches = None
                else:
                    w = operator.check_close(rnd, matches)
                    if w:
                        report.warn(w)
            except Exception as exc:  # noqa: BLE001
                report.warn("matches for round %d failed: %s" % (rnd.id, exc))
        entries.append({"rnd": rnd, "matches": matches, "cached": cached,
                        "open": is_open, "key": key})

    # 3. Play percentages -----------------------------------------------------
    open_entries = [e for e in entries if e["open"] and e["matches"]]
    raw, ratio = {}, None
    if open_entries:
        raw = dealers.fetch_active(client, report.warnings)
        bil = raw.get(dealers.BILYONER)
        closes = {e["rnd"].close_local for e in open_entries}
        try:
            b = dealers.parse_bilyoner(bil, None, open_entries[0]["matches"]) if bil else None
        except Exception:  # noqa: BLE001 - readings_for_round reports the bad source below
            b = None
        if b and b.close_local in closes:
            ratio = dealers.fetch_bilyoner_ratio(client, bil, report.warnings)
    for e in open_entries:
        e["readings"] = dealers.readings_for_round(raw, ratio, e["matches"], e["rnd"].close_local,
                                                   report.warnings)
        names = ",".join("%s(%d)" % (r.source, len(r.pct))
                         for r in sorted(e["readings"], key=lambda x: x.source) if r.pct) or "none"
        report.info("round %d play percentages from: %s" % (e["rnd"].id, names))
        for r in e["readings"]:
            for note in r.notes[:5]:
                report.info("round %d %s" % (e["rnd"].id, note))
            if len(r.notes) > 5:
                report.info("round %d %s: ... and %d more" % (
                    e["rnd"].id, r.source, len(r.notes) - 5))

    # 4. Program numbers ------------------------------------------------------
    for e in entries:
        if e["matches"]:
            e["program_no"] = _resolve_program_no(
                e["rnd"], e["matches"], e.get("readings", []), state, report, dates)
        elif e["cached"]:
            e["program_no"] = e["cached"]["program_no"]
        else:
            e["program_no"] = None
        if e["program_no"] is None:
            report.warn("round %d skipped: program number unknown" % e["rnd"].id)

    # Two rounds must never share a program number: keep the earlier one.
    taken = {}
    for e in entries:
        no = e["program_no"]
        if no is None:
            continue
        if no in taken:
            report.warn("round %d dropped: program number %d is also used by round %d"
                        % (e["rnd"].id, no, taken[no]))
            e["program_no"] = None
        else:
            taken[no] = e["rnd"].id

    # 5. Odds (only when due) -------------------------------------------------
    live = [e for e in entries if e["open"] and e["matches"] and e["program_no"]]
    quota = float(env.get("ODDS_API_QUOTA") or 500)
    low = bool(state.get("odds_api_low"))
    missing_odds = any(
        not state["programs"].get(str(e["program_no"]), {}).get("odds") for e in live)
    if live and (force or missing_odds or schedule.odds_due(
            now, state.get("last_odds_try_at") or state.get("last_odds_at"), low)):
        matches_all, seen = [], set()
        for e in live:
            for m in e["matches"]:
                if m.ext_id not in seen:
                    seen.add(m.ext_id)
                    matches_all.append(m)
        found = odds.fill_probs(client, matches_all, odds.provider_list(env), teammap, report)
        report.info("odds found for %d of %d matches" % (len(found), len(matches_all)))
        if report.odds_api_remaining is not None:
            state["odds_api_low"] = report.odds_api_remaining < 0.10 * quota
        state["last_odds_try_at"] = iso_z(now)   # attempts drive the 3 h / 12 h cadence
        if found:
            state["last_odds_at"] = iso_z(now)
        for e in live:
            p = state_mod.program(state, e["program_no"])
            old = (p.get("odds") or {}).get("by_ext", {})
            by_ext = {}
            for m in e["matches"]:
                k = str(m.ext_id)
                if m.ext_id in found:
                    by_ext[k] = {"prob": found[m.ext_id][0], "src": "odds",
                                 "at": iso_z(now)}
                elif k in old and now - parse_z(old[k]["at"]) <= ODDS_KEEP:
                    by_ext[k] = old[k]  # keep a recent line the provider dropped
            p["odds"] = {"at": iso_z(now) if found else (p.get("odds") or {}).get("at"),
                         "by_ext": by_ext}

    # 6. Results, carryover chain, turnover ----------------------------------
    closed_rounds = [r for r in all_rounds if r.closes_at <= now][-RESULT_WINDOW:]
    results = state["results"]
    for r in closed_rounds:
        if str(r.id) in results:
            continue
        try:
            res = operator.fetch_result(client, r.id)
        except Exception as exc:  # noqa: BLE001
            report.warn("result for round %d failed: %s" % (r.id, exc))
            continue
        if res:
            results[str(r.id)] = {
                "tiers": {str(t): [c, p] for t, (c, p) in res.tiers.items()},
                "close": iso_z(r.closes_at)}
        elif now - r.closes_at > timedelta(days=RESULT_RETRY_DAYS):
            results[str(r.id)] = {"tiers": None}   # old and still empty: stop asking
    seq = []
    for r in closed_rounds:
        rec = results.get(str(r.id))
        tiers = ({int(t): (v[0], v[1]) for t, v in rec["tiers"].items()}
                 if rec and rec.get("tiers") else None)
        seq.append((r.id, tiers))
    chained = turnover.chain(seq)
    est = turnover.estimate_turnover(chained, [r.id for r in closed_rounds])
    last_closed = closed_rounds[-1].id if closed_rounds else None

    # 7. Build bulletins ------------------------------------------------------
    bulletins = []
    first_open_seen = False
    for e in entries:
        rnd, pno = e["rnd"], e["program_no"]
        if pno is None:
            continue
        prog = state_mod.program(state, pno)
        # carryover for this bulletin
        if rnd.id in chained:
            carry = chained[rnd.id]["carry_in"]
        elif e["open"] and not first_open_seen and last_closed in chained:
            carry = chained[last_closed]["carry_out"]
        else:
            carry = None
        if e["open"]:
            first_open_seen = True
        if carry is None:
            carry = prog.get("carryover")
        else:
            prog["carryover"] = carry
        if e["matches"]:
            # operator match ids in programme order, for the results step (results.py)
            prog["ext"] = [m.ext_id for m in e["matches"]]
            # percentages: new reading, else the stored ones
            pct_by_ext, stored = {}, (prog.get("pct") or {})
            readings = e.get("readings") or []
            fresh = dealers.combine(readings, e["matches"]) if e["open"] else {}
            old_vals = {k: (tuple(v[0]), v[1]) for k, v in stored.get("by_ext", {}).items()}
            for m in e["matches"]:
                k = str(m.ext_id)
                if m.ext_id in fresh:
                    pct_by_ext[m.ext_id] = fresh[m.ext_id]
                elif k in old_vals:
                    pct_by_ext[m.ext_id] = old_vals[k]
            new_store = {str(k): [list(v[0]), v[1]] for k, v in pct_by_ext.items()}
            if new_store != stored.get("by_ext"):
                pct_at = iso_z(now)
            else:
                pct_at = stored.get("at")
            prog["pct"] = {"at": pct_at, "by_ext": new_store}
            odds_rec = prog.get("odds") or {}
            odds_by_ext = {int(k): v for k, v in odds_rec.get("by_ext", {}).items()}
            opens = next((r.opens_local for r in readings if r.opens_local), None)
            b = build.build_bulletin(
                rnd, e["matches"], pno, teammap, pct_by_ext=pct_by_ext,
                pct_at=pct_at if pct_by_ext else None, odds_by_ext=odds_by_ext,
                odds_at=odds_rec.get("at"), turnover=est, carryover=carry,
                opens_at=opens)
            if not e["open"]:
                b["status"] = "closed"
            # keep opens_at from the earlier publish when no dealer shows it now
            if b["opens_at"] is None and prog.get("bulletin"):
                b["opens_at"] = prog["bulletin"].get("opens_at")
        elif e["cached"]:
            b = json.loads(json.dumps(e["cached"]))
        else:
            continue
        b["estimated_turnover_try"] = est if est is not None else b.get("estimated_turnover_try")
        if carry is not None:
            b["carryover_try"] = int(round(carry))
        prog.update({"round_id": rnd.id, "closes_at": b["closes_at"], "bulletin": b})
        bulletins.append(b)

    bulletins = build.finalize(bulletins, now)
    hint = schedule.interval_seconds(now, [parse_z(b["closes_at"]) for b in bulletins])
    doc = build.build_document(bulletins, now, hint)
    errs = validate.validate(doc)
    if errs:
        for line in errs[:20]:
            report.warn("invalid document: " + line)
        result.exit_code = 2
        result.message = "invalid document; the previous one stays"
        return result

    # 8. Write ---------------------------------------------------------------
    digest = build.content_hash(doc)
    last_deploy = state.get("last_deploy_at")
    heartbeat = (not last_deploy) or (now - parse_z(last_deploy) >= HEARTBEAT)
    # A manual run (--force) always publishes, so files put into the site by hand (v1/dealers/) go live at once.
    changed = force or digest != state.get("content_hash") or not have_old or heartbeat
    state["closes"] = [b["closes_at"] for b in bulletins]
    state["last_publish_at"] = iso_z(now)
    if changed:
        _write_site(out_dir, doc, now)
        state["content_hash"] = digest
        state["last_deploy_at"] = iso_z(now)
    if _write_archive(archive_dir, bulletins, state, now):
        changed = True
    state_mod.prune(state, now)
    result.changed, result.doc = changed, doc
    result.message = "published" if changed else "no change"
    return result


def _write_site(out_dir, doc, now):
    v1 = os.path.join(out_dir, "v1")
    os.makedirs(v1, exist_ok=True)
    text = build.dumps(doc)
    for path, data in ((os.path.join(v1, "bulten.json"), text),
                       (os.path.join(v1, "index.html"),
                        build.INDEX_HTML % (iso_z(now), "bulten.json")),
                       (os.path.join(out_dir, "index.html"),
                        build.INDEX_HTML % (iso_z(now), "v1/bulten.json"))):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)


def _write_archive(archive_dir, bulletins, state, now):
    """Closed bulletin + results (once known) -> data/archive/<program_no>.json."""
    if not archive_dir:
        return False
    wrote = False
    for b in bulletins:
        if b["status"] != "closed":
            continue
        prog = state["programs"].get(str(b["program_no"]), {})
        res = state["results"].get(str(prog.get("round_id")))
        if res and not res.get("tiers"):
            res = None
        rec = {"bulletin": b, "result": res}
        path = os.path.join(archive_dir, "%d.json" % b["program_no"])
        text = json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    continue
        except OSError:
            pass
        os.makedirs(archive_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        wrote = True
    return wrote
