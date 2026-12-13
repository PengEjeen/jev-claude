def render(stats):
    """Text table for a {path: Stats} mapping."""
    lines = ["%-10s %5s %8s %8s %8s %6s" % ("path", "count", "p50", "p95", "max", "errors")]
    for path in sorted(stats):
        s = stats[path]
        lines.append("%-10s %5d %8.1f %8.1f %8.1f %6d" % (s.path, s.count, s.p50, s.p95, s.max_ms, s.errors))
    return "\n".join(lines)
