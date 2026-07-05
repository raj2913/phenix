"""phenix CLI: ls, inspect, stats, diff."""
from __future__ import annotations

import difflib
import json
import sqlite3
import sys

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .core import db_path

app = typer.Typer(no_args_is_help=True, add_completion=False)
console = Console()


def _conn() -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.OperationalError:
        console.print(f"no trace db at {db_path()} — run something traced first")
        raise typer.Exit(1)


def _tok(attrs: str | None, key: str) -> str:
    if not attrs:
        return "-"
    v = json.loads(attrs).get(key)
    return str(v) if v is not None else "-"


@app.command()
def ls(limit: int = typer.Option(15, help="rows to show")) -> None:
    """Recent spans: duration, tokens, cost."""
    rows = _conn().execute(
        "SELECT * FROM spans ORDER BY start DESC LIMIT ?", (limit,)
    ).fetchall()
    t = Table(title=f"phenix — last {len(rows)} spans")
    for col in ("span", "trace", "name", "ms", "status", "tok_in", "tok_out", "cost_usd"):
        t.add_column(col)
    for r in rows:
        t.add_row(
            r["id"][:8],
            r["trace_id"][:8],
            r["name"],
            f"{r['duration_ms']:.1f}",
            r["status"],
            _tok(r["attrs"], "tokens_in"),
            _tok(r["attrs"], "tokens_out"),
            _tok(r["attrs"], "cost_usd"),
        )
    console.print(t)


@app.command()
def inspect(span_id: str) -> None:
    """Full prompt/response and attributes for one span."""
    r = _conn().execute(
        "SELECT * FROM spans WHERE id LIKE ?", (span_id + "%",)
    ).fetchone()
    if not r:
        console.print(f"no span matching {span_id!r}")
        raise typer.Exit(1)
    body = (
        f"name: {r['name']}\n"
        f"trace: {r['trace_id']}  parent: {r['parent_id'] or '-'}\n"
        f"duration: {r['duration_ms']:.1f} ms  status: {r['status']}\n"
        f"attrs: {r['attrs']}\n\n"
        f"input:\n{r['input'] or '-'}\n\n"
        f"output:\n{r['output'] or '-'}"
    )
    console.print(Panel(body, title=f"span {r['id']}"))


@app.command()
def stats() -> None:
    """Aggregates by span name."""
    rows = _conn().execute(
        """SELECT name, COUNT(*) n, AVG(duration_ms) avg_ms, MAX(duration_ms) max_ms
           FROM spans GROUP BY name ORDER BY n DESC"""
    ).fetchall()
    t = Table(title="phenix — span stats")
    for col in ("name", "count", "avg_ms", "max_ms"):
        t.add_column(col)
    for r in rows:
        t.add_row(r["name"], str(r["n"]), f"{r['avg_ms']:.1f}", f"{r['max_ms']:.1f}")
    console.print(t)


@app.command()
def diff(trace_a: str, trace_b: str) -> None:
    """Unified diff of span outputs between two traces, paired by name order."""
    conn = _conn()

    def spans_of(tid: str):
        return conn.execute(
            "SELECT * FROM spans WHERE trace_id LIKE ? ORDER BY start", (tid + "%",)
        ).fetchall()

    a, b = spans_of(trace_a), spans_of(trace_b)
    if not a or not b:
        console.print("one or both traces not found")
        raise typer.Exit(1)
    for sa, sb in zip(a, b):
        if sa["name"] != sb["name"]:
            console.print(f"~ structure differs: {sa['name']} vs {sb['name']}")
            continue
        out_a = (sa["output"] or "").splitlines()
        out_b = (sb["output"] or "").splitlines()
        lines = list(
            difflib.unified_diff(out_a, out_b, f"a/{sa['name']}", f"b/{sb['name']}", lineterm="")
        )
        if not lines:
            console.print(f"= {sa['name']}: identical ({sa['duration_ms']:.0f}ms -> {sb['duration_ms']:.0f}ms)")
            continue
        for ln in lines:
            style = "green" if ln.startswith("+") else "red" if ln.startswith("-") else None
            console.print(ln, style=style, highlight=False)


def main() -> None:
    app()


if __name__ == "__main__":
    sys.exit(main())
