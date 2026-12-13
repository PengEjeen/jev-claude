def parse_ops(text):
    """Return (key, op, value) triples; op is "=" or "+=".

    Blank lines and lines starting with # are skipped. Only the first = splits
    a line, so values may contain =.
    """
    triples = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError("line %d: expected key = value" % number)
        key, value = line.split("=", 1)
        op = "="
        if key.endswith("+"):
            op = "+="
            key = key[:-1]
        key = key.strip()
        if not key:
            raise ValueError("line %d: empty key" % number)
        triples.append((key, op, value.strip()))
    return triples


def parse(text):
    """Return the (key, value) pairs of `key = value` lines (see parse_ops)."""
    return [(key, value) for key, _, value in parse_ops(text)]
