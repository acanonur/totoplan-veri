"""nordic/config.json: one entry per country.

    {"no": {"data": "on", "source": "norsk_tipping"},
     "fi": {"data": "off", "source": "manual"}}

Only the word "on" switches a country on; anything else is off. A source that
needs a written permission is off without the text of it.
"""

import json

SOURCES = {"no": ("norsk_tipping", "manual"), "fi": ("veikkaus", "manual")}


def load(path):
    """{country: {"data": "on"|"off", "source": str, ...}}. ValueError when unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as exc:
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


def resolve(country, entry, report):
    """(on, source) after the checks."""
    if entry.get("data") != "on":
        return False, None
    source = entry.get("source")
    if source not in SOURCES[country]:
        report.warn("%s: unknown source %r; the country is off" % (country, source))
        return False, None
    if source == "veikkaus":
        permission = entry.get("permission")
        if not (isinstance(permission, str) and permission.strip()):
            report.warn("%s: the source %s needs the written permission in the config "
                        "(\"permission\": who gave it and when); the country is off"
                        % (country, source))
            return False, None
    return True, source
