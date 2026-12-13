def parse(text):
    """Return the (key, value) pairs of `key = value` lines.

    Blank lines and lines starting with # are skipped. Only the first = splits
    a line, so values may contain =.
    """
    pairs = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError("line %d: expected key = value" % number)
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError("line %d: empty key" % number)
        pairs.append((key, value.strip()))
    return pairs
