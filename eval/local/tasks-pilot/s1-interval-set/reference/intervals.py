"""Sets of integers stored as half-open intervals [start, end)."""


def _check(start, end):
    if start > end:
        raise ValueError("start > end: %r > %r" % (start, end))


class IntervalSet:
    def __init__(self):
        self._iv = []

    def add(self, start, end):
        _check(start, end)
        if start == end:
            return
        out = []
        for a, b in self._iv:
            if b < start or a > end:
                out.append((a, b))
            else:
                start = min(start, a)
                end = max(end, b)
        out.append((start, end))
        out.sort()
        self._iv = out

    def remove(self, start, end):
        _check(start, end)
        if start == end:
            return
        out = []
        for a, b in self._iv:
            if b <= start or a >= end:
                out.append((a, b))
                continue
            if a < start:
                out.append((a, start))
            if b > end:
                out.append((end, b))
        self._iv = out

    def contains(self, x):
        return any(a <= x < b for a, b in self._iv)

    def __contains__(self, x):
        return self.contains(x)

    def intervals(self):
        return list(self._iv)

    def total_length(self):
        return sum(b - a for a, b in self._iv)

    def gaps(self, lo, hi):
        _check(lo, hi)
        out = []
        pos = lo
        for a, b in self._iv:
            if b <= pos:
                continue
            if a >= hi:
                break
            if a > pos:
                out.append((pos, a))
            pos = max(pos, b)
        if pos < hi:
            out.append((pos, hi))
        return out
