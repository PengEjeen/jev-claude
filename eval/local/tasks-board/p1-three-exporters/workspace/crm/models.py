class Contact:
    def __init__(self, id, name, joined, balance_cents, currency, comment=None):
        self.id = id
        self.name = name
        self.joined = joined
        self.balance_cents = balance_cents
        self.currency = currency
        self.comment = comment

    def as_dict(self):
        return {
            "name": self.name,
            "comment": self.comment,
            "balance_cents": self.balance_cents,
            "id": self.id,
            "joined": self.joined,
            "currency": self.currency,
        }
