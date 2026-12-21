import re
from urllib.parse import parse_qs, urlsplit

from shop.http_util import html_error, json_error

ROUTES = []


def route(method, pattern):
    def register(func):
        ROUTES.append((method, re.compile(pattern + r"\Z"), func))
        return func

    return register


def dispatch(handler, method):
    parts = urlsplit(handler.path)
    is_api = parts.path.startswith("/api/")
    query = parse_qs(parts.query, keep_blank_values=True)
    try:
        for route_method, regex, func in ROUTES:
            match = regex.match(parts.path)
            if match and route_method == method:
                return func(handler, match, query)
        if is_api:
            json_error(handler, 404, "not_found", "No such endpoint")
        else:
            html_error(handler, 404, "Page not found")
    except Exception:
        if is_api:
            json_error(handler, 500, "internal_error", "Something went wrong")
        else:
            html_error(handler, 500, "Something went wrong")
