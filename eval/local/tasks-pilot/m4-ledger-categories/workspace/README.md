# ledger

Reads a CSV-like ledger (`date,description,amount`) and prints a summary.

- `ledger/money.py` - amounts as integer cents
- `ledger/entries.py` - the `Entry` record and line parsing
- `ledger/summary.py` - balance and per-month totals
- `ledger/report.py` - plain-text report

Run the tests from the project root:

    python3 -m unittest -q
