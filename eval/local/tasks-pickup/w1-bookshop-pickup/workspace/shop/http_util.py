import html
import json

NAV = (("Home", "/"), ("Books", "/books"), ("Cart", "/cart"))


def escape(value):
    return html.escape(str(value), quote=True)


def money(cents):
    return "\u20ac{:,}.{:02d}".format(cents // 100, cents % 100)


def _send(handler, status, content_type, body, headers):
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    for name, value in (headers or {}).items():
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(body)


def send_json(handler, payload, status=200, headers=None):
    _send(handler, status, "application/json", json.dumps(payload).encode("utf-8"), headers)


def send_html(handler, page, status=200, headers=None):
    _send(handler, status, "text/html; charset=utf-8", page.encode("utf-8"), headers)


def json_error(handler, status, code, message, headers=None):
    send_json(handler, {"error": {"code": code, "message": message}}, status, headers)


def html_page(title, body_html):
    links = " ".join('<a href="{}">{}</a>'.format(href, label) for label, href in NAV)
    return (
        '<!DOCTYPE html>\n<html lang="en">\n'
        '<head><meta charset="utf-8"><title>{} - Bookshop</title></head>\n'
        "<body>\n<header><nav>{}</nav></header>\n"
        '<main id="content">\n{}\n</main>\n</body>\n</html>\n'
    ).format(escape(title), links, body_html)


def html_error(handler, status, message, headers=None):
    body = '<h1 class="error">{}</h1>\n<p>{}</p>'.format(status, escape(message))
    send_html(handler, html_page("Error {}".format(status), body), status, headers)


def read_json(handler):
    """The parsed request body, or None when it is not valid JSON."""
    try:
        length = int(handler.headers.get("Content-Length") or 0)
        return json.loads(handler.rfile.read(length).decode("utf-8"))
    except ValueError:
        return None


def find_book(books, raw_id):
    if isinstance(raw_id, str) and not (raw_id.isascii() and raw_id.isdigit()):
        return None
    for book in books:
        if book["id"] == int(raw_id):
            return book
    return None
