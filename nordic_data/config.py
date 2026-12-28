"""nordic/config.json: one entry per country.

    {"no": {"data": "on", "source": "norsk_tipping"},
     "fi": {"data": "off", "source": "manual"}}

Only the word "on" switches a country on; anything else is off. A source that
needs a written permission is off without a text that names who gave it and the
day (YYYY-MM-DD).
"""

import json
import re
from datetime import date

SOURCES = {"no": ("norsk_tipping", "manual"), "fi": ("veikkaus", "manual")}
_DAY = re.compile(r"\b\d{4}-\d\d-\d\d\b")


def load(path):
    """{country: {"data": "on"|"off", "source": str, ...}}. ValueError when unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, RecursionError) as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(raw, dict):
        raise ValueError("the config is not an object")
    out = {}
    for country in SOURCES:
        entry = raw.get(country, {})        # no entry: off
        if not isinstance(entry, dict):
            raise ValueError("%s: not an object" % country)
        out[country] = dict(entry)
        out[country]["data"] = "on" if entry.get("data") == "on" else "off"
    return out


def _is_permission(text, today):
    """Does it say who and when? A word like "no", a pattern from the README and a day that
    has not come yet are not a permission."""
    if not isinstance(text, str) or "<" in text or ">" in text:
        return False
    try:
        days = [date.fromisoformat(d) for d in _DAY.findall(text)]
    except ValueError:
        return False
    return (bool(days) and max(days) <= today
            and sum(c.isalpha() for c in _DAY.sub("", text)) >= 3)


def resolve(country, entry, now, report):
    """(on, source) after the checks."""
    if entry.get("data") != "on":
        return False, None
    source = entry.get("source")
    if source not in SOURCES[country]:
        report.warn("%s: unknown source %r; the country is off" % (country, source))
        return False, None
    if source == "veikkaus":
        if not _is_permission(entry.get("permission"), now.date()):
            report.warn("%s: the source %s needs the written permission in the config "
                        "(\"permission\": who gave it, and the day as YYYY-MM-DD); the country "
                        "is off" % (country, source))
            return False, None
    return True, source
