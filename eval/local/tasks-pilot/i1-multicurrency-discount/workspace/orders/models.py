from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    cents: int
    currency: str


@dataclass(frozen=True)
class Line:
    sku: str
    unit_price: Money
    qty: int

    def total(self):
        return Money(self.unit_price.cents * self.qty, self.unit_price.currency)


@dataclass(frozen=True)
class Order:
    lines: tuple
    currency: str
    percent_off: int = 0
