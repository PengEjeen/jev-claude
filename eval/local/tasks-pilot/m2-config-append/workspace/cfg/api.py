from .merge import deep_merge
from .nesting import nest
from .parser import parse


def load(*layers):
    """Parse each layer (a text) and merge them; later layers win."""
    merged = {}
    for text in layers:
        merged = deep_merge(merged, nest(parse(text)))
    return merged
