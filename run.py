#!/usr/bin/env python3
"""Entry point: python3 run.py --state data/state.json --out site --archive data/archive

Works with `python3 -I`: it adds its own directory to sys.path.
Exit codes: 0 ok (changed or not), 1 operator failed and nothing to keep,
2 the built document was invalid (the old one stays).
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from datetime import datetime, timezone  # noqa: E402

from totoplan_data import pipeline, state as state_mod  # noqa: E402
from totoplan_data.http import Client  # noqa: E402
from totoplan_data.teammap import TeamMap  # noqa: E402
from totoplan_data.timeutil import parse_z  # noqa: E402


def parse_args(argv):
    p = argparse.ArgumentParser(description="Build bulten.json")
    p.add_argument("--state", default=os.path.join(HERE, "data", "state.json"))
    p.add_argument("--out", default=os.path.join(HERE, "site"))
    p.add_argument("--archive", default=os.path.join(HERE, "data", "archive"))
    p.add_argument("--team-map", default=os.path.join(HERE, "team_map.json"))
    p.add_argument("--force", action="store_true", help="ignore the gating interval")
    p.add_argument("--now", help="override the clock (ISO UTC), for tests")
    p.add_argument("--max-requests-per-host", type=int, default=60)
    return p.parse_args(argv)


def write_github_output(changed):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("changed=%s\n" % ("true" if changed else "false"))


def main(argv=None, client=None):
    args = parse_args(argv)
    now = parse_z(args.now) if args.now else datetime.now(timezone.utc)
    st = state_mod.load(args.state)
    teammap = TeamMap.load(args.team_map)
    client = client or Client(max_per_host=args.max_requests_per_host)
    res = pipeline.run_pipeline(
        client=client, now=now, state=st, out_dir=args.out, archive_dir=args.archive,
        teammap=teammap, env=dict(os.environ), force=args.force)
    for line in res.report.lines():
        print(line)
    counts = getattr(client, "requests_by_host", None)
    if counts:
        print("requests: " + ", ".join("%s=%d" % kv for kv in sorted(counts.items())))
    print("result: %s (changed=%s, exit=%d)" % (res.message, res.changed, res.exit_code))
    if res.ran and res.exit_code == 0:
        state_mod.save(args.state, st)
    write_github_output(res.changed)
    return res.exit_code


if __name__ == "__main__":
    sys.exit(main())
