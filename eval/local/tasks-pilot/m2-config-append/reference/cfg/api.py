from .merge import deep_merge
from .nesting import apply, nest
from .parser import parse_ops


def load(*layers):
    """Parse each layer (a text) and apply it in order; later layers win.

    A layer without any += line is merged exactly as before (nest + deep_merge).
    A layer with += lines is applied line by line to the configuration so far.
    """
    merged = {}
    for text in layers:
        ops = parse_ops(text)
        if any(op == "+=" for _, op, _ in ops):
            for key, op, value in ops:
                apply(merged, key, op, value)
        else:
            merged = deep_merge(merged, nest([(k, v) for k, _, v in ops]))
    return merged
