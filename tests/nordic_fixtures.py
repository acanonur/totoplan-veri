"""Invented data in the shapes of the two Nordic operator interfaces, and a job harness.

All numbers are made up. Club names are real clubs, the pairings are not.
"""

import contextlib
import copy
import io
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import run_nordic
from totoplan_data.http import HttpError

UTC = timezone.utc
OSLO_WINTER = timezone(timedelta(hours=1))

CLUBS = ["Arsenal", "Brentford", "Chelsea", "Everton", "Fulham", "Leeds", "Burnley", "Watford",
         "Ipswich", "Norwich", "Swansea", "Cardiff", "Derby", "Stoke", "Hull", "Luton",
         "Millwall", "Preston", "Reading", "Wigan", "Bolton", "Barnsley", "Bristol", "Oxford",
         "Exeter", "Walsall", "Crewe", "Gillingham", "Shrewsbury", "Plymouth"]

SALE_STOP = datetime(2027, 3, 6, 14, 55, tzinfo=UTC)          # a Saturday, 15:55 in Oslo
KICK = datetime(2027, 3, 6, 15, 0, tzinfo=UTC)                # matches 1 to 10
LATE = datetime(2027, 3, 6, 17, 30, tzinfo=UTC)               # matches 11 and 12


def _status(code, value, text, short=None):
    words = {"mainText": text, "shortText": short} if short else {"mainText": text}
    return {"gameEngineId": code, "value": value, "description": words}


# how the Norwegian source tells the state of a match (the texts as seen on 30 December 2026)
NOT_STARTED = _status(0, "NOT_STARTED", "Ikke startet")
FIRST_HALF = _status(6, "FIRST_HALF", "1. omgang pågår", "1. omg")
HALF_TIME = _status(31, "HALFTIME", "Pause")
SECOND_HALF = _status(7, "SECOND_HALF", "2. omgang pågår", "2. omg")
ENDED = _status(100, "ENDED", "Slutt", "Slutt")
UNKNOWN = _status(77, "SOMETHING", "En ukjent tekst")       # invented


