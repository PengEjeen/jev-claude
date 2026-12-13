from .items import Item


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
        if item.qty + delta < 0:
            raise ValueError("quantity would go below zero")
        item.qty += delta
        return item.qty

    def items(self):
        return [self._items[k] for k in sorted(self._items)]
