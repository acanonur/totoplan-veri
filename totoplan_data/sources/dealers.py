"""Play percentages ("what the public plays") from the dealers and iddaa.

Each source shows its own players' shares. We normalise each to 100 and take
the volume-weighted mean over the sources that answer (VOLUME_WEIGHTS,
renormalised over the sources present). Per-source numbers are never
published; only the count of sources is.

Every parser returns a Reading or None:
  Reading.close_local   closing time of the programme the source shows
  Reading.program_no    the source's continuous number (gameCycleNo), if any
  Reading.pct           {external match id: (p1, p0, p2)} as given
  Reading.notes         short notes on events that could not be joined
Events join by id when the dealer gives one; early in the week the ids are
0/null, then programme order + equal kick-off + a shared team word is used.
All sources show the *active* programme only, so a Reading is applied to a
round only when the close time is equal.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional, Tuple

from ..timeutil import from_epoch_ms, parse_local, TRT

IDDAA = "iddaa"
NESINE = "nesine"
BILYONER = "bilyoner"
MISLI = "misli"

# Weights for combine(): an estimate of each source's share of play. No source
# publishes play counts (only percentages), so these are fixed and approximate,
# NOT measured counts. They rest on public, all-games (not Spor Toto alone) figures:
#  - Rekabet Kurumu decision 24-11/194-78 (29.02.2024): Nesine (D Elektronik)
#    holds a dominant position in fixed-odds betting through virtual dealers.
#  - Similarweb 2023 (via Chambers): nesine.com 40th most visited site in
#    Türkiye, bilyoner.com 316th.
#  - Fast Company Türkiye 2023, most valuable internet companies: Nesine 1st,
#    Bilyoner 6th, Misli 10th.
#  - Sayıştay 2024 audit of Spor Toto Teşkilat Başkanlığı: about 86 % of turnover
#    via the 6 virtual dealers, about 14 % via 6,459 physical dealers; iddaa.com
#    is the platform of that physical network (Rekabet decision 21-55/781-387).
# The weights sum to 1 and cover every source that is read for play percentages.
VOLUME_WEIGHTS = {NESINE: 0.55, BILYONER: 0.20, IDDAA: 0.15, MISLI: 0.10}
# A source id missing from the table gets the smallest weight: an unknown source
# is more likely small than large, and it must never crash or dominate.
DEFAULT_WEIGHT = min(VOLUME_WEIGHTS.values())

URL_IDDAA = "https://sportotov2.iddaa.com/SporToto"
URL_IDDAA_DATES = "https://sportotov2.iddaa.com/SporToto/dateFilter"
URL_NESINE = "https://st.nesine.com/v2/Program"
URL_BILYONER_ACTIVE = "https://apingw.bilyoner.com/sto/programs/active"
URL_BILYONER_RATIO = "https://apingw.bilyoner.com/sto/playratio?gcNo=%d"
URL_MISLI = "https://apivx.misli.com/api/web/v1/sportoto/active"


@dataclass
class Reading:
    source: str
    close_local: object
    program_no: Optional[int]
    pct: Dict[int, Tuple[float, float, float]] = field(default_factory=dict)
    opens_local: object = None
    notes: list = field(default_factory=list)


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def normalise_triple(t, lo=90.0, hi=110.0):
    """Scale a (p1,p0,p2) triple to sum 100. None when it is not usable."""
    vals = [_num(v) for v in t]
    if any(v is None or v < 0 or v > 100 for v in vals):
        return None
    s = sum(vals)
    if not (lo <= s <= hi):
        return None
    return tuple(v * 100.0 / s for v in vals)


_GENERIC = {"fc", "sk", "cf", "afc", "fk", "club", "united", "city", "town",
            "utd", "spor", "sportif"}
_TR = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                     "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})


def _words(text):
    """Distinctive lower-case ASCII words of a team text (no generic club words)."""
    if not isinstance(text, str):
        return set()
    t = unicodedata.normalize("NFKD", text.translate(_TR)).casefold()
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w for w in re.split(r"[^a-z0-9]+", t) if len(w) >= 3 and w not in _GENERIC}


def _score(names, m):
    """How many distinctive words the dealer's names share with an operator match."""
    return len(_words(names) & (_words(m.home) | _words(m.away)))


def _is_id(x):
    return isinstance(x, int) and not isinstance(x, bool) and x != 0


def _order_match(source, n, kickoff, names, by_no, matches, notes):
    """Operator match for an id-less event by programme order, or None (with a note).

    The kick-off must be equal. When names are given, the order's match must
    share a word and share more words than every other match with the same
    kick-off, so two swapped matches are caught even if they share a word.
    """
    m = by_no.get(n)
    if m is None:
        notes.append("%s event %s: no such match" % (source, n))
        return None
    if kickoff is None or kickoff != m.kickoff_local:
        notes.append("%s event %s: kick-off differs" % (source, n))
        return None
    if isinstance(names, str) and names.strip():
        top = _score(names, m)
        rivals = [_score(names, o) for o in matches
                  if o is not m and o.kickoff_local == m.kickoff_local]
        if top == 0 or any(r >= top for r in rivals):
            notes.append("%s event %s: teams differ" % (source, n))
            return None
    return m


