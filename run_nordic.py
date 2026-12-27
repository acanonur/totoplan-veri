#!/usr/bin/env python3
"""Entry point: python3 run_nordic.py --out site --state data/nordic/state.json

Builds <out>/{no,fi}/v1/{coupons,results}.json (see nordic/README.md). Works
with `python3 -I`. Exit codes: 0 ok (changed or not, also when a source
failed), 2 a file could not be built validly (the old one stays).
"""

import argparse
import copy
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from datetime import datetime, timezone  # noqa: E402

from nordic_data import config, run, state as state_mod  # noqa: E402
from totoplan_data.http import Client  # noqa: E402
from totoplan_data.report import Report  # noqa: E402
from totoplan_data.timeutil import parse_z  # noqa: E402

USER_AGENT = "coupon-data-job/1.0"
TIMEOUT_S = 10
MAX_PER_HOST = {"no": 3, "fi": 7}


def parse_args(argv):
    p = argparse.ArgumentParser(description="Build the files for Norway and Finland")
    p.add_argument("--out", default=os.path.join(HERE, "site"))
    p.add_argument("--state", default=os.path.join(HERE, "data", "nordic", "state.json"))
    p.add_argument("--config", default=os.path.join(HERE, "nordic", "config.json"),
                   help="typed rounds are read from the folder manual/ beside it")
    p.add_argument("--countries", default="no,fi")
    p.add_argument("--force", action="store_true", help="ignore the gating intervals")
    p.add_argument("--now", help="override the clock (ISO UTC), for tests")
    return p.parse_args(argv)


def main(argv=None, client=None):
    args = parse_args(argv)
    now = parse_z(args.now) if args.now else datetime.now(timezone.utc)
    now = now.replace(microsecond=0)
    report = Report()
    code, changed, requests = 0, False, []
    try:
        conf = config.load(args.config)
    except ValueError as exc:
        report.warn("the config is not readable, nothing is done: %s" % exc)
        conf, code = {}, 2
    st = state_mod.load(args.state)
    before = copy.deepcopy(st)
    manual_dir = os.path.join(os.path.dirname(os.path.abspath(args.config)), "manual")
    for country in [c.strip() for c in args.countries.split(",") if c.strip()]:
        if country not in conf:
            report.info("%s: not in the config, nothing done" % country)
            continue
        http = client or Client(timeout=TIMEOUT_S, user_agent=USER_AGENT,
                                max_per_host=MAX_PER_HOST.get(country))
        try:
            result, wrote = run.run_country(country, conf[country], st, http, now, args.out,
                                            manual_dir, args.force, report)
        except Exception:           # a fault in one country must not stop the other
            traceback.print_exc()
            report.warn("%s: the run failed" % country)
            result, wrote = 2, False
        code, changed = max(code, result), changed or wrote
        requests += ["%s=%d" % kv for kv in getattr(http, "requests_by_host", {}).items()]
    if st != before:
        state_mod.save(args.state, st)
    for line in report.lines():
        print(line)
    if requests:
        print("requests: " + ", ".join(requests))
    print("result: changed=%s, exit=%d" % (changed, code))
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("changed=%s\n" % ("true" if changed else "false"))
    return code


if __name__ == "__main__":
    sys.exit(main())
