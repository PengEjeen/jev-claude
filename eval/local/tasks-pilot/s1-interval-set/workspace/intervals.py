"""Sets of integers stored as half-open intervals [start, end)."""


class IntervalSet:
    def __init__(self):
        raise NotImplementedError

    def add(self, start, end):
        raise NotImplementedError

    def remove(self, start, end):
        raise NotImplementedError

    def contains(self, x):
        raise NotImplementedError

    def __contains__(self, x):
        raise NotImplementedError

    def intervals(self):
        raise NotImplementedError

    def total_length(self):
        raise NotImplementedError

    def gaps(self, lo, hi):
        raise NotImplementedError
