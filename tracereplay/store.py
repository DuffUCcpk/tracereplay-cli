"""SQLite persistence for replay runs and per-trace outcomes."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    max_retries INTEGER NOT NULL,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    recovered INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS outcomes (
    outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    trace_id TEXT NOT NULL,
    method TEXT NOT NULL,
    url TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    status INTEGER,
    state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outcomes_run ON outcomes(run_id);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialise(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)
    connection.commit()


def start_run(connection: sqlite3.Connection, source: str, max_retries: int) -> int:
    cursor = connection.execute(
        "INSERT INTO runs (source, max_retries) VALUES (?, ?)",
        (source, max_retries),
    )
    connection.commit()
    return int(cursor.lastrowid)


def record_outcomes(connection: sqlite3.Connection, run_id: int, outcomes: Iterable) -> None:
    rows = [
        (run_id, item.trace_id, item.method, item.url, item.attempts, item.status, item.state)
        for item in outcomes
    ]
    connection.executemany(
        "INSERT INTO outcomes (run_id, trace_id, method, url, attempts, status, state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    connection.commit()


def finish_run(connection: sqlite3.Connection, run_id: int, recovered: int, failed: int) -> None:
    connection.execute(
        "UPDATE runs SET recovered = ?, failed = ? WHERE run_id = ?",
        (recovered, failed, run_id),
    )
    connection.commit()


def list_runs(connection: sqlite3.Connection, limit: int = 20) -> list[dict]:
    cursor = connection.execute(
        "SELECT run_id, source, max_retries, started_at, recovered, failed "
        "FROM runs ORDER BY run_id DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in cursor.fetchall()]


def run_detail(connection: sqlite3.Connection, run_id: int) -> dict | None:
    row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    outcomes = connection.execute(
        "SELECT trace_id, method, url, attempts, status, state "
        "FROM outcomes WHERE run_id = ? ORDER BY outcome_id",
        (run_id,),
    ).fetchall()
    payload = dict(row)
    payload["outcomes"] = [dict(item) for item in outcomes]
    return payload
