"""The common shape of a round, and the small checks every source uses.

A round is a dict with ROUND_KEYS (status and is_default are added when the file
is built). A match is a dict with MATCH_KEYS, a result one with RESULT_KEYS.
Money is in the country's unit: whole kroner, euro cents.
"""

import math
from datetime import datetime
from zoneinfo import ZoneInfo

from totoplan_data.timeutil import UTC, iso_z

# matches and the price of a row, per game
GAMES = {
    "no": {"tipping": (12, 1)},
    "fi": {"vakio10": (10, 10), "vakio11": (11, 10), "vakio12": (12, 10),
           "vakio": (13, 25), "vakio14": (14, 10)},
}
ZONES = {"no": "Europe/Oslo", "fi": "Europe/Helsinki"}
KINDS = ("midweek", "saturday", "sunday")
SIGNS = ("1", "X", "2")

ROUND_KEYS = ("game", "round_id", "kind", "title", "week", "opens_at", "closes_at", "row_price",
              "turnover", "carryover", "cancelled", "matches")
MATCH_KEYS = ("no", "home", "away", "home_short", "away_short", "league", "kickoff", "play_pct",
              "expert_pct", "prob", "prob_src", "cancelled")
RESULT_KEYS = ("no", "status", "home_goals", "away_goals", "result", "official", "postponed",
               "drawn", "extra_time", "kickoff")


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_num(x):
    return (is_int(x) or isinstance(x, float)) and math.isfinite(x)


def text(x, limit=60):
    """A trimmed one-line string, or None when there is nothing."""
    if not isinstance(x, str):
        return None
    return " ".join(x.split())[:limit].strip() or None


def amount(x):
    """A money value given as a number or a decimal string, in whole units, or None."""
    if isinstance(x, bool):
        return None
    try:
        value = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return int(round(value)) if math.isfinite(value) and 0 <= value < 1e13 else None


def percent_triple(values):
    """[1, X, 2] in per cent, or None unless each is 0..100 and they add to 97..103."""
    if not (isinstance(values, list) and len(values) == 3 and all(is_num(v) for v in values)):
        return None
    if not all(0 <= v <= 100 for v in values) or not 97 <= round(sum(values), 6) <= 103:
        return None
    return list(values)


def utc_time(x):
    """'...Z' from an ISO time with a zone, else None."""
    if not isinstance(x, str):
        return None
    try:
        dt = datetime.fromisoformat(x.replace("Z", "+00:00"))
        return iso_z(dt) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def from_millis(x):
    if not is_int(x):
        return None
    try:
        return iso_z(datetime.fromtimestamp(x / 1000, tz=UTC))
    except (ValueError, OverflowError, OSError):
        return None


def iso_week(utc_text, country):
    dt = datetime.fromisoformat(utc_text.replace("Z", "+00:00"))
    return dt.astimezone(ZoneInfo(ZONES[country])).isocalendar()[1]


def coupon_match(no, home, away, **values):
    m = dict.fromkeys(MATCH_KEYS)
    m.update(no=no, home=home, away=away, cancelled=False, **values)
    return m


def new_result(no, kickoff):
    return {"no": no, "status": "NS", "home_goals": None, "away_goals": None, "result": None,
            "official": False, "postponed": False, "drawn": False, "extra_time": False,
            "kickoff": kickoff}
