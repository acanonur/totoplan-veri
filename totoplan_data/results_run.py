"""One results step: read state and the old file, ask what is due, write.

run_results() never prints and only uses the client it is given. It never
writes the state, and in the site only v1/results.json.
"""

import json
import os
from dataclasses import dataclass, field

from . import build, results, results_validate, state as state_mod
from .report import Report
from .sources import livescore, operator
from .timeutil import parse_z


@dataclass
class ResultsRun:
    changed: bool = False
    exit_code: int = 0
    message: str = ""
    doc: dict = None
    report: Report = field(default_factory=Report)


def load_state(path, report):
    """The state, read only. Unreadable counts as empty."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not (isinstance(d, dict) and d.get("version") == state_mod.VERSION):
            raise ValueError("unknown layout")
    except (OSError, ValueError) as exc:
        report.warn("state is unreadable, only the previous results are kept: %s" % exc)
        return state_mod.empty()
    return d


def load_previous(path, report):
    """The old document when it is valid, else None."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        errs = results_validate.validate(doc)
    except (OSError, ValueError, RecursionError) as exc:
        errs = [str(exc)]
    if errs:
        report.warn("old results.json is not usable: " + errs[0])
        return None
    return doc


def ask_operator(client, programs, now, force, report):
    for p in results.operator_needs(programs, now, force):
        try:
            matches = operator.fetch_matches(client, p.round_id, report.warnings, lenient=True)
            if len(matches) != results.MATCHES:
                raise operator.OperatorError("%d matches, not 15" % len(matches))
            results.apply_operator(p, matches, now, report)
            report.info("programme %d: operator round %d read" % (p.program_no, p.round_id))
        except Exception as exc:  # noqa: BLE001 - the old values stay
            report.warn("operator failed for programme %d: %s" % (p.program_no, exc))


def ask_live(client, programs, now, force, max_live, report):
    """({(program_no, no): LiveMatch}, fresh): the kick-off days first, then the days after.

    fresh is False when something had to be asked and no request succeeded.
    """
    needs = results.live_needs(programs, now, force)
    events, asked = {}, {}  # asked: day -> answered

    def ask(day):
        if day in asked or len(asked) >= max_live:
            return
        try:
            found = livescore.fetch_day(client, day)
        except Exception as exc:  # noqa: BLE001 - the old values stay
            report.warn("live source failed for %s: %s" % (day, exc))
            asked[day] = False
            return
        asked[day] = True
        report.info("live source read for %s: %d matches" % (day, len(found)))
        for ext, match in found.items():
            # a match listed on two days: the entry that is further along wins
            if ext not in events or _rank(match) > _rank(events[ext]):
                events[ext] = match

    for n in needs:
        ask(results.turkish_day(n.kickoff))
    missing = [n for n in needs
               if (n.program_no, n.no) not in results.join_live(needs, events)]
    for n in missing:
        if asked.get(results.turkish_day(n.kickoff)):
            ask(results.turkish_day(n.kickoff, plus=1))
    joined = results.join_live([n for n, _ in results.targets(programs, now)], events, report)
    for n in needs:
        if asked.get(results.turkish_day(n.kickoff)) and (n.program_no, n.no) not in joined:
            report.info("programme %d match %d: no live data" % (n.program_no, n.no))
    return joined, not needs or any(asked.values())


def _rank(match):
    return {"FIXTURE": 0, "PLAYING": 2, "PLAYED": 3}.get(match.type, 1)


def write_atomic(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def run_results(*, client, now, state_path, out_dir, force=False,
                max_live=results.MAX_LIVE, report=None):
    report = report or Report()
    res = ResultsRun(report=report)
    path = os.path.join(out_dir, "v1", "results.json")
    old = load_previous(path, report)
    programs = results.kept_programs(load_state(state_path, report), old, now, report)

    ask_operator(client, programs, now, force, report)
    live, fresh = ask_live(client, programs, now, force, min(max_live, results.MAX_LIVE), report)

    seen = parse_z(old["generated_at"]) if old else None
    entries = []
    for p in programs:
        try:
            entries.append(results.merge_program(p, live, now, report, seen))
        except Exception as exc:  # noqa: BLE001 - one bad programme keeps its old values
            report.warn("programme %d is kept as it was: %s" % (p.program_no, exc))
            entries.append(results.program_entry(p, p.matches, now))
    doc = results.build_document(entries, now)
    errs = results_validate.validate(doc)
    if errs:
        for line in errs[:20]:
            report.warn("invalid document: " + line)
        res.exit_code = 2
        res.message = "invalid document; the previous one stays"
        return res
    res.doc = doc
    res.changed = results.should_publish(doc, old, now, force, fresh)
    if res.changed:
        write_atomic(path, build.dumps(doc))
    res.message = "published" if res.changed else "no change"
    return res
