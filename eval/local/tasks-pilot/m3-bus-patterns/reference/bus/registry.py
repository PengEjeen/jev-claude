import itertools

from .patterns import matches, validate

_TOKENS = itertools.count(1)  # shared, so a token is never reused by another registry


class Registry:
    def __init__(self):
        self._subs = []  # [token, pattern, handler, priority], in subscription order

    def add(self, name, handler, priority=0):
        validate(name)
        token = next(_TOKENS)
        self._subs.append([token, name, handler, priority])
        return token

    def remove(self, name, handler):
        """Remove the first matching subscription; True if one was removed."""
        for i, sub in enumerate(self._subs):
            if sub[1] == name and sub[2] == handler:
                del self._subs[i]
                return True
        return False

    def discard(self, token):
        for i, sub in enumerate(self._subs):
            if sub[0] == token:
                del self._subs[i]
                return True
        return False

    def handlers_for(self, name):
        hits = [s for s in self._subs if matches(s[1], name)]
        hits.sort(key=lambda s: (-s[3], s[0]))
        return [s[2] for s in hits]
