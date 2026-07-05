"""Runs a small mock LLM pipeline twice (prompt v1 vs v2) so `phenix diff`
has something to show. Mock mode needs no API key; that is the point.
"""
import time

import phenix


def mock_llm(system: str, user: str) -> dict:
    time.sleep(0.02)  # pretend latency
    reply = (
        f"Summary ({'concise' if 'concise' in system else 'detailed'}): "
        f"{user.split('.')[0]}."
    )
    return {"text": reply, "tokens_in": len(system + user) // 4, "tokens_out": len(reply) // 4}


@phenix.trace
def retrieve(query: str) -> str:
    time.sleep(0.01)
    return f"[doc] Token buckets refill at a fixed rate. Query: {query}"


def generate(system: str, context: str) -> str:
    with phenix.span("generate", model="mock-llm-1") as s:
        s.input(f"system={system!r} context={context!r}")
        out = mock_llm(system, context)
        s.set(tokens_in=out["tokens_in"], tokens_out=out["tokens_out"], cost_usd=0.0)
        s.output(out["text"])
        return out["text"]


def run(system: str) -> str:
    with phenix.span("pipeline", prompt_version=system[:20]):
        ctx = retrieve("how do rate limiters work")
        generate(system, ctx)
        return phenix.current_trace_id()


if __name__ == "__main__":
    a = run("You are concise.")
    b = run("You are detailed and thorough.")
    phenix.flush()
    print("ran pipeline twice (prompt v1 vs v2)")
    print(f"trace A: {a}")
    print(f"trace B: {b}")
    print(f"try: phenix ls | phenix diff {a} {b}")
