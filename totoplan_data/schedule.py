"""When does a run do work? (Gating in code, not only in cron.)

Hot window: from 36 h before a close to 3 h after it -> every 15 min.
Otherwise every 2 h. A run at 07:07 UTC (10:07 Turkey time, when the new
programme usually opens) is forced daily.
"""

from datetime import timedelta

from .timeutil import parse_z

HOT = 900
COLD = 7200
HOT_BEFORE = timedelta(hours=36)
HOT_AFTER = timedelta(hours=3)
SLACK = 120
DAILY_UTC = (7, 0)  # force a run once after 07:00 UTC each day


def interval_seconds(now, closes):
    """closes: datetimes of open bulletins plus those that closed recently."""
    for c in closes:
        d = c - now
        if -HOT_AFTER <= d <= HOT_BEFORE:
            return HOT
    return COLD


def should_run(now, state, force=False):
    """Returns (run: bool, reason: str, interval_s: int)."""
    closes = [parse_z(c) for c in state.get("closes") or []]
    interval = interval_seconds(now, closes)
    if force:
        return True, "forced", interval
    last = state.get("last_publish_at")
    if not last:
        return True, "no previous publish", interval
    last_dt = parse_z(last)
    daily = now.replace(hour=DAILY_UTC[0], minute=DAILY_UTC[1], second=0, microsecond=0)
    if now >= daily and last_dt < daily:
        return True, "daily run", interval
    age = (now - last_dt).total_seconds()
    if age < interval - SLACK:
        return False, "last publish %d s ago, interval %d s" % (age, interval), interval
    return True, "interval due", interval


def odds_due(now, last_odds_at, low_quota=False):
    """Odds refresh: at most every 3 h (12 h when the free quota is below 10 %)."""
    if not last_odds_at:
        return True
    gap = 12 * 3600 if low_quota else 3 * 3600
    return (now - parse_z(last_odds_at)).total_seconds() >= gap - SLACK
