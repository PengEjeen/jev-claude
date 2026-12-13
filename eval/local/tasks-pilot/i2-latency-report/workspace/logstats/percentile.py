import math


def percentile(values, p):
    """Nearest-rank percentile (0 < p <= 100) of a non-empty list of numbers."""
    if not values:
        raise ValueError("no values")
    if not 0 < p <= 100:
        raise ValueError("p must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(p / 100.0 * len(ordered))
    return ordered[rank - 1]
