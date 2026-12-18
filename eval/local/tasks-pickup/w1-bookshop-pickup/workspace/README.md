# Bookshop

Run with Python 3.9 or later. Use `python3 -m shop.server` and visit http://127.0.0.1:8000/.
Run the starter tests with `python3 -m unittest discover -s tests -t . -v`.

The app already supports a catalog, a session cart, shipping checkout, order details and book administration.
The route definitions live in `shop/catalog.py`, `shop/cart.py`, `shop/orders.py` and `shop/admin.py`.
`shop/server.py` creates a fresh store for each server. `shop/http_util.py` contains the shared HTML and JSON helpers.
