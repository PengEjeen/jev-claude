# backoffice

Three small independent packages that share a few helpers in `common/`.

- `shop/` - orders (`models.py`, `store.py`, `report.py`)
- `crm/` - contacts (`models.py`, `store.py`, `report.py`)
- `billing/` - invoices (`models.py`, `store.py`, `report.py`)
- `common/fmt.py` - text formatting helpers

Each package has a store with `add(record)` and `all()` (records in insertion order).
Each record has `as_dict()`. Money is integer cents with a currency code.

Run the tests from the project root:

    python3 -m unittest -q
