class InvoiceStore:
    def __init__(self):
        self._items = {}

    def add(self, invoice):
        if invoice.id in self._items:
            raise ValueError("duplicate invoice id: %r" % (invoice.id,))
        self._items[invoice.id] = invoice

    def all(self):
        return list(self._items.values())
