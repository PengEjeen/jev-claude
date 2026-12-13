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


def apply(root, key, op, value):
    """Set (op "=") or append to (op "+=") the value at a dotted key, in place."""
    parts = _split(key)
    node = root
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    last = parts[-1]
    if op == "=":
        node[last] = value
        return
    current = node.get(last)
    if current is None:
        node[last] = [value]
    elif isinstance(current, dict):
        raise ValueError("cannot append to section %r" % key)
    elif isinstance(current, list):
        node[last] = current + [value]
    else:
        node[last] = [current, value]
