"""Play percentages ("what the public plays") from the dealers and iddaa.

Each source shows its own players' shares. We normalise each to 100 and take
the mean over the sources that answer. Per-source numbers are never
published; only the count of sources is.

Every parser returns a Reading or None:
  Reading.close_local   closing time of the programme the source shows
  Reading.program_no    the source's continuous number (gameCycleNo), if any
  Reading.pct           {external match id: (p1, p0, p2)} as given
All sources show the *active* programme only, so a Reading is applied to a
round only when the close time is equal.
"""

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from ..timeutil import from_epoch_ms, parse_local, TRT

IDDAA = "iddaa"
NESINE = "nesine"
BILYONER = "bilyoner"
MISLI = "misli"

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


def _by_no(matches):
    return {m.no: m for m in matches}


def parse_iddaa(payload, matches):
    """iddaa: events carry no ids, so join by eventNo = programme order."""
    d = (payload or {}).get("data") if isinstance(payload, dict) else None
    if not isinstance(d, dict):
        return None
    r = Reading(IDDAA, parse_local(d.get("payinEndDate")), d.get("gameCycleNo"),
                opens_local=parse_local(d.get("payinBeginDate")))
    byno = _by_no(matches)
    for e in d.get("events") or []:
        m = byno.get(e.get("eventNo"))
        if m is None:
            continue
        # Safety: the kick-off must agree, or the order assumption is wrong.
        if e.get("eventDate") and parse_local(e["eventDate"]) != m.kickoff_local:
            r.notes.append("iddaa event %s kick-off differs" % e.get("eventNo"))
            continue
        t = (e.get("homePercentage"), e.get("drawPercentage"), e.get("awayPercentage"))
        r.pct[m.ext_id] = t
    return r


def parse_nesine(payload, matches):
    d = (payload or {}).get("d") if isinstance(payload, dict) else None
    if not isinstance(d, dict):
        return None
    r = Reading(NESINE, parse_local(d.get("programStartDate")), d.get("pNo"),
                opens_local=parse_local(d.get("gamesStartDate")))
    known = {m.ext_id for m in matches}
    for e in d.get("matches") or []:
        ext = e.get("bahiskod")
        if ext in known:
            r.pct[ext] = (e.get("percentage1"), e.get("percentage0"), e.get("percentage2"))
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
    known = {m.ext_id for m in matches}
    ext_by_no = {v.get("eventNo"): v.get("eventId") for v in g.get("eventVOs") or []}
    for e in ratio.get("playRatioList") or []:
        ext = ext_by_no.get(e.get("eventNo"))
        if ext in known:
            r.pct[ext] = (e.get("count_1"), e.get("count_0"), e.get("count_2"))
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
    known = {m.ext_id for m in matches}
    sg_by_no = {e.get("no"): e.get("sgId") for e in draw.get("events") or []}
    for e in pr.get("events") or []:
        ext = sg_by_no.get(e.get("no"))
        if ext not in known:
            continue
        sel = {s.get("name"): s.get("ratio") for s in e.get("selections") or []}
        r.pct[ext] = (sel.get("1"), sel.get("0"), sel.get("2"))
    return r


def combine(readings, matches):
    """Mean of the normalised triples per match.

    Returns {ext_id: (pct triple rounded to 1 decimal, number of sources)}.
    """
    out = {}
    for m in matches:
        triples = []
        for r in readings:
            t = r.pct.get(m.ext_id)
            n = normalise_triple(t) if t is not None else None
            if n is not None:
                triples.append(n)
        if not triples:
            continue
        mean = [sum(t[i] for t in triples) / len(triples) for i in range(3)]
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


def readings_for_round(raw, bilyoner_ratio, matches, close_local):
    """Parse the raw payloads for one round; keep only readings of that round."""
    parsed = [
        parse_iddaa(raw.get(IDDAA), matches),
        parse_nesine(raw.get(NESINE), matches),
        parse_bilyoner(raw.get(BILYONER), bilyoner_ratio, matches),
        parse_misli(raw.get(MISLI), matches),
    ]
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
