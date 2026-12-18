import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from shop.data import seed_books
from shop.http_util import html_page, send_html, send_json
from shop.router import dispatch, route


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        dispatch(self, "GET")

    def do_POST(self):
        dispatch(self, "POST")

    def do_DELETE(self):
        dispatch(self, "DELETE")

    def log_message(self, *args):
        pass


@route("GET", "/health")
def health(handler, match, query):
    send_json(handler, {"status": "ok"})


@route("GET", "/about")
def about(handler, match, query):
    body = "<h1>About</h1>\n<p>A small independent bookshop.</p>"
    send_html(handler, html_page("About", body))


def make_server(host="127.0.0.1", port=0):
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    httpd.books = seed_books()
    httpd.pickup_stock = {
        store: {book["id"]: book["stock"] for book in httpd.books}
        for store in ("downtown", "airport")
    }
    httpd.pickup_orders = {}
    httpd.carts = {}
    httpd.orders = []
    httpd.lock = threading.Lock()
    return httpd


from shop import admin, cart, catalog, orders, pickup, pickup_admin, pickup_pages  # noqa: E402,F401  (registers the routes)


if __name__ == "__main__":
    server = make_server("127.0.0.1", 8000)
    print("Listening on http://127.0.0.1:8000/")
    server.serve_forever()
