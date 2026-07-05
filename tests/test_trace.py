import sqlite3

import pytest

import phenix
from phenix import core


@pytest.fixture()
def db(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    monkeypatch.setenv("PHENIX_DB", str(path))
    core._reset_for_tests()
    yield path
    core._reset_for_tests()


def rows(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT * FROM spans ORDER BY start").fetchall()


def test_decorator_writes_ok_span(db):
    @phenix.trace
    def add(a, b):
        return a + b

    assert add(2, 3) == 5
    phenix.flush()
    (r,) = rows(db)
    assert r["name"].endswith("add")
    assert r["status"] == "ok"
    assert "5" in r["output"]
    assert r["duration_ms"] >= 0


def test_exception_recorded_and_reraised(db):
    @phenix.trace
    def boom():
        raise ValueError("nope")

    with pytest.raises(ValueError):
        boom()
    phenix.flush()
    (r,) = rows(db)
    assert r["status"] == "error"
    assert "ValueError: nope" in r["output"]


def test_nested_spans_share_trace_and_link_parent(db):
    with phenix.span("parent") as p:
        p.set(kind="outer")
        with phenix.span("child"):
            pass
    phenix.flush()
    got = {r["name"]: r for r in rows(db)}
    assert got["child"]["trace_id"] == got["parent"]["trace_id"]
    assert got["child"]["parent_id"] == got["parent"]["id"]
    assert got["parent"]["parent_id"] is None


def test_long_output_truncated(db):
    @phenix.trace
    def big():
        return "x" * 100_000

    big()
    phenix.flush()
    (r,) = rows(db)
    assert len(r["output"]) <= core.MAX_FIELD