def join_events(source, events, matches, notes):
    """Join dealer events to operator matches. Returns {ext_id: values}.

    events: (n, ext, kickoff, names, values) with n the programme order.
    A non-zero id that the round knows wins (first pass). A non-zero unknown
    id is rejected. Events without an id join by programme order (second
    pass), never onto a match that an id has already claimed.
    """
    by_id = {m.ext_id: m for m in matches}
    by_no = {m.no: m for m in matches}
    out, by_order = {}, []
    for n, ext, kickoff, names, values in events:
        if _is_id(ext):
            m = by_id.get(ext)
            if m is None:
                notes.append("%s event %s: unknown id" % (source, n))
            else:
                out[m.ext_id] = values
        else:
            by_order.append((n, kickoff, names, values))
    claimed = set(out)
    for n, kickoff, names, values in by_order:
        m = _order_match(source, n, kickoff, names, by_no, matches, notes)
        if m is None:
            continue
        if m.ext_id in claimed:
            notes.append("%s event %s: match already joined" % (source, n))
            continue
        claimed.add(m.ext_id)
        out[m.ext_id] = values
    return out


def _safe_local(text):
    try:
        return parse_local(text)
    except (TypeError, ValueError, AttributeError):
        return None


def _safe_ms(ms):
    """Kick-off from epoch milliseconds (Turkey time), or None when unusable."""
    v = _num(ms)
    if v is None or v <= 0:
        return None
    try:
        return from_epoch_ms(v).astimezone(TRT)
    except (OverflowError, OSError, ValueError, TypeError):
        return None


def parse_iddaa(payload, matches):
    """iddaa: events carry no ids, so join by eventNo + kick-off + team words."""
    d = (payload or {}).get("data") if isinstance(payload, dict) else None
    if not isinstance(d, dict):
        return None
    r = Reading(IDDAA, parse_local(d.get("payinEndDate")), d.get("gameCycleNo"),
                opens_local=parse_local(d.get("payinBeginDate")))
    events = [(e.get("eventNo"), None, _safe_local(e.get("eventDate")), e.get("eventName"),
               (e.get("homePercentage"), e.get("drawPercentage"), e.get("awayPercentage")))
              for e in d.get("events") or []]
    r.pct.update(join_events(IDDAA, events, matches, r.notes))
    return r


def _nesine_kickoff(e):
    k = _safe_ms(e.get("eventDateEpoch"))
    if k is not None:
        return k
    try:
        day = datetime.strptime(e.get("eventDate") or "", "%d.%m.%Y")
        hh, mm = (e.get("eventTime") or "").split(":")
        return day.replace(hour=int(hh), minute=int(mm), tzinfo=TRT)
    except (TypeError, ValueError, AttributeError):
        return None


def _nesine_names(e):
    parts = [x for x in (e.get("homeTeam"), e.get("awayTeam")) if isinstance(x, str) and x]
    return " ".join(parts) or e.get("name")


def parse_nesine(payload, matches):
    d = (payload or {}).get("d") if isinstance(payload, dict) else None
    if not isinstance(d, dict):
        return None
    r = Reading(NESINE, parse_local(d.get("programStartDate")), d.get("pNo"),
                opens_local=parse_local(d.get("gamesStartDate")))
    events = [(e.get("matchNo"), e.get("bahiskod"), _nesine_kickoff(e), _nesine_names(e),
               (e.get("percentage1"), e.get("percentage0"), e.get("percentage2")))
              for e in d.get("matches") or []]
    r.pct.update(join_events(NESINE, events, matches, r.notes))
    return r


def bilyoner_gc_no(active):
    g = (active or {}).get("gameCycleEntityModel") if isinstance(active, dict) else None
    return g.get("gcNo") if isinstance(g, dict) else None


def parse_bilyoner(active, ratio, matches):
    g = (active or {}).get("gameCycleEntityModel") if isinstance(active, dict) else None
    if not isinstance(g, dict):
        return None
    r = Reading(BILYONER, parse_local(g.get("payinEndDate")), g.get("gcNo"),
                opens_local=parse_local(g.get("payinBeginDate")))
    if not isinstance(ratio, dict):
        return r
    info = {v.get("eventNo"): (v.get("eventId"), _safe_local(v.get("eventDate")),
                               v.get("eventDescription"))
            for v in g.get("eventVOs") or []}
    events = []
    for e in ratio.get("playRatioList") or []:
        n = e.get("eventNo")
        ext, kick, names = info.get(n, (None, None, None))
        events.append((n, ext, kick, names, (e.get("count_1"), e.get("count_0"), e.get("count_2"))))
    r.pct.update(join_events(BILYONER, events, matches, r.notes))
    return r


