"""Time helpers. Turkey is UTC+3 all year (no DST since 2016)."""

from datetime import datetime, timedelta, timezone

TRT = timezone(timedelta(hours=3))
UTC = timezone.utc


def parse_local(text):
    """Parse a Turkey-local ISO time without zone ('2026-12-18T19:55:00') to aware TRT."""
    if not text:
        return None
    t = text.strip()
    if "." in t:  # drop fractions
        head, _, tail = t.partition(".")
        zone = ""
        for sign in ("+", "-", "Z"):
            if sign in tail:
                i = tail.index(sign)
                zone = tail[i:]
                break
        t = head + zone
    dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TRT)
    return dt


def to_utc(dt):
    return dt.astimezone(UTC)


def iso_z(dt):
    """UTC ISO-8601 with Z, no fraction."""
    return to_utc(dt).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_z(text):
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def from_epoch_ms(ms):
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)


def from_epoch_s(s):
    return datetime.fromtimestamp(s, tz=UTC)
