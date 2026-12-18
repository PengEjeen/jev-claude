import re

from shop.cart import TABLE_HEAD, lines_of, rows_html, session_cart
from shop.http_util import escape, html_error, html_page, json_error, money, read_json, send_html, send_json
from shop.router import route

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def clean_customer(data):
    if not isinstance(data, dict):
        return None
    out = {}
    for key in ("name", "email", "address"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            return None
        out[key] = value.strip()
    return out if EMAIL.fullmatch(out["email"]) else None


@route("POST", "/api/checkout")
def checkout(handler, match, query):
    customer = clean_customer(read_json(handler))
    if customer is None:
        return json_error(handler, 400, "bad_request", "name, email and address are required")
    server = handler.server
    with server.lock:
        cart, _ = session_cart(handler)
        if not cart:
            return json_error(handler, 400, "empty_cart", "The cart is empty")
        lines = lines_of(server.books, cart)
        books = {b["id"]: b for b in server.books}
        if any(l["qty"] > books[l["book_id"]]["stock"] for l in lines):
            return json_error(handler, 409, "out_of_stock", "Not enough stock for this order")
        for line in lines:
            books[line["book_id"]]["stock"] -= line["qty"]
        cart.clear()
        order = dict(customer, id=len(server.orders) + 1, lines=lines,
                     total_cents=sum(l["line_total_cents"] for l in lines))
        server.orders.append(order)
    send_json(handler, {"order_id": order["id"]}, 201)


@route("GET", r"/orders/([^/]+)")
def order_page(handler, match, query):
    raw = match.group(1)
    with handler.server.lock:
        orders = list(handler.server.orders)
    if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= len(orders):
        return html_error(handler, 404, "No such order")
    order = orders[int(raw) - 1]
    body = (
        '<h1>Order #{id}</h1>\n<p>Name: <span id="order-name">{name}</span></p>\n'
        '<p>Email: <span id="order-email">{email}</span></p>\n'
        '<p>Address: <span id="order-address">{address}</span></p>\n'
        '<table id="order">\n{head}\n<tbody>\n{rows}\n</tbody>\n</table>\n'
        '<p>Total: <span id="order-total">{total}</span></p>'
    ).format(id=order["id"], name=escape(order["name"]), email=escape(order["email"]),
             address=escape(order["address"]), head=TABLE_HEAD, rows=rows_html(order["lines"]),
             total=money(order["total_cents"]))
    send_html(handler, html_page("Order {}".format(order["id"]), body))
