"""When is something asked? (A tick may come every 5 to 15 minutes.)

Coupons: once an hour, every 15 minutes in the last 3 hours before a sale stop
and after a failed try. Results: every tick while a match is due or played;
rarer after the last kick-off; not at all after 14 days.
"""

from datetime import timedelta

from totoplan_data.timeutil import parse_z

SLACK = 120                                 # a tick may come a little early
HOURLY, QUARTER = 3600, 900
LAST_HOURS = timedelta(hours=3)
START_EARLY = timedelta(minutes=5)          # a match is due from kick-off - 5 min
RECENT = timedelta(hours=4)                 # after the last kick-off: hourly
OLD = timedelta(hours=48)                   # then every 6 hours
GIVE_UP = timedelta(days=14)


def closing_soon(rounds, now):
    return any(timedelta(0) < parse_z(r["closes_at"]) - now <= LAST_HOURS for r in rounds)


def _due(last_try, interval, now):
    if not last_try:
        return True
    since = (now - parse_z(last_try)).total_seconds()
    return since < 0 or since >= interval - SLACK       # below 0: the clock was wrong then


def coupons_due(rounds, last_try, last_ok, now):
    interval = QUARTER if closing_soon(rounds, now) or last_ok is False else HOURLY
    return _due(last_try, interval, now)


def _kickoffs(round_):
    """Not before the close: a wrong early time must not start the questions days too soon."""
    closes = parse_z(round_["closes_at"])
    return [max(closes, parse_z(r["kickoff"])) for r in round_.get("results") or []
            if r["kickoff"]]


def followed(round_, now):
    """Is a result of this round still waited for?"""
    kickoffs = _kickoffs(round_)
    return (not round_.get("done") and bool(kickoffs)
            and min(kickoffs) - START_EARLY <= now <= max(kickoffs) + GIVE_UP)


def playing(round_, now):
    """A match that should have started and has no final result."""
    return any(r["status"] != "FT" and r["kickoff"] and parse_z(r["kickoff"]) - START_EARLY <= now
               for r in round_["results"])


def results_due(round_, now):
    if not followed(round_, now):
        return False
    since = now - max(_kickoffs(round_))
    if since > OLD:
        interval = 6 * HOURLY
    elif since > RECENT:
        interval = HOURLY
    elif playing(round_, now):
        return True
    else:
        interval = HOURLY
    return _due(round_.get("tried_at"), interval, now)
