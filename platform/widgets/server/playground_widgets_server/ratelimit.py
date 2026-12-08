"""Sliding one-minute request counters for the public API (in memory: the server is one process)."""

from __future__ import annotations

import time

MAX_KEYS = 20000      # viewers come and go: past this, forget counters with no hit in the last minute
buckets: dict[str, list[float]] = {}


def wait(key: str, limit: int, now: float | None = None) -> float:
    """0 and the request is counted, or the seconds until the counter has room."""
    now = time.time() if now is None else now
    hits = [t for t in buckets.get(key, []) if now - t < 60]
    if len(hits) >= limit:
        buckets[key] = hits
        return max(1.0, 60 - (now - hits[0]))
    hits.append(now)
    buckets[key] = hits
    if len(buckets) > MAX_KEYS:
        for k in [k for k, v in buckets.items() if not v or now - v[-1] >= 60]:
            del buckets[k]
    return 0.0
