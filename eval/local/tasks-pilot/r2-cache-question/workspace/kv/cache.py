class ReadCache:
    def __init__(self):
        self._seen = {}

    def lookup(self, key):
        return self._seen.get(key)

    def remember(self, key, value):
        if value is not None:
            self._seen[key] = value

    def forget(self, key):
        self._seen.pop(key, None)

    def clear(self):
        self._seen.clear()
