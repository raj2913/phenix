# phenix

Local-first LLM observability — traces, diffs, and cost from your terminal.

No hosted platform, no docker-compose, no API key. `pip install`, decorate, look.

## Why

Teams shipping LLM features either pay for a tracing platform or fly blind.
The middle option should be a single SQLite file and a CLI.

## Quickstart

```bash
pip install -e ".[dev]"
python examples/demo.py     # mock LLM pipeline, no keys needed
phenix ls                   # span ledger: duration, tokens, cost
phenix inspect <span-id>    # full prompt/response for one span
phenix diff <trace-a> <trace-b>   # what changed between two runs
```

## Instrument your code

```python
import phenix

@phenix.trace
def retrieve(query): ...

with phenix.span("generate", model="llama-3.1-8b") as s:
    s.input(prompt)
    out = client.chat(prompt)
    s.set(tokens_in=out.usage.in_, tokens_out=out.usage.out, cost_usd=out.cost)
    s.output(out.text)
```

Spans are enqueued and written by a background thread to a WAL-mode SQLite
file (`PHENIX_DB`, default `./phenix_traces.db`) — instrumentation adds no
blocking I/O to the hot path.

## Numbers, with methods

- Instrumentation overhead: run `python bench/overhead.py` — 10,000 traced
  no-op calls, per-call perf_counter deltas, p50/p99 reported net of plain-call
  cost. On the dev container this measured well under the 1 ms p99 target;
  run it on your machine for your number.
- Test suite: `pytest -q` — runs in CI on 3.11 and 3.12.

## Design decisions

- **SQLite over Postgres** — zero-config beats concurrent-writer throughput
  for a one-process-per-app tracer.
- **Queue between decorator and disk** — a hard crash can drop the queue tail;
  in exchange the hot path never touches disk.
- **CLI before UI** — works over SSH on day one.

## Status

v0.1 — decorator, spans, ls/inspect/stats/diff. Next: PyPI release,
`phenix stats --by-model`, cost budgets.
