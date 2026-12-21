from .registry import Registry


class Dispatcher:
    def __init__(self):
        self._registry = Registry()

    def subscribe(self, name, handler):
        self._registry.add(name, handler)

    def publish(self, event):
        """Call every handler subscribed to event.name; return how many ran."""
        handlers = self._registry.handlers_for(event.name)
        for handler in handlers:
            handler(event)
        return len(handlers)
