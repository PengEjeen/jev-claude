# Site task set (1 task)

One larger benchmark task for the JEV runner: a small online bookshop that a lead agent
would naturally split among parallel workers. Format and runner: see `eval/local/README.md`.
Python 3.9, standard library only, `unittest`, deterministic. The hidden suite starts real
servers on port 0 and takes about 1 second; the task limit is 60 seconds.

| id | type | what it exercises | files added or changed by the reference |
|---|---|---|---|
| w1-bookshop-site | parallel feature, 4 areas | catalog pages, JSON API, cart and checkout, admin | `shop/catalog.py`, `shop/cart.py`, `shop/orders.py`, `shop/admin.py` (new), `shop/server.py`, `shop/http_util.py` |

## The task

The workspace is a router skeleton with `/health` and `/about`, a seed catalog of 30 books,
`shop/config.py` and two visible tests. The prompt lists exact contracts (element ids and
classes, JSON shapes, status codes) for four independent areas. It says only "follow the
project's existing conventions for errors, page layout and money". Those conventions exist
as code only, in `shop/http_util.py` (`json_error`, `html_page` with the nav and
`<main id="content">`, `money`, `escape`, `html_error`) and in how `/health`, `/about` and
the 404 handling use them. The areas share facts, which is where parallel workers have to
agree: the book list filter and sort rules (HTML and API), the per-server state on the
`make_server` result, the stock check that cart and checkout both rely on, and the helpers.

Hidden tests (`hidden/tests/test_site.py`, 55 tests) check each area, the cross-cutting
conventions on every page (nav, `main#content`, error JSON shape, money format), the
escaping of the echoed search term and of customer and book text, stock limits (also a
second check at checkout), Basic auth including malformed headers, input validation, and
eight threads checking out the last two copies of a book.

## Checks

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest eval/local/tasks-site/test_tasks.py -v
```

`test_tasks.py` loads `tasks-pilot/test_tasks.py` as a library (without writing bytecode
there), points it at this directory and widens it to the `w` kind. It reuses the spec,
layout, leak and import checks, and adds: the untouched workspace fails inside hidden test
methods (never at import), the reference passes in under 60 seconds, the visible tests pass
at the start and with the reference, the prompt names the contracts but none of the
convention helpers, and the reference touches at least 5 Python files.

## Known limits

- The concurrency test cannot make a missing lock fail reliably: under the GIL a handler
  without a lock rarely interleaves between the stock check and the decrement.
- Ratings, titles and prices of the seed data are chosen to create ties (top 5 by rating,
  sort by price and title); a change to `shop/data.py` breaks the expected values.
- Hidden tests read `shop.config` at call time, as the prompt says.
