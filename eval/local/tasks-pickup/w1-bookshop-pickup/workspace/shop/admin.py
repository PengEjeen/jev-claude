import base64
import hmac

from shop import config
from shop.http_util import escape, html_error, html_page, json_error, money, read_json, send_html, send_json
from shop.catalog import book_json
from shop.cart import is_int
from shop.router import route

CHALLENGE = {"WWW-Authenticate": 'Basic realm="Bookshop admin"'}


def authorized(handler):
    scheme, _, token = handler.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        user, _, password = base64.b64decode(token.strip(), validate=True).decode("utf-8").partition(":")
    except ValueError:
        return False
    user_ok = hmac.compare_digest(user.encode(), config.ADMIN_USER.encode())
    password_ok = hmac.compare_digest(password.encode(), config.ADMIN_PASSWORD.encode())
    return user_ok and password_ok


def clean_book(data):
    if not isinstance(data, dict):
        return None
    book = {}
    for key in ("title", "author", "genre"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 200:
            return None
        book[key] = value.strip()
    price, stock, rating = data.get("price_cents"), data.get("stock"), data.get("rating")
    if not (is_int(price) and price > 0 and is_int(stock) and stock >= 0):
        return None
    if type(rating) not in (int, float) or not 0 <= rating <= 5:
        return None
    return dict(book, price_cents=price, stock=stock, rating=rating)


@route("GET", "/admin")
def admin_page(handler, match, query):
    if not authorized(handler):
        return html_error(handler, 401, "Login required", CHALLENGE)
    with handler.server.lock:
        books = list(handler.server.books)
    rows = "\n".join(
        '<tr class="book" data-id="{id}"><td class="title">{title}</td><td class="stock">{stock}</td>'
        '<td class="price">{price}</td></tr>'.format(id=b["id"], title=escape(b["title"]), stock=b["stock"],
                                                      price=money(b["price_cents"])) for b in books)
    body = '<h1>Admin</h1>\n<table id="admin-books">\n<tbody>\n{}\n</tbody>\n</table>'.format(rows)
    send_html(handler, html_page("Admin", body))


@route("POST", "/api/admin/books")
def add_book(handler, match, query):
    if not authorized(handler):
        return json_error(handler, 401, "unauthorized", "Login required", CHALLENGE)
    book = clean_book(read_json(handler))
    if book is None:
        return json_error(handler, 400, "bad_request", "Invalid book fields")
    with handler.server.lock:
        book["id"] = max(b["id"] for b in handler.server.books) + 1
        handler.server.books.append(book)
    send_json(handler, book_json(book), 201)
