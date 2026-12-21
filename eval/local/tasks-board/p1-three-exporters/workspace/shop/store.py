class OrderStore:
    def __init__(self):
        self._items = {}

    def add(self, order):
        if order.id in self._items:
            raise ValueError("duplicate order id: %r" % (order.id,))
        self._items[order.id] = order

    def all(self):
        return list(self._items.values())
