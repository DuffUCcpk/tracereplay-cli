# tracereplay-cli

Replays failed HTTP traces recorded in JSONL and keeps every attempt in a
SQLite database, so a rerun can be compared with the one before it. Retries
are capped per trace; a trace that never leaves the failure range is reported
instead of being retried forever.

## Quick start

```
python -m tracereplay.cli failures.jsonl --max-retries 2 --db runs.db
```

From a checkout, install the entry point with `pip install -e .`:

```
git clone https://github.com/DuffUCcpk/tracereplay-cli
cd tracereplay-cli && pip install -e . && tracereplay failures.jsonl --max-retries 2
```

## Flags

| flag | default | effect |
| --- | --- | --- |
| `logfile` | required | JSONL file, one trace object per line |
| `--max-retries` | `2` | extra attempts after the first failed call |
| `--db` | `tracereplay.db` | SQLite file holding runs and outcomes |
| `--dry-run` | off | print outcomes, write nothing to the database |
| `--json` | off | emit one JSON object per outcome on stdout |

## Exit codes

| code | meaning |
| --- | --- |
| `0` | every trace recovered, or `--dry-run` completed |
| `1` | at least one trace exhausted its retry budget |
| `2` | bad arguments or unreadable logfile |
| `3` | a JSONL line failed validation |

## Sample input and output

`failures.jsonl`:

```
{"trace_id":"t-01","method":"post","url":"https://api.internal/orders","headers":{"accept":"application/json"}}
{"trace_id":"t-02","method":"get","url":"https://api.internal/orders/42"}
```

```
$ python -m tracereplay.cli failures.jsonl --max-retries 2 --json
{"attempts": 1, "method": "POST", "state": "recovered", "status": 200, "trace_id": "t-01", "url": "https://api.internal/orders"}
{"attempts": 1, "method": "GET", "state": "recovered", "status": 200, "trace_id": "t-02", "url": "https://api.internal/orders/42"}
run 1: recovered=2 failed=0
```

## Storage layout

Two tables are created on first write: `runs` keeps the source path, retry
budget and totals, `outcomes` keeps one row per trace with the attempt count,
last status and final state. Inspect a run with
`sqlite3 runs.db "select * from runs"`.

## Tests

```
python -m unittest discover -s tests -v
```
