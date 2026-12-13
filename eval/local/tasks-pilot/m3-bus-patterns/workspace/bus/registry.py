class Registry:
    def __init__(self):
        self._subs = []  # (name, handler) in subscription order

    def add(self, name, handler):
        self._subs.append((name, handler))

    def remove(self, name, handler):
        """Remove the first matching subscription; True if one was removed."""
        for i, sub in enumerate(self._subs):
            if sub == (name, handler):
                del self._subs[i]
                return True
        return False

    def handlers_for(self, name):
        return [h for n, h in self._subs if n == name]
