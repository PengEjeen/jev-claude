class ContactStore:
    def __init__(self):
        self._items = {}

    def add(self, contact):
        if contact.id in self._items:
            raise ValueError("duplicate contact id: %r" % (contact.id,))
        self._items[contact.id] = contact

    def all(self):
        return list(self._items.values())
