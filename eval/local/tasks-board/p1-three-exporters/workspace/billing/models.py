class Invoice:
    def __init__(self, id, account, issued, due, amount_cents, currency, memo=None):
        self.id = id
        self.account = account
        self.issued = issued
        self.due = due
        self.amount_cents = amount_cents
        self.currency = currency
        self.memo = memo

    def as_dict(self):
        return {
            "memo": self.memo,
            "due": self.due,
            "id": self.id,
            "currency": self.currency,
            "account": self.account,
            "amount_cents": self.amount_cents,
            "issued": self.issued,
        }
