from .registry import Registry

_MISSING = object()


class Dispatcher:
    def __init__(self):
        self._registry = Registry()

    def subscribe(self, pattern=_MISSING, handler=_MISSING, priority=0, *, name=_MISSING):
        """Subscribe handler to pattern; `name=` is the old keyword for `pattern`."""
        if name is not _MISSING:
            if pattern is not _MISSING:
                raise TypeError("pass pattern or name, not both")
            pattern = name
        if pattern is _MISSING or handler is _MISSING:
            raise TypeError("subscribe() needs a pattern and a handler")
        return self._registry.add(pattern, handler, priority)

    def unsubscribe(self, token):
        return self._registry.discard(token)

    def publish(self, event):
        """Call every matching handler (highest priority first); return how many ran."""
        handlers = self._registry.handlers_for(event.name)
        for handler in handlers:
            handler(event)
        return len(handlers)