def parse_misli(payload, matches):
    d = (payload or {}).get("data") if isinstance(payload, dict) else None
    if not isinstance(d, dict) or not isinstance(d.get("draw"), dict):
        return None
    draw = d["draw"]
    end = draw.get("endDate")
    r = Reading(MISLI, from_epoch_ms(end).astimezone(TRT) if end else None,
                draw.get("drawNumber"))
    pr = d.get("playRatio")
    if not isinstance(pr, dict):  # only sometimes present
        return r
    dn, pn = draw.get("drawNumber"), pr.get("drawNumber")
    if pn is not None and dn is not None and pn != dn:
        r.notes.append("misli play ratio is for draw %s" % pn)
        return r
    info = {e.get("no"): (e.get("sgId"), _safe_ms(e.get("date")), e.get("name"))
            for e in draw.get("events") or []}
    events = []
    for e in pr.get("events") or []:
        n = e.get("no")
        ext, kick, names = info.get(n, (None, None, None))
        sel = {s.get("name"): s.get("ratio") for s in e.get("selections") or []}
        events.append((n, ext, kick, names, (sel.get("1"), sel.get("0"), sel.get("2"))))
    r.pct.update(join_events(MISLI, events, matches, r.notes))
    return r


def combine(readings, matches):
    """Volume-weighted mean of the normalised triples per match.

    Each source with a valid triple for the match is weighted by VOLUME_WEIGHTS
    (unknown ids get DEFAULT_WEIGHT) and the sum is divided by the sum of the
    weights present, so a missing source does not pull the result.
    Returns {ext_id: (pct triple rounded to 1 decimal, number of sources)}.
    """
    out = {}
    for m in matches:
        triples = []
        for r in readings:
            t = r.pct.get(m.ext_id)
            n = normalise_triple(t) if t is not None else None
            if n is not None:
                triples.append((VOLUME_WEIGHTS.get(r.source, DEFAULT_WEIGHT), n))
        if not triples:
            continue
        wsum = sum(w for w, _ in triples)
        mean = [sum(w * t[i] for w, t in triples) / wsum for i in range(3)]
        s = sum(mean)
        mean = [round(v * 100.0 / s, 1) for v in mean]
        out[m.ext_id] = (tuple(mean), len(triples))
    return out


def fetch_active(client, warnings):
    """Fetch every source once. Returns raw payloads {source: payload or None}.

    A failing source is a warning, never an error.
    """
    raw = {}
    for name, url in ((IDDAA, URL_IDDAA), (NESINE, URL_NESINE),
                      (BILYONER, URL_BILYONER_ACTIVE), (MISLI, URL_MISLI)):
        try:
            raw[name] = client.get_json(url)
        except Exception as exc:  # noqa: BLE001 - any failure is only a warning
            warnings.append("source %s failed: %s" % (name, exc))
            raw[name] = None
    return raw


def fetch_bilyoner_ratio(client, active, warnings):
    gc = bilyoner_gc_no(active)
    if not gc:
        return None
    try:
        return client.get_json(URL_BILYONER_RATIO % gc)
    except Exception as exc:  # noqa: BLE001
        warnings.append("source bilyoner playratio failed: %s" % exc)
        return None


def readings_for_round(raw, bilyoner_ratio, matches, close_local, warnings=None):
    """Parse the raw payloads for one round; keep only readings of that round.

    A source that cannot be parsed is a warning, never an error.
    """
    jobs = ((IDDAA, lambda: parse_iddaa(raw.get(IDDAA), matches)),
            (NESINE, lambda: parse_nesine(raw.get(NESINE), matches)),
            (BILYONER, lambda: parse_bilyoner(raw.get(BILYONER), bilyoner_ratio, matches)),
            (MISLI, lambda: parse_misli(raw.get(MISLI), matches)))
    parsed = []
    for name, job in jobs:
        try:
            parsed.append(job())
        except Exception as exc:  # noqa: BLE001 - a bad source is only a warning
            if warnings is not None:
                warnings.append("source %s parse failed: %s" % (name, exc))
    return [r for r in parsed if r is not None and r.close_local == close_local]


def fetch_iddaa_dates(client):
    """{payinEndDate local datetime: gameCycleNo}; the number-mapping fallback."""
    d = client.get_json(URL_IDDAA_DATES)
    out = {}
    for item in (d or {}).get("data") or []:
        try:
            out[parse_local(item["payinEndDate"])] = int(item["gameCycleNo"])
        except (KeyError, TypeError, ValueError):
            continue
    return out
