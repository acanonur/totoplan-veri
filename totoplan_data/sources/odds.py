"""Odds -> fair probabilities for 1 / 0 / 2.

Providers are tried in order and only fill the matches still missing:
  1. iddaa sportsbook (primary). Its event id 'i' IS the programme's
     externalMatchId (checked 17 Dec 2026, 15 of 15), so we join by id.
  2. The Odds API (optional, needs ODDS_API_KEY). Join by team names.
Raw prices are never published, only the derived probabilities.
"""

import urllib.parse
from dataclasses import dataclass
from typing import List, Optional, Tuple

from ..timeutil import from_epoch_s, parse_z

URL_IDDAA = "https://sportsbookv2.iddaa.com/sportsbook/events?st=1&type=0&version=0"
URL_ODDS_API = "https://api.the-odds-api.com/v4/sports/%s/odds"

# operator tournamentId -> The Odds API sport keys
ODDS_API_KEYS = {
    1: ["soccer_turkey_super_league"],
    45: ["soccer_germany_bundesliga"],
    43: ["soccer_epl"],
    143: ["soccer_italy_serie_a"],
    3: ["soccer_uefa_champs_league", "soccer_uefa_europa_league",
        "soccer_uefa_europa_conference_league"],
}

MIN_ODD = 1.01          # reject a line with any odd <= 1.01
OVERROUND_RANGE = (1.00, 1.40)


@dataclass
class OddsEvent:
    event_id: Optional[int]
    home: str
    away: str
    kickoff_utc: object
    prices_1x2: Tuple[float, float, float]  # [o1, o0, o2]
    source: str = ""


def overround(prices):
    return sum(1.0 / o for o in prices)


def line_ok(prices):
    """Line hygiene: all odds > 1.01 and overround within 1.00..1.40."""
    try:
        if len(prices) != 3 or any(o is None or o <= MIN_ODD for o in prices):
            return False
        ov = overround(prices)
    except (TypeError, ZeroDivisionError):
        return False
    return OVERROUND_RANGE[0] - 1e-9 <= ov <= OVERROUND_RANGE[1]


def power_probs(prices, iterations=80):
    """Power method: find k with sum (1/o)^k = 1 (bisection, k in [1,3]).

    p_i = (1/o_i)^k. This removes more margin from longshots than from
    favourites, which suits the favourite-longshot bias. Falls back to
    proportional scaling if k = 3 is not enough.
    """
    inv = [1.0 / o for o in prices]
    total = sum(inv)
    if total <= 1.0:  # no margin: nothing to remove
        return [x / total for x in inv]
    lo, hi = 1.0, 3.0
    if sum(x ** hi for x in inv) > 1.0:
        return [x / total for x in inv]
    for _ in range(iterations):
        mid = (lo + hi) / 2.0
        if sum(x ** mid for x in inv) > 1.0:
            lo = mid
        else:
            hi = mid
    k = (lo + hi) / 2.0
    p = [x ** k for x in inv]
    s = sum(p)
    return [x / s for x in p]


# --- providers ------------------------------------------------------------

def parse_iddaa(payload):
    d = (payload or {}).get("data") if isinstance(payload, dict) else None
    events = d.get("events") if isinstance(d, dict) else None
    out = []
    for e in events or []:
        market = next((m for m in e.get("m") or [] if m.get("t") == 1), None)
        if not market or not e.get("d"):
            continue
        odds = {o.get("n"): o.get("odd") for o in market.get("o") or []}
        if not all(k in odds for k in ("1", "0", "2")):
            continue
        out.append(OddsEvent(e.get("i"), e.get("hn") or "", e.get("an") or "",
                             from_epoch_s(e["d"]),
                             (odds["1"], odds["0"], odds["2"]), "iddaa"))
    return out


