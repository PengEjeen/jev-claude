import secrets

from shop.cart import session_cart
from shop.http_util import json_error, read_json, send_json
from shop.orders import EMAIL
from shop.router import route


class PickupError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def reserve(handler, data):
    if not isinstance(data, dict):
        raise PickupError(400, "bad_request", "Expected a pickup order object")
    store, name, email = (data.get(key) for key in ("store_id", "name", "email"))
    if (not all(isinstance(value, str) for value in (store, name, email))
            or not name.strip() or not EMAIL.fullmatch(email.strip())):
        raise PickupError(400, "bad_request", "A store, name and valid email are required")
    server = handler.server
    with server.lock:
        stock = server.pickup_stock.get(store)
        if stock is None:
            raise PickupError(400, "bad_request", "Unknown pickup store")
        cart, _ = session_cart(handler)
        if not cart:
            raise PickupError(400, "empty_cart", "The cart is empty")
        if any(qty > stock.get(book_id, 0) for book_id, qty in cart.items()):
            raise PickupError(409, "out_of_stock", "Not enough pickup stock for this order")
        order_id = len(server.pickup_orders) + 1
        code = f"{order_id}-{secrets.token_urlsafe(9)}"
        lines = dict(cart)
        for book_id, qty in lines.items():
            stock[book_id] -= qty
        server.pickup_orders[order_id] = {
            "id": order_id, "store_id": store, "name": name.strip(), "email": email.strip(),
            "status": "reserved", "pickup_code": code, "lines": lines,
        }
        cart.clear()
    return {"order_id": order_id, "pickup_code": code}


def lookup(server, raw_id):
    if not raw_id.isascii() or not raw_id.isdecimal():
        return None
    try:
        return server.pickup_orders.get(int(raw_id))
    except ValueError:
        return None


@route("POST", "/api/pickup/orders")
def order_api(handler, match, query):
    try:
        order = reserve(handler, read_json(handler))
    except PickupError as error:
        return json_error(handler, error.status, error.code, str(error))
    send_json(handler, order, 201)
