import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from tracereplay.cli import main
from tracereplay.replay import Trace, TraceError, backoff_seconds, load_traces, replay
from tracereplay.replay import Outcome
from tracereplay.store import (
    connect,
    finish_run,
    initialise,
    list_runs,
    record_outcomes,
    run_detail,
    start_run,
)

GOOD = json.dumps({"trace_id": "t-01", "method": "post", "url": "https://api.internal/orders"})


def write_log(directory: Path, lines: list[str]) -> Path:
    path = directory / "failures.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class LoadTracesTest(unittest.TestCase):
    def test_parses_and_uppercases_method(self):
        with tempfile.TemporaryDirectory() as tmp:
            traces = list(load_traces(write_log(Path(tmp), [GOOD])))
        self.assertEqual(traces[0].method, "POST")
        self.assertEqual(traces[0].key(), "POST https://api.internal/orders")

    def test_reports_line_number_for_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TraceError) as ctx:
                list(load_traces(write_log(Path(tmp), ["{not json"])))
        self.assertIn("line 1", str(ctx.exception))

    def test_rejects_missing_url(self):
        record = json.dumps({"trace_id": "t-02", "method": "get"})
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TraceError):
                list(load_traces(write_log(Path(tmp), [record])))


class ReplayTest(unittest.TestCase):
    def test_stops_once_transport_recovers(self):
        calls = []

        def transport(trace):
            calls.append(trace.trace_id)
            return 503 if len(calls) < 3 else 200

        outcome = replay(Trace("t-01", "GET", "https://api.internal/health"), transport, 3)
        self.assertEqual(outcome.attempts, 3)
        self.assertEqual(outcome.state, "recovered")

    def test_exhausts_budget(self):
        outcome = replay(Trace("t-02", "GET", "https://api.internal/health"), lambda _: 500, 2)
        self.assertEqual(outcome.attempts, 3)
        self.assertEqual(outcome.state, "failed")

    def test_backoff_is_capped(self):
        self.assertEqual(backoff_seconds(0), 0.25)
        self.assertEqual(backoff_seconds(10), 4.0)

    def test_negative_budget_rejected(self):
        trace = Trace("t-03", "GET", "https://api.internal/health")
        with self.assertRaises(ValueError):
            replay(trace, lambda _: 200, -1)


class StoreTest(unittest.TestCase):
    def test_round_trip_run(self):
        item = Outcome("t-01", "GET", "https://api.internal/health", 2, 500, "failed")
        with tempfile.TemporaryDirectory() as tmp:
            with closing(connect(Path(tmp) / "runs.db")) as connection:
                initialise(connection)
                run_id = start_run(connection, "failures.jsonl", 2)
                record_outcomes(connection, run_id, [item])
                finish_run(connection, run_id, 0, 1)
                self.assertEqual(list_runs(connection)[0]["failed"], 1)
                detail = run_detail(connection, run_id)
                self.assertIsNone(run_detail(connection, 999))
        self.assertEqual(detail["outcomes"][0]["trace_id"], "t-01")


class CliTest(unittest.TestCase):
    def test_dry_run_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = main([str(write_log(Path(tmp), [GOOD])), "--dry-run", "--max-retries", "1"])
        self.assertEqual(code, 0)

    def test_missing_file_exits_two(self):
        self.assertEqual(main(["does-not-exist.jsonl"]), 2)

    def test_invalid_line_exits_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = main([str(write_log(Path(tmp), ["[]"]))])
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
