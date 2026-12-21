import math
import re
from urllib.parse import urlencode

from shop import config
from shop.http_util import (escape, find_book, html_error, html_page, json_error, money, send_html,
                            send_json)
from shop.router import route

SORT_KEYS = {
    "": lambda b: b["id"],
    "price": lambda b: (b["price_cents"], b["id"]),
    "-price": lambda b: (-b["price_cents"], b["id"]),
    "title": lambda b: (b["title"].lower(), b["id"]),
    "rating": lambda b: (-b["rating"], b["id"]),
}


class BadQuery(ValueError):
    pass


def book_json(book):
    return dict(book, price=money(book["price_cents"]))


def search(books, query):
    """Filter, sort and slice per the shared list parameters. Returns (params, items, page, pages, total)."""
    first = lambda name: query.get(name, [""])[0]
    params = {"q": first("q").strip(), "genre": first("genre").strip(), "sort": first("sort")}
    if params["sort"] not in SORT_KEYS:
        raise BadQuery("Unknown sort")
    page = 1
    if "page" in query:
        if not re.fullmatch(r"[0-9]+", first("page")) or int(first("page")) < 1:
            raise BadQuery("page must be a positive integer")
        page = int(first("page"))
    found = list(books)
    if params["q"]:
        needle = params["q"].lower()
        found = [b for b in found if needle in b["title"].lower() or needle in b["author"].lower()]
    if params["genre"]:
        found = [b for b in found if b["genre"].lower() == params["genre"].lower()]
    found.sort(key=SORT_KEYS[params["sort"]])
    size = config.PAGE_SIZE
    pages = max(1, math.ceil(len(found) / size))
    return params, found[(page - 1) * size:page * size], page, pages, len(found)


def book_item(book):
    return ('<li class="book" data-id="{id}"><a class="title" href="/books/{id}">{title}</a> '
            'by <span class="author">{author}</span> '
            '<span class="price">{price}</span></li>').format(
        id=book["id"], title=escape(book["title"]), author=escape(book["author"]),
        price=money(book["price_cents"]))


def pagination(params, page, pages):
    if pages < 2:
        return ""
    parts = []
    for number in range(1, pages + 1):
        if number == page:
            parts.append('<span class="current">{}</span>'.format(number))
            continue
        args = [(k, v) for k, v in params.items() if v] + [("page", number)]
        parts.append('<a class="page" href="/books?{}">{}</a>'.format(escape(urlencode(args)), number))
    return '<div id="pagination">{}</div>'.format(" ".join(parts))


@route("GET", "/")
def home(handler, match, query):
    top = sorted(handler.server.books, key=SORT_KEYS["rating"])[:5]
    body = '<h1>Top rated</h1>\n<ul id="top-books">\n{}\n</ul>'.format("\n".join(map(book_item, top)))
    send_html(handler, html_page("Home", body))


@route("GET", "/books")
def books_page(handler, match, query):
    try:
        params, items, page, pages, total = search(handler.server.books, query)
    except BadQuery as err:
        return html_error(handler, 400, str(err))
    echo = '<p id="search-echo">Results for "{}"</p>'.format(escape(params["q"])) if params["q"] else ""
    body = (
        '<h1>Books</h1>\n<form id="search" action="/books" method="get">'
        '<input type="text" name="q" value="{q}"> <button type="submit">Search</button></form>\n'
        '{echo}\n<ul id="book-list">\n{items}\n</ul>\n{pagination}'
    ).format(q=escape(params["q"]), echo=echo, items="\n".join(map(book_item, items)),
             pagination=pagination(params, page, pages))
    send_html(handler, html_page("Books", body))


@route("GET", r"/books/([^/]+)")
def book_page(handler, match, query):
    book = find_book(handler.server.books, match.group(1))
    if book is None:
        return html_error(handler, 404, "No such book")
    body = (
        '<article id="book" data-id="{id}">\n<h1 class="title">{title}</h1>\n'
        '<p>by <span class="author">{author}</span></p>\n<p class="genre">{genre}</p>\n'
        '<p class="price">{price}</p>\n<p class="rating">{rating:.1f}</p>\n'
        '<p>In stock: <span class="stock">{stock}</span></p>\n</article>'
    ).format(id=book["id"], title=escape(book["title"]), author=escape(book["author"]),
             genre=escape(book["genre"]), price=money(book["price_cents"]), rating=book["rating"],
             stock=book["stock"])
    send_html(handler, html_page(book["title"], body))


@route("GET", "/api/books")
def api_books(handler, match, query):
    try:
        params, items, page, pages, total = search(handler.server.books, query)
    except BadQuery as err:
        return json_error(handler, 400, "bad_request", str(err))
    send_json(handler, {"items": [book_json(b) for b in items], "page": page, "pages": pages,
                        "total": total})


@route("GET", r"/api/books/([^/]+)")
def api_book(handler, match, query):
    book = find_book(handler.server.books, match.group(1))
    if book is None:
        return json_error(handler, 404, "not_found", "No such book")
    send_json(handler, book_json(book))
