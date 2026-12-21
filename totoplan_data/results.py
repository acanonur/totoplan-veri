"""results.json (schema v1): the pure rules. No files and no network here.

The operator decides every final sign. The live source gives running scores and
a provisional end. results_run.py fetches and writes; this module answers:
which programmes are kept, what has to be asked, how an answer is merged into
the previous entry, what the document looks like, and whether to publish it.
"""

import re
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Dict, List, Optional

from .sources import dealers
from .teammap import turkish_lower
from .timeutil import TRT, UTC, iso_z, parse_z

SCHEMA_VERSION = 1
MATCHES = 15
KEEP = timedelta(days=35)
MAX_PROGRAMS = 12
MAX_WINDOWS = 40

START_EARLY = timedelta(minutes=5)         # a match counts as started from kick-off - 5 min
OPERATOR_AFTER = timedelta(minutes=105)    # before that the operator cannot have a sign
CORRECTION = timedelta(hours=6)            # a provisional FT is checked until then
WINDOW_AFTER = timedelta(hours=3)          # live window and "should be running"
FINAL_WATCH = timedelta(hours=48)          # last looks after a programme is complete
HEARTBEAT = timedelta(minutes=30)          # generated_at is refreshed while matches run
SIGN_AFTER = timedelta(minutes=100)        # an earlier sign is not believed (unless drawn)
PLAYED_AFTER = timedelta(minutes=85)       # an earlier "finished" is not believed
NORMAL_END = timedelta(minutes=110)        # a score read before this may not be that of 90 minutes
RAN_LONG = timedelta(minutes=130)          # still LIVE then: extra time is likely
DATE_BEFORE = timedelta(days=1)            # an operator kick-off outside closes_at - this ..
DATE_AFTER = timedelta(days=60)            # .. closes_at + this is not believed

MAX_OPERATOR = 6   # requests per run
MAX_LIVE = 4

FACTS = ("status", "home_goals", "away_goals", "result", "official", "postponed", "drawn")
_OFF_TYPES = {"POSTPONED", "SUSPENDED", "CANCELLED", "CANCELED", "ABANDONED", "INTERRUPTED"}
_MINUTE = re.compile(r"^(\d+)")             # the leading minute: "90+" 90, "105+" 105
_EXTRA = re.compile(r"uzat|penalt|extra|\b(uz|uzs|pen|et|aet)\b")
# competition titles of the live source (turkish_lower) where a match can get extra time or penalties
_KNOCKOUT = re.compile(r"kupa|cup|copa|coupe|pokal|beker|trophy|shield|eleme|play[- ]?off|\bpo\b|"
                       r"baraj|final|uefa|şampiyonlar ligi|avrupa ligi|avrupa konferans")


@dataclass
class Program:
    program_no: int
    season: Optional[str]
    week: Optional[int]
    closes_at: str
    matches: List[dict]                      # 15 entries as in the file (the "old" ones)
    round_id: Optional[int] = None
    ext: list = field(default_factory=lambda: [None] * MATCHES)  # ids by position
    answer: Optional[dict] = None            # {no: OpMatch} when the operator answered
    listed: dict = field(default_factory=dict)  # {no: the bulletin's kick-off}


@dataclass
class Need:
    """A match the live source is asked about."""
    program_no: int
    no: int
    kickoff: object
    ext: Optional[int]
    home: str
    away: str


# --- which programmes --------------------------------------------------------

def fresh_match(no, home, away, kickoff):
    return {"no": no, "home": home, "away": away, "kickoff": kickoff, "status": "NS",
            "home_goals": None, "away_goals": None, "result": None, "official": False,
            "postponed": False, "drawn": False, "extra_time": False, "changed_at": None}


def clean_ids(ids):
    """15 ids by position; 0, a repeated or a missing id is None (unknown)."""
    if not isinstance(ids, list) or len(ids) != MATCHES:
        return [None] * MATCHES
    good = [x if isinstance(x, int) and not isinstance(x, bool) and x > 0 else None
            for x in ids]
    return [x if x is not None and good.count(x) == 1 else None for x in good]


