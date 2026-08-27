"""Command line entry point for the trace replayer."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from tracereplay.replay import Trace, TraceError, load_traces, replay_all
from tracereplay.store import connect, finish_run, initialise, record_outcomes, start_run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracereplay",
        description="Replay failed HTTP traces from a JSONL log with capped retries.",
    )
    parser.add_argument("logfile", type=Path, help="JSONL file with one trace per line")
    parser.add_argument("--max-retries", type=int, default=2, help="extra attempts after the first call")
    parser.add_argument("--db", type=Path, default=Path("tracereplay.db"), help="SQLite file for runs")
    parser.add_argument("--dry-run", action="store_true", help="print outcomes without writing to the database")
    parser.add_argument("--json", action="store_true", help="emit one JSON object per outcome")
    return parser


def transport(trace: Trace) -> int:
    """Offline stand-in transport: replayed traces are reported as accepted."""
    return 200


def run(args: argparse.Namespace) -> int:
    if args.max_retries < 0:
        print("tracereplay: --max-retries must be zero or greater", file=sys.stderr)
        return 2
    try:
        traces = list(load_traces(args.logfile))
    except FileNotFoundError:
        print(f"tracereplay: no such file: {args.logfile}", file=sys.stderr)
        return 2
    except TraceError as exc:
        print(f"tracereplay: {exc}", file=sys.stderr)
        return 3

    outcomes = replay_all(traces, transport, args.max_retries)
    if args.json:
        for outcome in outcomes:
            print(json.dumps(outcome.as_dict(), sort_keys=True))
    else:
        for outcome in outcomes:
            print(
                f"{outcome.trace_id} {outcome.method} {outcome.url} "
                f"attempts={outcome.attempts} state={outcome.state}"
            )

    recovered = sum(1 for outcome in outcomes if outcome.state == "recovered")
    failed = len(outcomes) - recovered
    if args.dry_run:
        print(f"dry-run: {len(outcomes)} traces, {failed} still failing", file=sys.stderr)
        return 0

    with closing(connect(args.db)) as connection:
        initialise(connection)
        run_id = start_run(connection, str(args.logfile), args.max_retries)
        record_outcomes(connection, run_id, outcomes)
        finish_run(connection, run_id, recovered, failed)
    print(f"run {run_id}: recovered={recovered} failed={failed}", file=sys.stderr)
    return 0 if failed == 0 else 1


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
