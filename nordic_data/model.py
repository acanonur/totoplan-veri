"""The common shape of a round, and the small checks every source uses.

A round is a dict with ROUND_KEYS (status and is_default are added when the file
is built). A match is a dict with MATCH_KEYS, a result one with RESULT_KEYS.
Money is in the country's unit: whole kroner, euro cents.
"""

import math
import re
import unicodedata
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

# the apps read whole numbers of at most nine digits; only money may be larger
MAX_COUNT, MAX_MONEY, MAX_GOALS = 999999999, 10 ** 13 - 1, 99
YEARS = range(2000, 2100)               # a time outside is a placeholder or a slip

_HIDDEN = ("Cc", "Cf", "Cs", "Co")      # control and format characters, halves of one, private ones
_TAG = re.compile("<[^<>]*>")

ROUND_KEYS = ("game", "round_id", "kind", "title", "week", "opens_at", "closes_at", "row_price",
              "turnover", "carryover", "cancelled", "matches")
MATCH_KEYS = ("no", "home", "away", "home_short", "away_short", "league", "kickoff", "play_pct",
              "expert_pct", "prob", "prob_src", "cancelled")
RESULT_KEYS = ("no", "status", "home_goals", "away_goals", "result", "official", "postponed",
               "drawn", "extra_time", "kickoff")


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_count(x, most=MAX_COUNT):
    return is_int(x) and 0 <= x <= most


def is_id(x):
    return is_count(x) and x > 0


def is_num(x):
    return is_int(x) or (isinstance(x, float) and math.isfinite(x))


def text(x, limit=60):
    """A trimmed one-line string without markup and hidden characters, or None.

    text(text(x)) is text(x): the validator relies on it.
    """
    if not isinstance(x, str):
        return None
    shown = "".join(c for c in x if c.isspace() or unicodedata.category(c) not in _HIDDEN)
    shown = _TAG.sub(" ", shown).replace("<", " ").replace(">", " ")
    return " ".join(shown.split())[:limit].strip() or None


def amount(x):
    """A money value given as a number or a decimal string, in whole units, or None."""
    if isinstance(x, bool):
        return None
    try:
        value = int(round(float(x)))
    except (TypeError, ValueError, OverflowError):      # also nan and infinite
        return None
    return value if 0 <= value <= MAX_MONEY else None


def percent_triple(values):
    """[1, X, 2] in per cent, or None unless each is 0..100 and they add to 97..103."""
    if not (isinstance(values, list) and len(values) == 3 and all(is_num(v) for v in values)):
        return None
    if not all(0 <= v <= 100 for v in values) or not 97 <= round(sum(values), 6) <= 103:
        return None
    return list(values)


def sign_of(goals):
    return "1" if goals[0] > goals[1] else "2" if goals[1] > goals[0] else "X"


def _z(dt):
    dt = dt.astimezone(UTC)
    return iso_z(dt) if dt.year in YEARS else None


def utc_time(x):
    """'...Z' from an ISO time with a zone, else None."""
    if not isinstance(x, str):
        return None
    try:
        dt = datetime.fromisoformat(x.replace("Z", "+00:00"))
        return _z(dt) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def from_millis(x):
    if not is_int(x):
        return None
    try:
        return _z(datetime.fromtimestamp(x / 1000, tz=UTC))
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
