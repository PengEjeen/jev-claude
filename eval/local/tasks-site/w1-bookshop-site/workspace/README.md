# Bookshop

A small online bookshop served with the Python 3.9 standard library only.

Run it:

    python3 -m shop.server

Then open http://127.0.0.1:8000/.

Layout:

- `shop/config.py`: admin login and page size
- `shop/data.py`: the seed catalog
- `shop/http_util.py`: shared response and page helpers
- `shop/router.py`: route table and dispatch
- `shop/server.py`: request handler and `make_server(host, port)`
- `tests/`: unit tests

Run the tests:

    python3 -m unittest discover -s tests -t . -q
