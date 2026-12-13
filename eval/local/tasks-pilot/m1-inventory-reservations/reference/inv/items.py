from dataclasses import dataclass


@dataclass
class Item:
    sku: str
    name: str
    qty: int = 0
    reorder_level: int = 0
    reserved: int = 0
