"""Measure @trace overhead on a no-op function.

Method: N traced calls vs N plain calls, perf_counter delta per call,
report p50/p99 of the traced-call cost minus plain-call median.
"""
import statistics
import time

import phenix

N = 10_000


def plain():
    return 1


@phenix.trace
def traced():
    return 1


def timeit(fn):
    out = []
    for _ in range(N):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return sorted(out)


if __name__ == "__main__":
    base = timeit(plain)
    hot = timeit(traced)
    phenix.flush()
    base_p50 = statistics.median(base)
    p50 = statistics.median(hot) - base_p50
    p99 = hot[int(N * 0.99)] - base_p50
    print(f"n={N} traced no-op calls")
    print(f"overhead p50: {p50:.4f} ms")
    print(f"overhead p99: {p99:.4f} ms")
