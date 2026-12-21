"""Live scores (Bilyoner's live-score endpoint, plain GET, one Turkish day per call).

Events join the operator by `sbsEventId` (= externalMatchId). The answer is a
list of competitions; a day without football is an empty list.
"""

from dataclasses import dataclass
from typing import Optional

from ..timeutil import UTC, parse_local

URL_DAY = "https://apingw.bilyoner.com/mobile/live-score/event/v2/soccer?date=%s"


class LiveScoreError(Exception):
    pass


@dataclass
class LiveMatch:
    type: str  # matchStatus.type, kept as it is (also an unknown one)
    display: str
    home_goals: Optional[int]
    away_goals: Optional[int]
    kickoff: object  # aware datetime (UTC) or None
    home: str = ""  # names: to check the join
    away: str = ""
    competition: str = ""  # its title: says whether extra time is possible


def _goals(value):
    """Only ints count; a missing score is None, never 0."""
    ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if ok else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _kickoff(text):
    """matchDate is Turkey local time without a zone."""
    try:
        dt = parse_local(text)
        return dt.astimezone(UTC) if dt else None
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None


def parse(payload):
    """{sbsEventId: LiveMatch}. A broken event is left out, a broken answer raises."""
    competitions = _dict(payload).get("competitions")
    if not isinstance(competitions, list):
        raise LiveScoreError("live-score answer has no competitions list")
    out = {}
    for comp in competitions:
        events = _dict(comp).get("events")
        title = _text(_dict(comp).get("title"))
        for e in events if isinstance(events, list) else []:
            e = _dict(e)
            ext = e.get("sbsEventId")
            status = _dict(e.get("matchStatus"))
            if not isinstance(ext, int) or isinstance(ext, bool) or ext <= 0:
                continue
            score = _dict(e.get("currentScore"))
            out[ext] = LiveMatch(
                type=_text(status.get("type")), display=_text(status.get("display")),
                home_goals=_goals(score.get("home")), away_goals=_goals(score.get("away")),
                kickoff=_kickoff(e.get("matchDate")),
                home=_text(e.get("homeTeam")), away=_text(e.get("awayTeam")), competition=title)
    return out


def fetch_day(client, day):
    """day: 'YYYY-MM-DD', the Turkish calendar day."""
    return parse(client.get_json(URL_DAY % day))
