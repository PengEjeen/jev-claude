"""A small cache with a capacity limit and per-entry expiry."""


class TTLCache:
    def __init__(self, capacity, ttl, clock):
        raise NotImplementedError

    def put(self, key, value, ttl=None):
        raise NotImplementedError

    def get(self, key, default=None):
        raise NotImplementedError

    def delete(self, key):
        raise NotImplementedError

    def purge(self):
        raise NotImplementedError

    def __len__(self):
        raise NotImplementedError

    def __contains__(self, key):
        raise NotImplementedError
