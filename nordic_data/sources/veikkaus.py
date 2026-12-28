"""Finland: parser of the two documented answers (open rounds, popularity).

OFF. It must not be asked without a written permission of the operator. This file
sends nothing itself; run.py asks these addresses only when config.resolve() has
found who gave the permission and the day in nordic/config.json. Written from the
documented shape and tested with invented data only. There is no results source:
results for Finland are typed by hand.
"""

from .. import model

BASE = "https://www.veikkaus.fi/api"
URL_DRAWS = BASE + "/sport-open-games/v1/games/SPORT/draws"
URL_POPULARITY = BASE + "/sport-popularity/v1/games/SPORT/draws/%d/popularity"
# The operator's own instruction for programs that are not a person's browser.
HEADERS = {"X-ESA-API-Key": "ROBOT"}
MAX_ROUNDS = 6

BY_ROWS = {n: game for game, (n, _) in model.GAMES["fi"].items()}


def _parse_draw(draw):
    rid, rows = draw.get("id"), draw.get("rows")
    if not (model.is_id(rid) and isinstance(rows, list)):
        raise ValueError("no id or no rows")
    game = BY_ROWS.get(len(rows))
    if not game:
        return None             # 6 to 9 and 15 or more matches: not in the app
    closes = model.from_millis(draw.get("closeTime"))
    price = draw.get("gameRuleSet", {}).get("basePrice")
    if not (closes and model.is_count(price) and price > 0):
        raise ValueError("no closing time or price")
    matches = []
    for i, row in enumerate(rows):
        home = model.text(row["outcome"]["home"].get("name"))
        away = model.text(row["outcome"]["away"].get("name"))
        if not (home and away and str(row.get("id")) == str(i)):
            raise ValueError("row %d is not usable" % i)
        matches.append(model.coupon_match(i + 1, home, away))
    extra = [j.get("amount") for j in draw.get("jackpots") or [] if j.get("id") == "EXTRA_MONEY"]
    ok = extra and all(model.is_count(a, model.MAX_MONEY) for a in extra)
    carryover = model.amount(sum(extra)) if ok else None
    return {"game": game, "round_id": rid, "kind": None,
            "title": model.text(draw.get("name")) or "Vakio",
            "week": model.iso_week(closes, "fi"),
            "opens_at": model.from_millis(draw.get("openTime")), "closes_at": closes,
            "row_price": price, "turnover": None, "carryover": carryover,
            "cancelled": False, "matches": matches}


def parse_draws(doc, report):
    if not isinstance(doc, list):
        raise ValueError("the list of rounds is not a list")
    out = []
    for draw in doc:
        try:
            round_ = _parse_draw(draw)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
            report.warn("a round of the list is skipped: %s" % exc)
            continue
        if round_:
            out.append(round_)
    return out


def add_popularity(round_, doc, report):
    """Turnover and play percentages of one round. ValueError when it is no such answer."""
    rows = doc.get("resultPopularities") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError("no resultPopularities")
    shares = {}
    for row in rows:
        signs = row.get("outcomes") if isinstance(row, dict) else None
        if (isinstance(signs, list) and len(signs) == 1 and signs[0] in model.SIGNS
                and model.is_count(row.get("eventId")) and model.is_count(row.get("percentage"))):
            # hundredths of a per cent; awdPercentage belongs to the side game
            shares[(row["eventId"], signs[0])] = round(row["percentage"] / 100, 2)
    round_["turnover"] = model.amount(doc.get("exchange"))
    for i, match in enumerate(round_["matches"]):
        match["play_pct"] = model.percent_triple([shares.get((i, s)) for s in model.SIGNS])
    if not any(m["play_pct"] for m in round_["matches"]):
        report.warn("round %d: no usable percentages" % round_["round_id"])
