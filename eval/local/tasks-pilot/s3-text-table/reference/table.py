"""Plain-text table formatting."""


def _cell(value, limit):
    text = "" if value is None else str(value)
    if "\n" in text or "\r" in text:
        raise ValueError("cell contains a line break")
    if limit is not None and len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


def _pad(text, width, mode):
    if mode == "r":
        return text.rjust(width)
    if mode == "c":
        left = (width - len(text)) // 2
        return " " * left + text + " " * (width - len(text) - left)
    return text.ljust(width)


def format_table(headers, rows, align="", max_col_width=None):
    n = len(headers)
    if n == 0:
        raise ValueError("no columns")
    if max_col_width is not None and max_col_width < 3:
        raise ValueError("max_col_width must be at least 3")
    if len(align) > n or any(ch not in "lrc" for ch in align):
        raise ValueError("bad align %r" % align)
    modes = [align[i] if i < len(align) else "l" for i in range(n)]
    head = [_cell(h, max_col_width) for h in headers]
    body = []
    for row in rows:
        row = list(row)
        if len(row) > n:
            raise ValueError("row has too many cells")
        row += [None] * (n - len(row))
        body.append([_cell(c, max_col_width) for c in row])
    widths = [max([len(head[i])] + [len(r[i]) for r in body]) for i in range(n)]
    lines = [" | ".join(_pad(head[i], widths[i], modes[i]) for i in range(n)).rstrip()]
    lines.append("-+-".join("-" * w for w in widths))
    for r in body:
        lines.append(" | ".join(_pad(r[i], widths[i], modes[i]) for i in range(n)).rstrip())
    return "\n".join(lines)
