"""Plain-text table formatting."""


def format_table(headers, rows):
    widths = [max(len(str(c)) for c in col) for col in zip(*rows)]
    lines = [" | ".join(str(h).ljust(w) for h, w in zip(headers, widths))]
    lines.append("-+-".join("-" * w for w in widths))
    for row in rows:
        lines.append(" | ".join(str(c).ljust(w) for c, w in zip(row, widths)))
    return "\n".join(lines)
