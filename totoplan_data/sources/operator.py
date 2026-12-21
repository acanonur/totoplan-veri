"""The operator API (webapi.sportoto.gov.tr): rounds, matches, results.

Plain HTTP GET, no auth. Every answer is wrapped as
{object, status, message, isSucceed, isFailed}.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from typing import List, Optional

from ..timeutil import TRT, UTC, iso_z, parse_local

BASE = "https://webapi.sportoto.gov.tr"
URL_YEARS = BASE + "/api/GameRound/GetGameRoundYears"
URL_ROUNDS = BASE + "/api/GameRound?year=%s&isPublished=true"
URL_MATCHES = BASE + "/api/GameMatch/GetGameMatches/?gameRoundId=%d"
URL_RESULT = BASE + "/api/GameResult/GetGameResultByGameRoundId?Id=%d"

# tournamentId -> league label shown in the app. Unknown ids give None.
LEAGUES = {1: "Süper Lig", 45: "Bundesliga", 43: "Premier League",
           143: "Serie A", 3: "UEFA"}

CLOSED_KEEP = timedelta(hours=48)


class OperatorError(Exception):
    pass


def unwrap(payload):
    """Return payload['object'] after checking the wrapper."""
    if not isinstance(payload, dict) or not payload.get("isSucceed"):
        raise OperatorError("operator answer is not a success wrapper")
    return payload.get("object")


@dataclass
class Round:
    id: int
    name: str
    year: str
    week: Optional[int]
    close_local: object  # aware datetime, TRT
    status: int = 0

    @property
    def title(self):
        return self.name.strip()

    @property
    def closes_at(self):
        return self.close_local.astimezone(UTC)

    @property
    def season(self):
        return self.year.replace("/", "-") if self.year else None


@dataclass
class OpMatch:
    no: int
    ext_id: int
    home: str
    away: str
    kickoff_local: object  # aware datetime, TRT
    tournament_id: Optional[int]
    result: Optional[int]  # fullTimeWin 1/0/2 or None
    logo_program_no: Optional[int] = None
    home_goals: Optional[int] = None  # after 90 minutes (score.homeRegular)
    away_goals: Optional[int] = None
    drawn: bool = False  # noterWin 1: the sign was drawn by notary, not played

    @property
    def kickoff(self):
        return self.kickoff_local.astimezone(UTC)

    @property
    def league(self):
        return LEAGUES.get(self.tournament_id)


@dataclass
class Result:
    tiers: dict  # 15/14/13/12 -> (count, prize per column)
    close_local: object = None


def parse_years(payload):
    """Seasons like '2026/2027', newest first."""
    obj = unwrap(payload) or []
    years = []
    for item in obj:
        y = item.get("year") if isinstance(item, dict) else item
        if isinstance(y, str) and re.fullmatch(r"\d{4}/\d{4}", y.strip()):
            years.append(y.strip())
    return sorted(set(years), reverse=True)


def years_to_query(years, now):
    """Newest season, and the one before it while today is before 1 Sep."""
    if not years:
        return []
    out = [years[0]]
    local = now.astimezone(TRT)
    if local.month < 9 and len(years) > 1:
        out.append(years[1])
    return out


def parse_week(name):
    m = re.match(r"\s*(\d+)", name or "")
    return int(m.group(1)) if m else None


def parse_rounds(payload, year=None):
    obj = unwrap(payload) or []
    rounds = []
    for r in obj:
        try:
            close = parse_local(r["roundCloseDate"])
            rounds.append(Round(
                id=int(r["id"]), name=str(r.get("name") or "").strip(),
                year=r.get("year") or year or "", week=parse_week(r.get("name")),
                close_local=close, status=int(r.get("gameRoundStatus") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    rounds.sort(key=lambda r: r.close_local)
    return rounds


def select_rounds(rounds, now):
    """Rounds that closed less than 48 h ago or are still open."""
    limit = now - CLOSED_KEEP
    return [r for r in rounds if r.closes_at > limit]


_LOGO_RE = re.compile(r"/TeamsLogo/(\d+)/")


def program_no_from_logo(url):
    m = _LOGO_RE.search(url or "")
    return int(m.group(1)) if m else None


def agreed_program_no(matches):
    """The continuous number when every match logo agrees, else None."""
    nums = {m.logo_program_no for m in matches if m.logo_program_no}
    return nums.pop() if len(nums) == 1 else None


def _goals(value):
    """A goal count, or None. A missing score is never 0."""
    ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if ok else None


def parse_matches(payload, warnings=None, lenient=False):
    """List of OpMatch in programme order (1..n). Keeps the array order.

    lenient (results step only): a match with a null id or team or an unreadable
    date is kept (id 0, name "", kickoff_local None) and does not fail the round.
    """
    obj = unwrap(payload) or []
    out = []
    for i, item in enumerate(obj, start=1):
        m = item.get("match") or {}
        score = m.get("score")
        score = score if isinstance(score, dict) else {}
        try:
            if lenient:
                ext_id = m.get("externalMatchId")
                ext_id = ext_id if isinstance(ext_id, int) else 0
                home, away = (str((m.get(k) or {}).get("name") or "").strip()
                              for k in ("homeTeam", "awayTeam"))
                try:
                    kickoff = parse_local(m.get("date"))
                except (TypeError, ValueError, AttributeError):
                    kickoff = None
            else:
                ext_id = int(m["externalMatchId"])
                home = str(m["homeTeam"]["name"]).strip()
                away = str(m["awayTeam"]["name"]).strip()
                kickoff = parse_local(m["date"])
            out.append(OpMatch(
                no=i,
                ext_id=ext_id,
                home=home,
                away=away,
                kickoff_local=kickoff,
                tournament_id=m.get("tournamentId"),
                result=m.get("fullTimeWin"),
                logo_program_no=program_no_from_logo(item.get("homeTeamLogoUrl")),
                home_goals=_goals(score.get("homeRegular")),
                away_goals=_goals(score.get("awayRegular")),
                drawn=m.get("noterWin") == 1,
            ))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise OperatorError("match %d has missing fields" % i)
    ids = [it.get("id") for it in obj]
    if warnings is not None and obj and all(isinstance(x, int) and x > 0 for x in ids):
        if ids != sorted(ids) and len(set(ids)) == len(ids):
            warnings.append("match ids are not in array order; kept the array order")
    return out


def parse_result(payload):
    """Result, or None while the round is open or not settled yet."""
    obj = unwrap(payload)
    if not obj:
        return None
    tiers = {}
    for tier, word in ((15, "fifteen"), (14, "fourteen"), (13, "thirteen"), (12, "twelve")):
        count = obj.get(word + "WinCount")
        prize = obj.get(word + "WinPrize")
        if count is None or prize is None:
            return None
        tiers[tier] = (int(count), float(prize))
    # All-zero counts mean "not settled yet", not "no winners". Retry later.
    if not any(c > 0 and pz > 0 for c, pz in tiers.values()):
        return None
    return Result(tiers=tiers, close_local=parse_local(obj.get("gameRoundCloseDate")))


def check_close(rnd, matches):
    """Warning text when closes_at differs from first kick-off - 5 min."""
    if not matches:
        return None
    expect = min(m.kickoff_local for m in matches) - timedelta(minutes=5)
    if expect != rnd.close_local:
        return "round %d closes %s but first kick-off - 5 min is %s" % (
            rnd.id, iso_z(rnd.close_local), iso_z(expect))
    return None


# --- fetch wrappers -------------------------------------------------------

def fetch_years(client):
    return parse_years(client.get_json(URL_YEARS))


def fetch_rounds(client, year):
    return parse_rounds(client.get_json(URL_ROUNDS % year), year)


def fetch_matches(client, round_id, warnings=None, lenient=False):
    return parse_matches(client.get_json(URL_MATCHES % round_id), warnings, lenient)


def fetch_result(client, round_id):
    # Map by the request's Id: answers carry id 0 and gameRoundId 0.
    return parse_result(client.get_json(URL_RESULT % round_id))
