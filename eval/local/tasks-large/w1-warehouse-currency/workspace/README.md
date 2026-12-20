# Warehouse

Internal warehouse toolkit (Python 3.9+, standard library only). All money in the app is an integer
number of USD cents. Six domain packages sit next to a small shared core:

- `warehouse/core` shared models, money helpers and the command line entry
- `warehouse/inventory`, `orders`, `billing`, `shipping`, `returns`, `reporting`

Run the tests with `python3 -m unittest discover -s tests -t .`.
