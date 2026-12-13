def _split(key):
    parts = key.split(".")
    if any(not p.strip() for p in parts):
        raise ValueError("bad key %r" % key)
    return [p.strip() for p in parts]


def nest(pairs):
    """Build a nested dict from (dotted_key, value) pairs; later pairs win."""
    root = {}
    for key, value in pairs:
        parts = _split(key)
        node = root
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
    return root
