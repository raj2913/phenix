"""Tracing core: @trace decorator, span context manager, background SQLite writer.

Design: instrumentation never blocks the hot path. Spans are enqueued and a
daemon writer thread commits them to a WAL-mode SQLite file.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import functools
import json
import os
import queue
import sqlite3
import threading
import time
import uuid

_SCHEMA = """
CREATE TABLE IF NOT EXISTS spans (
  id TEXT PRIMARY KEY,
  trace_id TEXT NOT NULL,
  parent_id TEXT,
  name TEXT NOT NULL,
  start REAL NOT NULL,
  end REAL NOT NULL,
  duration_ms REAL NOT NULL,
  status TEXT NOT NULL,
  input TEXT,
  output TEXT,
  attrs TEXT
);
CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);
"""

MAX_FIELD = 4000
_STOP = object()


def db_path() -> str:
    return os.environ.get("PHENIX_DB", "phenix_traces.db")


class _Writer:
    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self._started = False
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            threading.Thread(target=self._run, daemon=True).start()
            atexit.register(self.flush)

    def _run(self) -> None:
        conn = sqlite3.connect(db_path())
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(_SCHEMA)
        while True:
            item = self.q.get()
            try:
                if item is _STOP:
                    conn.commit()
                    conn.close()
                    return
                conn.execute(
                    "INSERT OR REPLACE INTO spans VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    item,
                )
                conn.commit()
            finally:
                self.q.task_done()

    def submit(self, row: tuple) -> None:
        self.start()
        self.q.put(row)

    def flush(self) -> None:
        """Block until every enqueued span is committed."""
        if self._started:
            self.q.join()

    def stop(self) -> None:
        if self._started:
            self.q.put(_STOP)
            self.q.join()
            self._started = False


_writer = _Writer()
_current: contextvars.ContextVar = contextvars.ContextVar("phenix_span", default=None)


def _trunc(val: object) -> str:
    s = val if isinstance(val, str) else repr(val)
    return s[:MAX_FIELD]


class SpanHandle:
    """Handed to the `with span(...)` body to attach IO and attributes."""

    def __init__(self) -> None:
        self.attrs: dict = {}
        self.inp: str | None = None
        self.out: str | None = None

    def set(self, **kw: object) -> None:
        self.attrs.update(kw)

    def input(self, val: object) -> None:
        self.inp = _trunc(val)

    def output(self, val: object) -> None:
        self.out = _trunc(val)


@contextlib.contextmanager
def span(name: str, **attrs: object):
    parent = _current.get()
    trace_id = parent[0] if parent else uuid.uuid4().hex[:12]
    sid = uuid.uuid4().hex[:12]
    token = _current.set((trace_id, sid))
    h = SpanHandle()
    h.attrs.update(attrs)
    start = time.time()
    status = "ok"
    try:
        yield h
    except Exception as e:  # noqa: BLE001 - recorded then re-raised
        status = "error"
        h.out = _trunc(f"{type(e).__name__}: {e}")
        raise
    finally:
        end = time.time()
        _current.reset(token)
        _writer.submit(
            (
                sid,
                trace_id,
                parent[1] if parent else None,
                name,
                start,
                end,
                (end - start) * 1000.0,
                status,
                h.inp,
                h.out,
                json.dumps(h.attrs),
            )
        )


def trace(fn=None, *, name: str | None = None):
    """Decorator form. Records args, result, duration, and exceptions."""

    def deco(f):
        @functools.wraps(f)
        def wrapper(*a, **kw):
            with span(name or f.__qualname__) as s:
                s.input(f"args={a!r} kwargs={kw!r}")
                res = f(*a, **kw)
                s.output(res)
                return res

        return wrapper

    return deco(fn) if fn is not None else deco


def flush() -> None:
    _writer.flush()


def current_trace_id() -> str | None:
    cur = _current.get()
    return cur[0] if cur else None


def _reset_for_tests() -> None:
    global _writer
    _writer.stop()
    _writer = _Writer()
