from .items import Item


def _check_n(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError("quantity must be a positive int, got %r" % (n,))


class Store:
    def __init__(self):
        self._items = {}

    def add_item(self, sku, name, qty=0, reorder_level=0):
        if sku in self._items:
            raise ValueError("duplicate sku %s" % sku)
        item = Item(sku, name, qty, reorder_level)
        self._items[sku] = item
        return item

    def get(self, sku):
        return self._items[sku]

    def adjust(self, sku, delta):
        """Add delta (may be negative) to the quantity; returns the new quantity."""
        item = self._items[sku]
        if item.qty + delta < item.reserved:
            raise ValueError("quantity would go below reserved stock")
        item.qty += delta
        return item.qty

    def items(self):
        return [self._items[k] for k in sorted(self._items)]

    def available(self, sku):
        item = self._items[sku]
        return item.qty - item.reserved

    def reserve(self, sku, n):
        item = self._items[sku]
        _check_n(n)
        if n <= 0 or n > item.qty - item.reserved:
            raise ValueError("cannot reserve %d" % n)
        item.reserved += n
        return item.reserved

    def release(self, sku, n):
        item = self._items[sku]
        _check_n(n)
        if n <= 0 or n > item.reserved:
            raise ValueError("cannot release %d" % n)
        item.reserved -= n
        return item.reserved
