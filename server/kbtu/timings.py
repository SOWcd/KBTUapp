"""Per-worker API latency histograms: route templates only, never URLs or request data."""
from __future__ import annotations

from bisect import bisect_left
import logging
import math

log = logging.getLogger("uvicorn.error")  # uvicorn configures this logger even with access logs disabled
EVERY = 60
# Upper bounds in milliseconds, at most 10% above a sample (0.1 ms resolution at the bottom).
BOUNDS = tuple(0.1 * 1.1 ** i for i in range(141))


class Timings:
    """One fixed histogram per registered method/template, updated on the event loop without I/O or locks.

    Measures dependency/body handling through response serialization, including failed requests. Excludes
    routing, compression and sending the response. Counts and percentiles cover the same reporting interval.
    ponytail: one worker's interval, lost on a crash; combine histogram buckets if a cross-worker report is needed.
    """

    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], list[int]] = {}

    def record(self, method: str, template: str, seconds: float) -> None:
        if not template.startswith("/api/") or template in ("/api/slots", "/api/live"):  # a line a minute would time a visit to the psychologist; live waits by design
            return
        bucket = bisect_left(BOUNDS, max(0, seconds * 1000))
        key = method, template
        counts = self.routes.get(key)
        if counts is None:
            counts = self.routes[key] = [0] * (len(BOUNDS) + 1)
        counts[bucket] += 1

    def flush(self) -> list[dict]:
        routes, self.routes = self.routes, {}
        out = []
        for (method, template), counts in routes.items():
            total = sum(counts)

            def percentile(fraction: float):
                rank, seen = math.ceil(total * fraction), 0
                for i, n in enumerate(counts):
                    seen += n
                    if seen >= rank:
                        return round(BOUNDS[i], 3) if i < len(BOUNDS) else "overflow"

            row = {"method": method, "route": template, "count": total,
                   "p50_ms": percentile(.5), "p95_ms": percentile(.95)}
            log.info("api_timing method=%s route=%s count=%d p50_ms=%s p95_ms=%s",
                     method, template, total, row["p50_ms"], row["p95_ms"])
            out.append(row)
        return out
