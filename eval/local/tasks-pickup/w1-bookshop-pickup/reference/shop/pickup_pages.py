from urllib.parse import parse_qs

from shop.http_util import escape, html_error, html_page, send_html
from shop.pickup import PickupError, lookup, reserve
from shop.router import route


@route("GET", "/pickup")
def pickup_form(handler, match, query):
    options = "".join(
        f'<option value="{store}">{escape(store.title())}</option>'
        for store in handler.server.pickup_stock
    )
    body = (
        '<h1>In-store pickup</h1><form id="pickup-form" method="post" action="/pickup">'
        f'<label>Store <select name="store_id">{options}</select></label>'
        '<label>Name <input name="name" required></label>'
        '<label>Email <input type="email" name="email" required></label>'
        '<button type="submit">Reserve pickup</button></form>'
    )
    send_html(handler, html_page("Pickup", body))


@route("POST", "/pickup")
def submit_form(handler, match, query):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if not 0 <= length <= 65536:
            return html_error(handler, 400, "Invalid form size")
        form = parse_qs(handler.rfile.read(length).decode("utf-8"), keep_blank_values=True)
        order = reserve(handler, {key: values[0] for key, values in form.items()})
    except (ValueError, UnicodeError):
        return html_error(handler, 400, "Invalid form data")
    except PickupError as error:
        return html_error(handler, error.status, str(error))
    send_html(handler, html_page("Pickup reserved", "<p>Pickup reserved.</p>"), 303,
              {"Location": f'/pickup/orders/{order["order_id"]}'})


@route("GET", r"/pickup/orders/([^/]+)")
def pickup_detail(handler, match, query):
    with handler.server.lock:
        stored = lookup(handler.server, match.group(1))
        order = dict(stored) if stored else None
    if order is None:
        return html_error(handler, 404, "No such pickup order")
    body = (
        '<h1>Pickup order</h1>'
        '<p>Store <span id="pickup-store">{store_id}</span></p>'
        '<p>Status <span id="pickup-status">{status}</span></p>'
        '<p>Code <span id="pickup-code">{pickup_code}</span></p>'
    ).format(**{key: escape(order[key]) for key in ("store_id", "status", "pickup_code")})
    send_html(handler, html_page("Pickup order", body))
