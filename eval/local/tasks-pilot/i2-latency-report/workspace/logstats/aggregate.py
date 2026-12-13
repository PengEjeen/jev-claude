from dataclasses import dataclass

from .percentile import percentile


@dataclass(frozen=True)
class Stats:
    path: str
    count: int
    p50: float
    p95: float
    max_ms: float
    errors: int


def by_path(records):
    """{path: Stats}, keys sorted."""
    grouped = {}
    for r in records:
        grouped.setdefault(r.path, []).append(r)
    out = {}
    for path in sorted(grouped):
        rs = grouped[path]
        times = [r.ms for r in rs]
        out[path] = Stats(path, len(rs), percentile(times, 50), percentile(times, 95),
                          max(times), sum(1 for r in rs if r.status >= 500))
    return out
