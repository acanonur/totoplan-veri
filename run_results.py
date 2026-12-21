#!/usr/bin/env python3
"""Entry point: python3 run_results.py --state data/state.json --out site

Builds <out>/v1/results.json. Reads the state, never writes it.
Works with `python3 -I`: it adds its own directory to sys.path.
Exit codes: 0 ok (changed or not, also when a source failed), 2 the built
document was invalid (the old one stays).
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from datetime import datetime, timezone  # noqa: E402

from totoplan_data import results_run  # noqa: E402
from totoplan_data.http import Client  # noqa: E402
from totoplan_data.timeutil import parse_z  # noqa: E402

TIMEOUT_S = 10  # the workflow step has 2 minutes for at most 10 requests


def parse_args(argv):
    p = argparse.ArgumentParser(description="Build results.json")
    p.add_argument("--state", default=os.path.join(HERE, "data", "state.json"))
    p.add_argument("--out", default=os.path.join(HERE, "site"))
    p.add_argument("--force", action="store_true",
                   help="ask the sources for everything open and publish")
    p.add_argument("--now", help="override the clock (ISO UTC), for tests")
    p.add_argument("--max-requests-per-host", type=int, default=6)
    return p.parse_args(argv)


def write_github_output(changed):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("changed=%s\n" % ("true" if changed else "false"))


def main(argv=None, client=None):
    args = parse_args(argv)
    now = parse_z(args.now) if args.now else datetime.now(timezone.utc)
    client = client or Client(timeout=TIMEOUT_S, max_per_host=args.max_requests_per_host)
    res = results_run.run_results(
        client=client, now=now, state_path=args.state, out_dir=args.out, force=args.force)
    for line in res.report.lines():
        print(line)
    counts = getattr(client, "requests_by_host", None)
    if counts:
        print("requests: " + ", ".join("%s=%d" % kv for kv in sorted(counts.items())))
    else:
        print("requests: none")
    print("results: %s (changed=%s, exit=%d)" % (res.message, res.changed, res.exit_code))
    write_github_output(res.changed)
    return res.exit_code


if __name__ == "__main__":
    sys.exit(main())
