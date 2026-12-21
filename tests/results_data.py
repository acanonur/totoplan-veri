"""Synthetic data for the results tests: invented teams, ids and scores in the real structures."""

from datetime import datetime, timedelta, timezone

from totoplan_data import results, state as state_mod
from totoplan_data.sources import livescore, operator
from totoplan_data.timeutil import TRT, iso_z, parse_z

KICK = datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)  # 17:00 in Turkey
ROUND = 900
NUMBER = 400

WORDS = ["Akmar", "Bozova", "Cevizli", "Dorukan", "Elmadere", "Findik", "Gokova", "Hisarli",
         "Ilgaz", "Karaca", "Lale", "Meseli", "Nergis", "Ortaca", "Pelitli", "Reyhan",
         "Sarmasik", "Taslik", "Ulubey", "Vadili", "Yalcin", "Zeytinli", "Alacam", "Boncuk",
         "Cakmak", "Defne", "Egrek", "Fidan", "Gulveren", "Hanimeli"]


def team(no, side):
    return "%s Spor" % WORDS[2 * (no - 1) + side]


def ext(no):
    return 7000 + no


def state(kick=KICK, ids=True, round_id=ROUND, number=NUMBER, state_doc=None):
    """A state with one programme; all 15 matches kick off at `kick`."""
    st = state_doc or state_mod.empty()
    matches = [{"no": n, "home": team(n, 0), "away": team(n, 1), "kickoff": iso_z(kick)}
               for n in range(1, 16)]
    closes = iso_z(kick - timedelta(minutes=5))
    prog = {"round_id": round_id, "closes_at": closes,
            "bulletin": {"program_no": number, "season": "2026-2027", "week": 20,
                         "closes_at": closes, "matches": matches}}
    if ids:
        prog["ext"] = [ext(n) for n in range(1, 16)]
    st["programs"][str(number)] = prog
    return st


def op_item(no, sign=None, home=None, away=None, noter=None, kick=KICK, ext_id=None):
    score = {"homeRegular": home, "awayRegular": away, "homeHalfTime": None,
             "awayHalfTime": None, "homeCurrent": None, "awayCurrent": None}
    return {"id": 0, "match": {
        "externalMatchId": ext(no) if ext_id is None else ext_id,
        "date": kick.astimezone(TRT).strftime("%Y-%m-%dT%H:%M:%S"), "tournamentId": 1,
        "fullTimeWin": sign, "noterWin": noter, "score": score,
        "homeTeam": {"name": team(no, 0)}, "awayTeam": {"name": team(no, 1)}}}


def op_payload(known=None, kick=KICK, **kw):
    """known: {no: (sign, home, away)} or {no: op_item(...)}."""
    items = []
    for n in range(1, 16):
        v = (known or {}).get(n)
        items.append(v if isinstance(v, dict) else op_item(n, *(v or ()), kick=kick, **kw))
    return {"isSucceed": True, "object": items}


def op_match(no=1, sign=None, home=None, away=None, **kw):
    payload = {"isSucceed": True, "object": [op_item(no, sign, home, away, **kw)]}
    return operator.parse_matches(payload)[0]


def event(no, type_="PLAYING", display="47'", score=(1, 0), kick=KICK, ext_id=None,
          home=None, away=None):
    e = {"sportType": "SOCCER", "sbsEventId": ext(no) if ext_id is None else ext_id,
         "homeTeam": home or team(no, 0), "awayTeam": away or team(no, 1),
         "matchDate": kick.astimezone(TRT).strftime("%Y-%m-%dT%H:%M:%S.000"),
         "matchStatus": {"type": type_, "display": display}, "isLive": 1}
    if score is not None:
        e["currentScore"] = {"home": score[0], "away": score[1]}
    return e


def live_payload(*events, title="Deneme Ligi"):
    return {"status": {"code": 200}, "competitions": [{"title": title, "events": list(events)}]}


def live(type_="PLAYING", display="47'", score=(1, 0), title="Deneme Ligi"):
    return livescore.parse(live_payload(event(1, type_, display, score), title=title))[ext(1)]


def entry(**kw):
    m = results.fresh_match(1, team(1, 0), team(1, 1), iso_z(KICK))
    m.update(kw)
    return m


def program(st=None, previous=None, now=None, report=None):
    from totoplan_data.report import Report
    return results.kept_programs(st or state(), previous, now or parse_z(iso_z(KICK)),
                                 report or Report())[0]