def _int_or_none(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and x > 0 else None


def _name(*choices):
    for text in choices:
        if isinstance(text, str) and text.strip():
            return text.strip()[:40]
    raise ValueError("team without a name")


def _same_side(a, b):
    """Shared distinctive words of two team names (equal names count as one)."""
    if not (isinstance(a, str) and isinstance(b, str) and a.strip()):
        return 0
    # the dealers' rule for distinctive team words (sources/dealers.py)
    return (len(dealers._words(a) & dealers._words(b))
            or int(turkish_lower(a.strip()) == turkish_lower(b.strip())))


def teams_fit(home, away, other_home, other_away):
    """The two pairs can be the same match: a shared word on a side, and not swapped."""
    straight = _same_side(home, other_home) + _same_side(away, other_away)
    return straight > 0 and straight >= _same_side(home, other_away) + _same_side(away, other_home)


def _bulletin_matches(entry):
    """{no: bulletin match} when all 15 are there, else None."""
    bulletin = entry.get("bulletin")
    ms = bulletin.get("matches") if isinstance(bulletin, dict) else None
    if not isinstance(ms, list) or len(ms) != MATCHES:
        return None
    by_no = {m.get("no"): m for m in ms if isinstance(m, dict)}
    return by_no if set(by_no) == set(range(1, MATCHES + 1)) else None


def _from_state(program_no, entry, old, now):
    """A programme from the state (old: its previous file entry or None)."""
    by_no = _bulletin_matches(entry)
    if by_no is None:
        return None
    bulletin = entry["bulletin"]
    closes = parse_z(entry.get("closes_at") or bulletin.get("closes_at"))
    matches, listed = [], {}
    for no in range(1, MATCHES + 1):
        b = by_no[no]
        prev = old["matches"][no - 1] if old else None
        home = _name(b.get("home"), prev and prev["home"])
        away = _name(b.get("away"), prev and prev["away"])
        if prev and not teams_fit(home, away, prev["home"], prev["away"]):
            prev = None  # another match: nothing of the old entry applies
        listed[no] = parse_z(b["kickoff"])
        # While the programme is open the bulletin holds the operator's newest
        # kick-off; after the close the previous file does.
        kickoff = prev["kickoff"] if prev and closes <= now else iso_z(listed[no])
        m = dict(prev) if prev else fresh_match(no, None, None, kickoff)
        m.update(home=home, away=away, kickoff=kickoff)
        matches.append(m)
    return Program(program_no, bulletin.get("season"), bulletin.get("week"),
                   iso_z(closes), matches,
                   round_id=_int_or_none(entry.get("round_id") or (old or {}).get("round_id")),
                   ext=clean_ids(entry.get("ext")), listed=listed)


def _from_previous(old, entry):
    """A programme only the previous file holds completely."""
    return Program(old["program_no"], old.get("season"), old.get("week"), old["closes_at"],
                   [dict(m) for m in old["matches"]],
                   round_id=_int_or_none(entry.get("round_id") or old.get("round_id")),
                   ext=clean_ids(entry.get("ext")))


def kept_programs(state, previous, now, report):
    """Programmes of the next file, newest close first.

    previous: the old valid document or None.
    """
    stored = state.get("programs")
    stored = stored if isinstance(stored, dict) else {}
    old = {p["program_no"]: p for p in (previous or {}).get("programs", [])}
    out = {}
    for key, entry in stored.items():
        if not (str(key).isdigit() and int(key) > 0 and isinstance(entry, dict)):
            continue
        try:
            prog = _from_state(int(key), entry, old.get(int(key)), now)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            report.warn("programme %s in the state is unreadable: %s" % (key, exc))
            continue
        if prog:
            out[prog.program_no] = prog
    for no, p in old.items():
        if no not in out:
            entry = stored.get(str(no))
            out[no] = _from_previous(p, entry if isinstance(entry, dict) else {})
    keep = [p for p in out.values() if now - parse_z(p.closes_at) < KEEP]
    keep.sort(key=lambda p: (p.closes_at, p.program_no), reverse=True)
    return keep[:MAX_PROGRAMS]


# --- what to ask -------------------------------------------------------------

def is_final(matches):
    return all(m["official"] for m in matches)


def _kickoff(m):
    return parse_z(m["kickoff"])


def _started(m, now):
    return not m["official"] and _kickoff(m) - START_EARLY <= now


def _watched(prog, now):
    """Not final, or its last kick-off is less than 48 h ago."""
    return (not is_final(prog.matches)
            or now - max(_kickoff(m) for m in prog.matches) < FINAL_WATCH)


def _last_look_due(prog, now, force):
    """A complete programme: one more look in the first quarter of even UTC hours."""
    changed = [parse_z(m["changed_at"]) for m in prog.matches if m["changed_at"]]
    if not changed or now - max(changed) >= FINAL_WATCH:
        return False
    return force or (now.hour % 2 == 0 and now.minute < 15)


def _overdue(prog, now):
    """A sign is missing 105 min after the kick-off: the bulletin's one or a newer, earlier one.

    A far new date (postponed match) does not stop the asking.
    """
    return any(not m["official"]
               and now - min(_kickoff(m), prog.listed.get(m["no"], _kickoff(m))) > OPERATOR_AFTER
               for m in prog.matches)


def operator_needs(programs, now, force=False):
    """The programmes whose round is asked, most urgent first (at most 6)."""
    wanted = []
    for p in programs:
        if not p.round_id or not _watched(p, now):
            continue
        if is_final(p.matches):
            need = _last_look_due(p, now, force)
        else:
            need = force or _overdue(p, now) or not any(p.ext)
        if need:
            wanted.append(p)
    # stable sort: newest close first within each group
    wanted.sort(key=lambda p: not _overdue(p, now))
    return wanted[:MAX_OPERATOR]


def _sane_date(op, closes):
    try:
        return closes - DATE_BEFORE <= op.kickoff_local.astimezone(UTC) <= closes + DATE_AFTER
    except (AttributeError, ValueError, OverflowError):
        return False


def _checked(op, ours, closes, now, report, where):
    """The operator's match without a date or a sign that cannot be right."""
    if not _sane_date(op, closes):
        report.warn("%s: the operator gives no usable date; the stored one stays" % where)
        op = replace(op, kickoff_local=None)
    sign = op.result
    if isinstance(sign, str) and sign.strip() in ("1", "0", "2"):
        op = replace(op, result=int(sign))
    elif sign is not None and _op_sign(op) is None:
        report.warn("%s: unexpected sign %r from the operator" % (where, sign))
        op = replace(op, result=None)
    kickoff = op.kickoff if op.kickoff_local else _kickoff(ours)
    if _op_sign(op) is not None and not op.drawn and now - kickoff < SIGN_AFTER:
        report.warn("%s: the operator's sign comes too early; not used" % where)
        op = replace(op, result=None)
    return op


def apply_operator(prog, matches, now, report):
    """Keep the operator's answer (15 OpMatch).

    A match is found by its stored id, wherever it stands; otherwise by its
    position, if the teams fit. Two or more that do not fit reject the answer
    (ValueError). Its ids replace the stored ones where known.
    """
    ids = clean_ids([m.ext_id for m in matches])
    by_ext = {x: m for x, m in zip(ids, matches) if x}
    found, misfits = {}, []
    for i, ours in enumerate(prog.matches):
        op = by_ext.get(prog.ext[i]) if prog.ext[i] else None
        if op is None:
            op = matches[i]
            if ((ids[i] and ids[i] in prog.ext and ids[i] != prog.ext[i])
                    or not teams_fit(ours["home"], ours["away"], op.home, op.away)):
                misfits.append(ours["no"])
                continue
        found[ours["no"]] = op
    if len(misfits) > 1:
        raise ValueError("%d matches of the answer do not fit the programme" % len(misfits))
    for no in misfits:
        report.warn("programme %d match %d: the operator's match does not fit; not used"
                    % (prog.program_no, no))
    closes = parse_z(prog.closes_at)
    prog.answer = {
        ours["no"]: _checked(found[ours["no"]], ours, closes, now, report,
                             "programme %d match %d" % (prog.program_no, ours["no"]))
        for ours in prog.matches if ours["no"] in found}
    new = clean_ids([found[m["no"]].ext_id if m["no"] in found else None for m in prog.matches])
    prog.ext = clean_ids([n or o for n, o in zip(new, prog.ext)])


def _op_sign(op):
    """The operator's sign 1/0/2 or None. 0 is a draw, so never test for truth."""
    sign = op.result if op is not None else None
    ok = isinstance(sign, int) and not isinstance(sign, bool) and sign in (0, 1, 2)
    return sign if ok else None


def targets(programs, now):
    """(needs-shaped record, live source needed) for every match not yet official."""
    out = []
    for p in programs:
        for i, m in enumerate(p.matches):
            op = (p.answer or {}).get(m["no"])
            if m["official"] or _op_sign(op) is not None:
                continue
            kickoff = op.kickoff if op and op.kickoff_local else _kickoff(m)
            out.append((Need(p.program_no, m["no"], kickoff, p.ext[i], m["home"], m["away"]),
                        m["status"]))
    return out


def live_needs(programs, now, force=False):
    """Matches to look up in the live source, the latest kick-off first."""
    out = []
    for need, status in targets(programs, now):
        if need.kickoff - START_EARLY > now:
            continue
        if force or status != "FT" or now - need.kickoff < CORRECTION:
            out.append(need)
    out.sort(key=lambda n: n.kickoff, reverse=True)
    return out


def turkish_day(kickoff, plus=0):
    return (kickoff.astimezone(TRT).date() + timedelta(days=plus)).isoformat()


# --- joining -----------------------------------------------------------------

def _shared_words(need, live):
    """Shared words of home and away; 0 unless both sides share one."""
    home, away = _same_side(need.home, live.home), _same_side(need.away, live.away)
    return home + away if home and away else 0


def _same_match(a, b):
    return a.kickoff == b.kickoff and bool(_same_side(a.home, b.home)
                                           and _same_side(a.away, b.away))


def join_live(needs, events, report=None):
    """{(program_no, no): LiveMatch}. events: {sbsEventId: LiveMatch}.

    By id, if the teams fit. Without an id by equal kick-off and a shared team
    word on both sides, only when both the match and the event have no equally
    good other partner (the same match in another programme is no rival).
    """
    out, used = {}, set()
    for n in needs:
        live = events.get(n.ext) if n.ext else None
        if live is None:
            continue
        if not teams_fit(n.home, n.away, live.home, live.away):
            if report:
                report.warn("programme %d match %d: the live entry is %s - %s; not used"
                            % (n.program_no, n.no, live.home, live.away))
            continue
        out[(n.program_no, n.no)] = live
        used.add(n.ext)
        if report and live.kickoff and live.kickoff != n.kickoff:
            report.info("programme %d match %d: live kick-off %s, expected %s"
                        % (n.program_no, n.no, iso_z(live.kickoff), iso_z(n.kickoff)))
    loose = [n for n in needs if not n.ext]
    for n in loose:
        scores = sorted(((_shared_words(n, e), ext) for ext, e in events.items()
                         if ext not in used and e.kickoff == n.kickoff), reverse=True)
        if not scores or scores[0][0] == 0:
            continue
        best, ext = scores[0]
        if len(scores) > 1 and scores[1][0] == best:
            continue
        if any(o is not n and o.kickoff == n.kickoff and _shared_words(o, events[ext]) >= best
               and not (o.program_no != n.program_no and _same_match(o, n)) for o in loose):
            continue
        out[(n.program_no, n.no)] = events[ext]
    return out


# --- merging -----------------------------------------------------------------

def _sign(home, away):
    return "1" if home > away else "2" if away > home else "0"


def _both(home, away):
    return (home, away) if home is not None and away is not None else (None, None)


def names_extra_time(display):
    """A leading minute above 90 (also "105+"), or a text naming extra time or penalties."""
    text = turkish_lower(display or "").strip()
    minute = _MINUTE.match(text)
    if minute and int(minute.group(1)) > 90:
        return True
    return bool(_EXTRA.search(text))


def may_have_extra_time(competition):
    """A cup, knock-out or play-off title, or none: the source also says PLAYED/MS
    after extra time and penalties, with that score."""
    title = turkish_lower(competition or "").strip()
    return not title or bool(_KNOCKOUT.search(title))


def _set(m, status, goals=(None, None), result=None, postponed=False, extra_time=False,
         official=False, drawn=False):
    m.update(status=status, home_goals=goals[0], away_goals=goals[1], result=result,
             postponed=postponed, extra_time=extra_time, official=official, drawn=drawn)


def _regular_score(m, seen):
    """The score to keep when extra time shows. A decisive score that may have been
    read before the end of the 90 minutes (seen: when the old file was written)
    is not theirs: unknown."""
    home, away = m["home_goals"], m["away_goals"]
    if (not m["extra_time"] and home != away and seen is not None
            and seen - _kickoff(m) < NORMAL_END):
        return (None, None)
    return (home, away)


def _apply_live(m, live, now, report, where, seen):
    score = _both(live.home_goals, live.away_goals)
    if live.type == "PLAYING":
        if m["extra_time"] or names_extra_time(live.display):
            _set(m, "LIVE", _regular_score(m, seen), extra_time=True)
        else:
            _set(m, "LIVE", score)
    elif live.type == "PLAYED":
        if now - _kickoff(m) < PLAYED_AFTER:
            report.warn("%s: 'finished' comes too early; not used" % where)
            return
        final = live.display == "MS" and score[0] is not None and not m["extra_time"]
        # still LIVE in a file written long after the kick-off: extra time is likely
        ran_long = (m["status"] == "LIVE" and seen is not None
                    and seen - _kickoff(m) >= RAN_LONG)
        if final and not (ran_long or may_have_extra_time(live.competition)):
            _set(m, "FT", score, result=_sign(*score))
            return
        if score[0] is None:
            report.warn("%s: finished without a score; the operator decides" % where)
        elif final:
            report.info("%s: finished, maybe after extra time; the operator decides" % where)
        else:
            report.info("%s: finished as '%s'; the operator decides" % (where, live.display))
        if m["status"] != "FT":
            if m["extra_time"] or names_extra_time(live.display):
                _set(m, "LIVE", _regular_score(m, seen), extra_time=True)
            else:
                _set(m, "LIVE", (m["home_goals"], m["away_goals"]))
    elif live.type in _OFF_TYPES:
        _set(m, "NS", postponed=True)
    elif live.type == "FIXTURE":
        if m["status"] != "FT":
            _set(m, "NS")
    else:
        report.warn("%s: unknown live status '%s'" % (where, live.type))


def merge_match(old, op, live, now, report, where="match", seen=None):
    """The new entry from the old one, the operator's match and the live one.

    seen: generated_at of the previous file, else None.
    """
    m = dict(old)
    if op is not None and op.kickoff_local is not None:
        m["kickoff"] = iso_z(op.kickoff)
    sign = _op_sign(op)
    if sign is not None:
        result = str(sign)
        goals = (None, None) if op.drawn else _both(op.home_goals, op.away_goals)
        if old["status"] == "FT" and not old["official"] and old["result"] != result:
            report.warn("%s: the operator says %s, the provisional sign was %s"
                        % (where, result, old["result"]))
        if goals[0] is None and not op.drawn:
            report.warn("%s: the operator gives a sign without a score" % where)
        _set(m, "FT", goals, result=result, official=True, drawn=op.drawn)
    elif old["official"]:
        if op is not None:
            report.warn("%s: the operator no longer gives a sign; the old one stays" % where)
    elif live is not None:
        _apply_live(m, live, now, report, where, seen)
    if any(m[k] != old[k] for k in FACTS):
        m["changed_at"] = iso_z(now)
    return m


def merge_program(prog, live, now, report, seen=None):
    """The file entry of a programme. live: the result of join_live."""
    matches = [merge_match(old, (prog.answer or {}).get(old["no"]),
                           live.get((prog.program_no, old["no"])), now, report,
                           "programme %d match %d" % (prog.program_no, old["no"]), seen)
               for old in prog.matches]
    return program_entry(prog, matches, now)


def program_entry(prog, matches, now):
    entry = {"program_no": prog.program_no, "season": prog.season, "week": prog.week,
             "closes_at": prog.closes_at, "state": program_state(matches, now),
             "matches": matches}
    if prog.round_id:  # so that this file alone is enough to ask the operator
        entry["round_id"] = prog.round_id
    return entry


def program_state(matches, now):
    if is_final(matches):
        return "final"
    if all(m["status"] == "NS" for m in matches) and min(map(_kickoff, matches)) > now:
        return "upcoming"
    return "running"


# --- the document ------------------------------------------------------------

def live_windows(programs, now):
    """Merged [kick-off - 5 min, kick-off + 3 h] of every match still to be played."""
    spans = sorted((_kickoff(m) - START_EARLY, _kickoff(m) + WINDOW_AFTER)
                   for p in programs if p["state"] != "final" for m in p["matches"]
                   if m["status"] != "FT" and not m["postponed"])
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [{"from": iso_z(a), "to": iso_z(b)} for a, b in merged if b > now][:MAX_WINDOWS]


def build_document(programs, now):
    return {"schema_version": SCHEMA_VERSION, "generated_at": iso_z(now),
            "live_windows": live_windows(programs, now), "programs": programs}


def running_now(doc, now):
    """A match that has kicked off less than 3 h ago and is not finished."""
    return any(m["status"] != "FT" and not m["postponed"]
               and timedelta(0) <= now - _kickoff(m) < WINDOW_AFTER
               for p in doc["programs"] for m in p["matches"])


def should_publish(doc, old, now, force=False, fresh=True):
    """old: the previous valid document or None.

    fresh: False when the live source was needed and gave nothing; then there
    is no heartbeat, so that old scores do not look fresh.
    """
    if old is None or force:
        return True

    def content(d):
        return {k: v for k, v in d.items() if k != "generated_at"}

    if content(doc) != content(old):
        return True
    return (fresh and running_now(doc, now)
            and now - parse_z(old["generated_at"]) >= HEARTBEAT)