def z(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def local(dt):
    return dt.astimezone(OSLO_WINTER).isoformat()


def game(rid=70001, day="SATURDAY", sale_stop=SALE_STOP, kickoffs=None, status="OPENED",
         turnover="201333.00", prizes=None):
    """One coupon as live-info and the results endpoint give it."""
    kickoffs = kickoffs or [sale_stop + timedelta(minutes=5)] * 10 + \
        [sale_stop + timedelta(minutes=155)] * 2
    matches = []
    for i, kick in enumerate(kickoffs):
        matches.append({
            "gameEngineSortingNumber": i + 1,
            "gameEngineEventId": 900000 + i,
            "name": "%s - %s" % (CLUBS[2 * i], CLUBS[2 * i + 1]),
            "arrangement": {"name": "ENG Championship", "id": 1},
            "teams": {"home": {"webName": CLUBS[2 * i]}, "away": {"webName": CLUBS[2 * i + 1]}},
            "withdraws": {"fullTime": False, "halfTime": False},
            "results": {},
            "date": local(kick),
            "status": copy.deepcopy(NOT_STARTED),
        })
    pct = [{"home": 45, "draw": 27, "away": 28} for _ in kickoffs]
    expert = [{"home": 40, "draw": 28, "away": 32} for _ in kickoffs]
    ids = {"SATURDAY": 8, "SUNDAY": 9, "MIDWEEK": 10}
    out = {
        "gameEngineBetObjectId": rid,
        "gameEngineFullTimeGameId": ids.get(day, 8),
        "gameEngineHalfTimeGameId": 5,
        "tips": {"fullTime": {"peoples": pct, "expert": expert},
                 "halfTime": {"peoples": [{"home": 1, "draw": 98, "away": 1}] * 12,
                              "expert": [{"home": 1, "draw": 98, "away": 1}] * 12}},
        "sales": {"fullTime": {"saleStopDate": local(sale_stop),
                               "saleAmount": {"amount": turnover, "currency": "NOK"}},
                  "halfTime": {"saleStopDate": local(sale_stop),
                               "saleAmount": {"amount": "1.00", "currency": "NOK"}}},
        "status": status,
        "matches": matches,
    }
    if prizes:
        out["prizes"] = {"fullTime": prizes}
    return out


def live_info(*games):
    """games: coupon dicts; their day follows the full-time game id."""
    days = {8: "SATURDAY", 9: "SUNDAY", 10: "MIDWEEK"}
    return {"gameDays": [{"dayType": days[g["gameEngineFullTimeGameId"]], "game": g}
                         for g in games],
            "bonuspot": {}, "probability": []}


def set_score(g, no, home, away, confirmed=False, outcome=None, status=None):
    """Give match `no` a score as the operator does while it is played or after."""
    m = g["matches"][no - 1]
    sign = outcome or ("HOME" if home > away else "AWAY" if away > home else "DRAW")
    score = {"outcome": sign, "score": {"home": home, "away": away},
             "gameEngineConfirmation": confirmed}
    m["results"] = {"halfTime": {"outcome": "DRAW", "score": {"home": 7, "away": 7},
                                 "gameEngineConfirmation": True}}
    m["results"]["fullTime" if confirmed else "current"] = score
    m["status"] = copy.deepcopy(status or (ENDED if confirmed else FIRST_HALF))
    return g


PRIZES = {"tenGroup": {"numberOfWinners": 900, "amount": {"amount": "410.00", "currency": "NOK"}},
          "elevenGroup": {"numberOfWinners": 40,
                          "amount": {"amount": "7185.00", "currency": "NOK"}},
          "twelveGroup": {"numberOfWinners": 0}}


def finished(rid=70001, **values):
    """A coupon that is over: twelve confirmed 1-0 and the prizes."""
    g = game(rid, status="DONE", prizes=PRIZES, **values)
    for no in range(1, 13):
        set_score(g, no, 1, 0, confirmed=True)
    return g


def withdraw(g, no, outcome=None, confirmed=False):
    """Match `no` was cancelled, stopped or moved; with an outcome: the sign drawn by lot."""
    m = g["matches"][no - 1]
    m["withdraws"] = {"fullTime": True, "halfTime": True}
    if outcome:
        m["results"]["fullTime"] = {"outcome": outcome, "gameEngineConfirmation": confirmed}
    return g


class Client:
    """Fake HTTP client. `routes`: a part of the URL -> document, or an exception to raise."""

    def __init__(self, routes):
        self.routes = routes
        self.urls = []

    def get_json(self, url, headers=None, max_bytes=None):
        self.urls.append(url)
        for key, value in self.routes.items():
            if key in url:
                if isinstance(value, BaseException):
                    raise value
                return json.loads(json.dumps(value))
        raise HttpError("HTTP 404 (not in fixtures)")


LIVE_INFO = "/tipping/live-info"
BEFORE_DATE = "/tipping/game/resulted-and-closest-before-date"


class Job:
    """A temporary folder with config, manual rounds, state and output."""

    def __init__(self, test, config=None):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.state = os.path.join(self.root, "data", "state.json")
        self.out = os.path.join(self.root, "site")
        self.config = os.path.join(self.root, "nordic", "config.json")
        os.makedirs(os.path.join(self.root, "nordic", "manual"))
        self.configure(config or {"no": {"data": "on", "source": "norsk_tipping"},
                                  "fi": {"data": "off", "source": "manual"}})
        self.client = None
        self.log = ""

    def configure(self, config):
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump(config, f)

    def manual(self, country, doc):
        with open(os.path.join(self.root, "nordic", "manual", country + ".json"), "w",
                  encoding="utf-8") as f:
            f.write(doc if isinstance(doc, str) else json.dumps(doc))

    def manual_text(self, text):
        """nordic/manual/fi.txt"""
        with open(os.path.join(self.root, "nordic", "manual", "fi.txt"), "w",
                  encoding="utf-8") as f:
            f.write(text)

    def run(self, now, routes=None, force=False, countries=None):
        self.client = Client(routes or {})
        argv = ["--out", self.out, "--state", self.state, "--config", self.config, "--now", z(now)]
        if force:
            argv.append("--force")
        if countries:
            argv += ["--countries", countries]
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            code = run_nordic.main(argv, client=self.client)
        self.log = text.getvalue()
        return code

    def kept(self, country="no"):
        """The country's part of the state."""
        with open(self.state, encoding="utf-8") as f:
            return json.load(f)["countries"][country]

    def path(self, country, name):
        return os.path.join(self.out, country, "v1", name + ".json")

    def doc(self, country="no", name="coupons"):
        with open(self.path(country, name), encoding="utf-8") as f:
            return json.load(f)

    def text(self, country="no", name="coupons"):
        with open(self.path(country, name), encoding="utf-8") as f:
            return f.read()

    def round(self, rid=70001, name="coupons", country="no"):
        found = [r for r in self.doc(country, name)["rounds"] if r["round_id"] == rid]
        return found[0] if found else None

    def match(self, no=1, rid=70001):
        return self.round(rid, "results")["matches"][no - 1]
