"""A small cache with a capacity limit and per-entry expiry."""
from collections import OrderedDict


def _check_ttl(ttl):
    # Written as "not (ttl > 0)" so that NaN, which compares false to everything, fails.
    if isinstance(ttl, bool) or not (ttl > 0):
        raise ValueError("ttl must be a number > 0")
    return ttl


class TTLCache:
    def __init__(self, capacity, ttl, clock):
        if isinstance(capacity, bool) or not (capacity >= 1):
            raise ValueError("capacity must be a number >= 1")
        _check_ttl(ttl)
        self._capacity = capacity
        self._ttl = ttl
        self._clock = clock
        self._data = OrderedDict()  # key -> (value, expires_at), LRU first

    def _live(self, key):
        entry = self._data.get(key)
        if entry is None:
            return None
        if self._clock() >= entry[1]:
            del self._data[key]
            return None
        return entry

    def put(self, key, value, ttl=None):
        life = self._ttl if ttl is None else _check_ttl(ttl)
        now = self._clock()
        if key in self._data:
            del self._data[key]
        elif len(self._data) >= self._capacity:
            self.purge()
            while len(self._data) >= self._capacity:
                self._data.popitem(last=False)
        self._data[key] = (value, now + life)

    def get(self, key, default=None):
        entry = self._live(key)
        if entry is None:
            return default
        self._data.move_to_end(key)
        return entry[0]

    def delete(self, key):
        if self._live(key) is None:
            return False
        del self._data[key]
        return True

    def purge(self):
        now = self._clock()
        dead = [k for k, (_, exp) in self._data.items() if now >= exp]
        for k in dead:
            del self._data[k]
        return len(dead)

    def __len__(self):
        self.purge()
        return len(self._data)

    def __contains__(self, key):
        return self._live(key) is not None
