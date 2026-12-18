import secrets
from http.cookies import SimpleCookie

from shop.http_util import escape, find_book, html_page, json_error, money, read_json, send_html, send_json
from shop.router import route

COOKIE = "sid"


def is_int(value):
    return type(value) is int


def lines_of(books, cart):
    lines = []
    for book_id, qty in cart.items():
        book = find_book(books, book_id)
        lines.append({"book_id": book_id, "title": book["title"], "qty": qty,
                      "unit_price_cents": book["price_cents"], "line_total_cents": qty * book["price_cents"]})
    return lines


def cart_json(books, cart):
    lines = lines_of(books, cart)
    total = sum(line["line_total_cents"] for line in lines)
    for line in lines:
        line["line_total"] = money(line["line_total_cents"])
    return {"items": lines, "total_cents": total, "total": money(total)}


def session_cart(handler, create=False):
    """(cart, headers): the visitor's cart; headers carries Set-Cookie when a session was just made."""
    jar = SimpleCookie()
    jar.load(handler.headers.get("Cookie", ""))
    sid = jar[COOKIE].value if COOKIE in jar else None
    carts = handler.server.carts
    if sid in carts:
        return carts[sid], None
    if not create:
        return {}, None
    sid = secrets.token_hex(16)
    carts[sid] = {}
    return carts[sid], {"Set-Cookie": "{}={}; Path=/; HttpOnly; SameSite=Lax".format(COOKIE, sid)}


def rows_html(lines):
    return "\n".join(
        '<tr class="line" data-id="{book_id}"><td class="title">{title}</td><td class="qty">{qty}</td>'
        '<td class="unit-price">{unit}</td><td class="line-total">{total}</td></tr>'.format(
            book_id=l["book_id"], title=escape(l["title"]), qty=l["qty"], unit=money(l["unit_price_cents"]),
            total=money(l["line_total_cents"])) for l in lines)


TABLE_HEAD = "<thead><tr><th>Title</th><th>Qty</th><th>Price</th><th>Total</th></tr></thead>"


@route("GET", "/api/cart")
def get_cart(handler, match, query):
    cart, _ = session_cart(handler)
    send_json(handler, cart_json(handler.server.books, cart))


@route("POST", "/api/cart")
def add_to_cart(handler, match, query):
    data = read_json(handler)
    if not (isinstance(data, dict) and is_int(data.get("book_id")) and is_int(data.get("qty"))
            and data["qty"] >= 1):
        return json_error(handler, 400, "bad_request", "Expected {book_id: int, qty: int >= 1}")
    with handler.server.lock:
        book = find_book(handler.server.books, data["book_id"])
        if book is None:
            return json_error(handler, 404, "not_found", "No such book")
        cart, headers = session_cart(handler, create=True)
        wanted = cart.get(book["id"], 0) + data["qty"]
        if wanted > book["stock"]:
            return json_error(handler, 409, "out_of_stock", "Only {} in stock".format(book["stock"]))
        cart[book["id"]] = wanted
        send_json(handler, cart_json(handler.server.books, cart), headers=headers)


@route("DELETE", r"/api/cart/([^/]+)")
def remove_from_cart(handler, match, query):
    cart, _ = session_cart(handler)
    raw = match.group(1)
    book_id = int(raw) if raw.isascii() and raw.isdigit() else None
    with handler.server.lock:
        if book_id not in cart:
            return json_error(handler, 404, "not_found", "Not in the cart")
        del cart[book_id]
        send_json(handler, cart_json(handler.server.books, cart))


@route("GET", "/cart")
def cart_page(handler, match, query):
    cart, _ = session_cart(handler)
    data = cart_json(handler.server.books, cart)
    body = '<h1>Your cart</h1>\n<table id="cart">\n{}\n<tbody>\n{}\n</tbody>\n</table>\n<p>Total: <span id="cart-total">{}</span></p>'.format(
        TABLE_HEAD, rows_html(data["items"]), data["total"])
    send_html(handler, html_page("Cart", body))
