from shop.admin import CHALLENGE, authorized
from shop.http_util import escape, html_error, html_page, json_error, read_json, send_html, send_json
from shop.pickup import lookup
from shop.router import route


@route("GET", "/admin/pickup")
def pickup_queue(handler, match, query):
    if not authorized(handler):
        return html_error(handler, 401, "Login required", CHALLENGE)
    with handler.server.lock:
        rows = [(order["id"], order["store_id"], order["status"])
                for order in handler.server.pickup_orders.values()]
    body = '<h1>Pickup orders</h1><table id="pickup-orders"><tbody>' + "".join(
        f'<tr data-order-id="{order_id}"><td class="store">{escape(store)}</td>'
        f'<td class="status">{escape(status)}</td></tr>'
        for order_id, store, status in rows
    ) + "</tbody></table>"
    send_html(handler, html_page("Pickup orders", body))


@route("POST", r"/api/admin/pickup/([^/]+)/(cancel|collect)")
def advance_pickup(handler, match, query):
    if not authorized(handler):
        return json_error(handler, 401, "unauthorized", "Login required", CHALLENGE)
    order_id, action = match.groups()
    data = read_json(handler) if action == "collect" else None
    server = handler.server
    with server.lock:
        order = lookup(server, order_id)
        if order is None:
            return json_error(handler, 404, "not_found", "No such pickup order")
        if action == "collect":
            code = data.get("pickup_code") if isinstance(data, dict) else None
            if not isinstance(code, str):
                return json_error(handler, 400, "bad_request", "A pickup code is required")
            if code != order["pickup_code"]:
                return json_error(handler, 403, "forbidden", "Wrong pickup code")
            if order["status"] == "cancelled":
                return json_error(handler, 409, "invalid_status", "The order was cancelled")
            order["status"] = "collected"
        elif order["status"] == "collected":
            return json_error(handler, 409, "invalid_status", "The order was collected")
        elif order["status"] == "reserved":
            for book_id, qty in order["lines"].items():
                server.pickup_stock[order["store_id"]][book_id] += qty
            order["status"] = "cancelled"
        result = {"order_id": order["id"], "status": order["status"]}
    send_json(handler, result)
