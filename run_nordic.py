#!/usr/bin/env python3
"""Entry point: python3 run_nordic.py --out site --state data/nordic/state.json

Builds <out>/{no,fi}/v1/{coupons,results}.json (see nordic/README.md). Works
with `python3 -I`. Exit codes: 0 ok (changed or not, also when a source
failed), 2 a file could not be built validly (the old one stays), the config
could not be read (both countries are off then) or a file with typed rounds could
not be read (everything else is still written).

It runs in the job that publishes the Turkish files. So a source that hangs may
not hold it up for long, nothing it prints may look like a command to the job, and
nothing it leaves behind may be too big to be pushed with them.
"""

import argparse
import copy
import json
import os
import re
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from datetime import datetime, timezone  # noqa: E402

from nordic_data import config, run, state as state_mod  # noqa: E402
from totoplan_data.http import Client, HttpError  # noqa: E402
from totoplan_data.report import Report  # noqa: E402
from totoplan_data.timeutil import parse_z  # noqa: E402

USER_AGENT = "coupon-data-job/1.0"
TIMEOUT_S = 10
MAX_PER_HOST = {"no": 3, "fi": 7}
REQUESTS_S = 30                     # for all requests of a country together
MAX_LINES, MAX_CHARS = 200, 300     # of the log
MAX_STATE = 2_000_000               # characters; the coupons of 5 weeks need about a tenth


class TimedClient(Client):
    """A client that gives up after some seconds, whatever the other side does.

    The timeout of a socket starts again with every byte, and a name look-up has none. So
    each request runs in a thread of its own, which is left behind when the time is up.
    """

    def __init__(self, seconds, **kwargs):
        super().__init__(**kwargs)
        self.end = time.monotonic() + seconds

    def get(self, url, headers=None, max_bytes=None):
        left = self.end - time.monotonic()
        if left <= 0:
            raise HttpError("not asked, the time for requests is used up")
        got = []

        def ask():
            try:
                got.append((super(TimedClient, self).get(url, headers, max_bytes), None))
            except Exception as exc:
                got.append((None, exc))

        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        thread.join(left)
        if not got:
            raise HttpError("no answer before the time for requests was used up")
        answer, error = got[0]
        if error is not None:
            raise error
        return answer


def plain(line):
    """One short line without a command for the job (::name:: or ##[name]).

    Texts of a source end up in the log. A command in them could for example hide the
    word "true", and then the job would not see that there is something to publish.
    """
    line = "".join(c if c.isprintable() else " " for c in line)
    line = re.sub(r":(?=:)", ": ", line).replace("##[", "## [")
    return line if len(line) <= MAX_CHARS else line[:MAX_CHARS] + "..."


def say(lines):
    for line in lines[:MAX_LINES]:
        print(plain(line))
    if len(lines) > MAX_LINES:
        print("... and %d more lines" % (len(lines) - MAX_LINES))


def show(lines):
    """What was typed and what is wrong, on the page of the run in GitHub: whoever typed a
    round sees there what was understood, without a look into the log."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    lines = [plain(line) for line in lines if ": typed" in line or "WARNING" in line]
    if not path or not lines:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("### Norway and Finland\n\n~~~\n%s\n~~~\n" % "\n".join(lines[:MAX_LINES]))
    except OSError as exc:          # the files are written; the job must still hear about them
        say(["the page of the run could not be written: %s" % exc])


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
    except Exception as exc:
        # The config is the emergency switch. Whoever breaks it while switching a country off
        # must not leave the data on.
        report.warn("the config is not readable, so both countries are off: %s" % exc)
        conf, code = {c: {"data": "off"} for c in config.SOURCES}, 2
    st = state_mod.load(args.state)
    before = copy.deepcopy(st)
    manual_dir = os.path.join(os.path.dirname(os.path.abspath(args.config)), "manual")
    for country in [c.strip() for c in args.countries.split(",") if c.strip()]:
        if country not in conf:
            report.info("%s: not in the config, nothing done" % country)
            continue
        http = client or TimedClient(REQUESTS_S, timeout=TIMEOUT_S, user_agent=USER_AGENT,
                                     max_per_host=MAX_PER_HOST.get(country))
        try:
            result, wrote = run.run_country(country, conf[country], st, http, now, args.out,
                                            manual_dir, args.force, report)
        except Exception:           # a fault in one country must not stop the other
            say(traceback.format_exc().splitlines())
            report.warn("%s: the run failed" % country)
            result, wrote = 2, False
        code, changed = max(code, result), changed or wrote
        requests += ["%s=%d" % kv for kv in getattr(http, "requests_by_host", {}).items()]
    if st != before:
        if len(json.dumps(st)) <= MAX_STATE:
            state_mod.save(args.state, st)
        else:
            # It is pushed together with the Turkish files, and GitHub refuses a push with a huge
            # file. The published files have a limit of their own (nordic_data/validate.py).
            report.warn("the state is far too big, so the old one stays")
            code = 2
    say(report.lines())
    show(report.lines())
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
