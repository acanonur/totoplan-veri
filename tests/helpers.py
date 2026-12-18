"""Shared test helpers: fixture loading and a fake HTTP client."""

import json
import os
from collections import Counter
from datetime import datetime, timezone

from totoplan_data.http import HttpError, Response
from totoplan_data.sources import dealers, odds, operator

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def op_matches(round_id=1550):
    return operator.parse_matches(load("op_matches_%d.json" % round_id))


class FakeClient:
    """Serves fixtures by URL. Counts requests; fails for names in `fail`."""

    def __init__(self, fail=(), overrides=None):
        self.fail = set(fail)
        self.counts = Counter()
        self.routes = {
            operator.URL_YEARS: load("op_years.json"),
            operator.URL_ROUNDS % "2026/2027": load("op_rounds_2026.json"),
            operator.URL_MATCHES % 1550: load("op_matches_1550.json"),
            operator.URL_MATCHES % 1549: load("op_matches_1549.json"),
            dealers.URL_IDDAA: load("dl_iddaa.json"),
            dealers.URL_IDDAA_DATES: load("dl_iddaa_dates.json"),
            dealers.URL_NESINE: load("dl_nesine.json"),
            dealers.URL_BILYONER_ACTIVE: load("dl_bilyoner_active.json"),
            dealers.URL_BILYONER_RATIO % 375: load("dl_bilyoner_ratio.json"),
            dealers.URL_MISLI: load("dl_misli.json"),
            odds.URL_IDDAA: load("odds_iddaa.json"),
        }
        results = load("op_results.json")
        for rid, payload in results.items():
            self.routes[operator.URL_RESULT % int(rid)] = payload
        for rid in (1537, 1538, 1539):  # no fixture: the API says "not found"
            self.routes[operator.URL_RESULT % rid] = {
                "object": None, "status": 2, "isSucceed": True, "isFailed": False}
        self.routes.update(overrides or {})

    def get(self, url, headers=None, max_bytes=None):
        self.counts[url] += 1
        for key in self.fail:
            if key in url:
                raise HttpError("fake failure for %s" % key)
        if url not in self.routes:
            raise HttpError("HTTP 404 (not in fixtures): %s" % url)
        data = json.dumps(self.routes[url]).encode("utf-8")
        return Response(200, {}, data)

    def get_json(self, url, headers=None, max_bytes=None):
        return self.get(url, headers, max_bytes).json()