def parse_odds_api(payload, sport_key=""):
    """The Odds API v4 h2h. Consensus = mean of each bookmaker's fair probs.

    The returned prices are the consensus fair odds (1/p), so no raw
    bookmaker price leaves this function.
    """
    out = []
    for e in payload if isinstance(payload, list) else []:
        home, away = e.get("home_team"), e.get("away_team")
        fair = []
        for b in e.get("bookmakers") or []:
            for mk in b.get("markets") or []:
                if mk.get("key") != "h2h":
                    continue
                price = {o.get("name"): o.get("price") for o in mk.get("outcomes") or []}
                line = (price.get(home), price.get("Draw"), price.get(away))
                if line_ok(line):
                    fair.append(power_probs(line))
        if not fair or not e.get("commence_time"):
            continue
        p = [sum(f[i] for f in fair) / len(fair) for i in range(3)]
        s = sum(p)
        p = [x / s for x in p]
        out.append(OddsEvent(None, home, away, parse_z(e["commence_time"]),
                             tuple(1.0 / x for x in p), "oddsapi"))
    return out


class IddaaSportsbook:
    name = "iddaa"

    def fetch(self, client, matches, ctx):
        return parse_iddaa(client.get_json(URL_IDDAA))


class TheOddsApi:
    """Optional. Never logs the key. Logs the remaining-requests header."""
    name = "oddsapi"

    def __init__(self, api_key, quota=500):
        self.api_key = api_key
        self.quota = quota

    def fetch(self, client, matches, ctx):
        keys = []
        for m in matches:
            for k in ODDS_API_KEYS.get(m.tournament_id, []):
                if k not in keys:
                    keys.append(k)
        events = []
        for key in keys:
            q = urllib.parse.urlencode({"apiKey": self.api_key, "regions": "eu",
                                        "markets": "h2h", "oddsFormat": "decimal"})
            try:
                resp = client.get(URL_ODDS_API % key + "?" + q)
            except Exception as exc:  # noqa: BLE001
                ctx.warn("oddsapi %s failed: %s" % (key, type(exc).__name__))
                continue
            rem = resp.headers.get("x-requests-remaining")
            if rem is not None:
                ctx.info("oddsapi requests remaining: %s" % rem)
                try:
                    ctx.odds_api_remaining = float(rem)
                except ValueError:
                    pass
            events.extend(parse_odds_api(resp.json(), key))
        return events


def provider_list(env):
    providers = [IddaaSportsbook()]
    key = (env or {}).get("ODDS_API_KEY")
    if key:
        providers.append(TheOddsApi(key))
    return providers


def fill_probs(client, matches, providers, teammap, ctx):
    """Return {ext_id: (probs list rounded to 4, provider name)}.

    ctx has warn(), info() and a team-match log. A provider failing is a warning.
    """
    found = {}
    for prov in providers:
        missing = [m for m in matches if m.ext_id not in found]
        if not missing:
            break
        try:
            events = prov.fetch(client, missing, ctx)
        except Exception as exc:  # noqa: BLE001
            ctx.warn("odds provider %s failed: %s" % (prov.name, exc))
            continue
        ctx.info("odds provider %s: %d events" % (prov.name, len(events)))
        by_id = {e.event_id: e for e in events if e.event_id is not None}
        no_id = [e for e in events if e.event_id is None]
        name_pairs = {}
        need_names = [m for m in missing if m.ext_id not in by_id]
        if need_names and no_id:
            name_pairs, log = teammap.match_events(need_names, no_id)
            for line in log:
                ctx.info(line)
        for m in missing:
            ev = by_id.get(m.ext_id)
            if ev is None and m.ext_id in name_pairs:
                ev = name_pairs[m.ext_id][0]
            if ev is None:
                continue
            if not line_ok(ev.prices_1x2):
                ctx.info("odds line rejected for match %d (%s)" % (m.no, prov.name))
                continue
            p = power_probs(ev.prices_1x2)
            found[m.ext_id] = ([round(x, 4) for x in p], prov.name)
    return found
