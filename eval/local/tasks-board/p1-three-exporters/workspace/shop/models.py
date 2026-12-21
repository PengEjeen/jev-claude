class Order:
    def __init__(self, id, customer, placed_on, total_cents, currency, note=None):
        self.id = id
        self.customer = customer
        self.placed_on = placed_on
        self.total_cents = total_cents
        self.currency = currency
        self.note = note

    def as_dict(self):
        return {
            "total_cents": self.total_cents,
            "customer": self.customer,
            "id": self.id,
            "note": self.note,
            "placed_on": self.placed_on,
            "currency": self.currency,
        }
