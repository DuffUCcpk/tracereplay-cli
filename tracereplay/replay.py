"""Trace loading and bounded replay logic for failed HTTP requests."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator


class TraceError(ValueError):
    """Raised when a JSONL line cannot be interpreted as a trace."""


@dataclass(frozen=True)
class Trace:
    trace_id: str
    method: str
    url: str
    headers: dict = field(default_factory=dict)
    body: str | None = None

    def key(self) -> str:
        return f"{self.method.upper()} {self.url}"


def _require(payload: dict, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise TraceError(f"missing or invalid field: {key}")
    return value.strip()


def parse_trace(payload: dict) -> Trace:
    if not isinstance(payload, dict):
        raise TraceError("trace record must be a JSON object")
    headers = payload.get("headers") or {}
    if not isinstance(headers, dict):
        raise TraceError("headers must be an object")
    body = payload.get("body")
    if body is not None and not isinstance(body, str):
        raise TraceError("body must be a string when present")
    return Trace(
        trace_id=_require(payload, "trace_id"),
        method=_require(payload, "method").upper(),
        url=_require(payload, "url"),
        headers={str(k): str(v) for k, v in headers.items()},
        body=body,
    )


def load_traces(path: Path) -> Iterator[Trace]:
    with path.open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise TraceError(f"line {number}: invalid JSON ({exc.msg})") from exc
            try:
                yield parse_trace(payload)
            except TraceError as exc:
                raise TraceError(f"line {number}: {exc}") from exc


Transport = Callable[[Trace], int]


def backoff_seconds(attempt: int) -> float:
    """Deterministic exponential backoff capped at four seconds."""
    return min(0.25 * (2 ** attempt), 4.0)


@dataclass
class Outcome:
    trace_id: str
    method: str
    url: str
    attempts: int
    status: int | None
    state: str

    def as_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "method": self.method,
            "url": self.url,
            "attempts": self.attempts,
            "status": self.status,
            "state": self.state,
        }


def replay(trace: Trace, transport: Transport, max_retries: int) -> Outcome:
    if max_retries < 0:
        raise ValueError("max_retries must be zero or greater")
    attempts = 0
    status: int | None = None
    for attempt in range(max_retries + 1):
        attempts = attempt + 1
        status = transport(trace)
        if 200 <= status < 400:
            return Outcome(trace.trace_id, trace.method, trace.url, attempts, status, "recovered")
    return Outcome(trace.trace_id, trace.method, trace.url, attempts, status, "failed")


def replay_all(traces: Iterable[Trace], transport: Transport, max_retries: int) -> list[Outcome]:
    return [replay(trace, transport, max_retries) for trace in traces]
