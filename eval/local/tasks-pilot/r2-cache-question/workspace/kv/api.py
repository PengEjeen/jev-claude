from .cache import ReadCache
from .store import Store


class Service:
    def __init__(self):
        self._store = Store()
        self._cache = ReadCache()

    def get(self, key):
        hit = self._cache.lookup(key)
        if hit is not None:
            return hit
        value = self._store.read(key)
        self._cache.remember(key, value)
        return value

    def put(self, key, value):
        self._store.write(key, value)
        self._cache.forget(key)

    def delete(self, key):
        self._store.remove(key)

    def rename(self, old, new):
        value = self._store.read(old)
        if value is None:
            return False
        self._store.write(new, value)
        self._store.remove(old)
        self._cache.forget(new)
        return True
