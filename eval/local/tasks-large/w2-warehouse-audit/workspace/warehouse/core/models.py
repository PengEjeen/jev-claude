"""Plain data shapes shared by the domain packages."""
from dataclasses import dataclass, field


@dataclass
class Sku:
    code: str
    name: str
    unit_cost_cents: int
    unit_price_cents: int
    weight_g: int = 500
    tags: list = field(default_factory=list)


@dataclass
class Address:
    name: str
    line1: str
    city: str
    country: str = "US"
