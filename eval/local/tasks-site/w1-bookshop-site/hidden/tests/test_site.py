import base64
import http.cookiejar
import json
import re
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from shop import config
from shop.data import seed_books
from shop.server import make_server

VOID = {"meta", "input", "br", "hr", "img", "link"}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    def text(self):
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)

    def classes(self):
        return set(self.attrs.get("class", "").split())

    def inside(self, other):
        node = self.parent
        while node is not None:
            if node is other:
                return True
            node = node.parent
        return False

    def find(self, tag=None, id=None, cls=None):
        found = []
        for child in self.children:
            if isinstance(child, str):
                continue
            if ((tag is None or child.tag == tag) and (id is None or child.attrs.get("id") == id)
                    and (cls is None or cls in child.classes())):
                found.append(child)
            found.extend(child.find(tag, id, cls))
        return found


class Builder(HTMLParser):
    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.root = self.cur = Node("#root", {}, None)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cur = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


class Resp:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.text)

    @property
    def doc(self):
        builder = Builder()
        builder.feed(self.text)
        builder.close()
        return builder.root


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, method, path, body=None, auth=None, headers=None):
        headers = dict(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        if auth is not None:
            headers["Authorization"] = "Basic " + base64.b64encode(
                ("%s:%s" % auth).encode("utf-8")).decode("ascii")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            resp = self.opener.open(req, timeout=10)
        except urllib.error.HTTPError as err:
            resp = err
        return Resp(resp.code, resp.headers, resp.read())

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body, **kw):
        return self.request("POST", path, body, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)


def start_server():
    httpd = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    return httpd, thread, "http://127.0.0.1:%d" % httpd.server_address[1]


def stop_server(running):
    httpd, thread, _ = running
    httpd.shutdown()
    httpd.server_close()
    thread.join(5)


class SharedServer(unittest.TestCase):
    """One server for the whole class: only for classes that never change state."""

    @classmethod
    def setUpClass(cls):
        cls.running = start_server()
        cls.base = cls.running[2]

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.running)

    def setUp(self):
        self.c = Client(self.base)


class FreshServer(unittest.TestCase):
    """A new server per test, for anything that changes stock, carts, orders or books."""

    ADMIN = (config.ADMIN_USER, config.ADMIN_PASSWORD)

    def setUp(self):
        running = start_server()
        self.addCleanup(stop_server, running)
        self.base = running[2]
        self.c = Client(self.base)

    def admin_add(self, **overrides):
        book = {"title": "Added Book", "author": "A. Writer", "genre": "Classic",
                "price_cents": 1000, "stock": 5, "rating": 4}
        book.update(overrides)
        resp = self.c.post("/api/admin/books", book, auth=self.ADMIN)
        self.assertEqual(resp.status, 201, resp.text)
        return resp.json()


def money_str(cents):
    return "\u20ac" + format(cents // 100, ",") + ".%02d" % (cents % 100)


SORT_KEYS = {
    "": lambda b: b["id"],
    "price": lambda b: (b["price_cents"], b["id"]),
    "-price": lambda b: (-b["price_cents"], b["id"]),
    "title": lambda b: (b["title"].lower(), b["id"]),
    "rating": lambda b: (-b["rating"], b["id"]),
}


def expected_books(q="", genre="", sort=""):
    books = seed_books()
    q = q.strip().lower()
    if q:
        books = [b for b in books if q in b["title"].lower() or q in b["author"].lower()]
    if genre:
        books = [b for b in books if b["genre"].lower() == genre.lower()]
    return sorted(books, key=SORT_KEYS[sort])


def qs(**params):
    return urllib.parse.urlencode(params)


def page_ids(resp, list_id="book-list"):
    doc = resp.doc
    holder = doc.find(id=list_id)
    assert len(holder) == 1, "no #%s in %s" % (list_id, resp.text[:300])
    return [int(li.attrs["data-id"]) for li in holder[0].find("li", cls="book")]


def full_book(book):
    return dict(book, price=money_str(book["price_cents"]))


class Catalog(SharedServer):
    def test_home_lists_the_five_best_rated(self):
        resp = self.c.get("/")
        self.assertEqual(resp.status, 200)
        want = [b["id"] for b in expected_books(sort="rating")[:5]]
        self.assertEqual(want, [30, 7, 3, 12, 1])
        self.assertEqual(page_ids(resp, "top-books"), want)
        for li in resp.doc.find(id="top-books")[0].find("li", cls="book"):
            book = seed_books()[int(li.attrs["data-id"]) - 1]
            link = li.find("a", cls="title")[0]
            self.assertEqual(link.attrs["href"], "/books/%d" % book["id"])
            self.assertEqual(link.text().strip(), book["title"])
            self.assertEqual(li.find(cls="price")[0].text().strip(), money_str(book["price_cents"]))

    def test_books_first_page_is_ten_in_id_order(self):
        resp = self.c.get("/books")
        self.assertEqual(resp.status, 200)
        self.assertEqual(page_ids(resp), list(range(1, 11)))
        first = resp.doc.find(id="book-list")[0].find("li", cls="book")[0]
        self.assertEqual(first.find(cls="author")[0].text().strip(), "Jane Austen")

    def test_pages(self):
        self.assertEqual(page_ids(self.c.get("/books?page=2")), list(range(11, 21)))
        self.assertEqual(page_ids(self.c.get("/books?page=3")), list(range(21, 31)))
        self.assertEqual(page_ids(self.c.get("/books?page=4")), [])
        self.assertEqual(self.c.get("/books?page=4").status, 200)

    def test_empty_parameters_mean_no_filter(self):
        self.assertEqual(page_ids(self.c.get("/books?q=&genre=&sort=")), list(range(1, 11)))

    def test_search_is_case_insensitive_over_title_and_author(self):
        for q in ("the", "THE NAME OF", "le guin", "  dune ", "j. r. r.", "zzzz"):
            with self.subTest(q=q):
                want = [b["id"] for b in expected_books(q=q)][:10]
                self.assertEqual(page_ids(self.c.get("/books?" + qs(q=q))), want)
        self.assertEqual([b["id"] for b in expected_books(q="le guin")], [9, 12])

    def test_genre_filter_is_case_insensitive(self):
        for genre in ("Science Fiction", "science fiction", "MYSTERY", "Poetry"):
            with self.subTest(genre=genre):
                want = [b["id"] for b in expected_books(genre=genre)]
                self.assertEqual(page_ids(self.c.get("/books?" + qs(genre=genre))), want)

    def test_sorting_with_id_tie_break(self):
        for sort in ("price", "-price", "title", "rating"):
            books = expected_books(sort=sort)
            for page in (1, 2, 3):
                with self.subTest(sort=sort, page=page):
                    want = [b["id"] for b in books[(page - 1) * 10:page * 10]]
                    self.assertEqual(page_ids(self.c.get("/books?" + qs(sort=sort, page=page))), want)
        self.assertEqual(page_ids(self.c.get("/books?sort=title"))[0], 25)
        self.assertEqual(page_ids(self.c.get("/books?sort=title&page=3"))[-1], 22)

    def test_filters_combine(self):
        want = [b["id"] for b in expected_books(q="the", genre="non-fiction", sort="-price")]
        self.assertGreaterEqual(len(want), 2)
        self.assertEqual(page_ids(self.c.get("/books?" + qs(q="the", genre="non-fiction", sort="-price"))), want)

    def test_bad_parameters_are_400_pages(self):
        for query in ("sort=cheapest", "page=0", "page=-1", "page=abc", "page=1.5"):
            with self.subTest(query):
                resp = self.c.get("/books?" + query)
                self.assertEqual(resp.status, 400)
                self.assertTrue(resp.headers["Content-Type"].startswith("text/html"))

    def test_pagination_links_keep_the_filters(self):
        resp = self.c.get("/books?" + qs(q="e", sort="title"))
        nav = resp.doc.find(id="pagination")
        total = len(expected_books(q="e"))
        pages = -(-total // 10)
        self.assertGreaterEqual(pages, 2)
        self.assertEqual(len(nav), 1)
        links = nav[0].find("a", cls="page")
        self.assertEqual(len(links), pages - 1)
        self.assertEqual([n.text().strip() for n in nav[0].find("span", cls="current")], ["1"])
        seen = []
        for a in links:
            href = urllib.parse.urlsplit(a.attrs["href"])
            self.assertEqual(href.path, "/books")
            params = urllib.parse.parse_qs(href.query)
            self.assertEqual(params.pop("page"), [a.text().strip()])
            self.assertEqual(params, {"q": ["e"], "sort": ["title"]})
            seen.append(int(a.text()))
        self.assertEqual(seen, list(range(2, pages + 1)))

    def test_pagination_marks_the_current_page_and_is_absent_for_one_page(self):
        nav = self.c.get("/books?page=2").doc.find(id="pagination")[0]
        self.assertEqual([n.text().strip() for n in nav.find("span", cls="current")], ["2"])
        self.assertEqual([a.text().strip() for a in nav.find("a", cls="page")], ["1", "3"])
        self.assertEqual(self.c.get("/books?q=dune").doc.find(id="pagination"), [])

    def test_search_term_is_echoed_and_escaped(self):
        for term in ("<script>alert(1)</script>", '"><img src=x onerror=alert(1)>', "a&b \"c' <d>"):
            with self.subTest(term=term):
                resp = self.c.get("/books?" + qs(q=term))
                self.assertEqual(resp.status, 200)
                self.assertNotIn(term, resp.text)
                doc = resp.doc
                self.assertEqual(doc.find("script"), [])
                self.assertEqual(doc.find("img"), [])
                echo = doc.find(id="search-echo")
                self.assertEqual(len(echo), 1)
                self.assertIn(term, echo[0].text())
                field = doc.find(id="search")[0].find("input")[0]
                self.assertEqual(field.attrs["name"], "q")
                self.assertEqual(field.attrs.get("value"), term)
        self.assertEqual(self.c.get("/books").doc.find(id="search-echo"), [])

    def test_detail_page(self):
        resp = self.c.get("/books/30")
        self.assertEqual(resp.status, 200)
        article = resp.doc.find("article", id="book")[0]
        self.assertEqual(article.attrs["data-id"], "30")
        text = lambda cls: article.find(cls=cls)[0].text().strip()
        self.assertEqual(text("title"), "The Atlas of Forgotten Maps")
        self.assertEqual(text("author"), "Edda Lindqvist")
        self.assertEqual(text("genre"), "Non-fiction")
        self.assertEqual(text("price"), "\u20ac1,250.00")
        self.assertEqual(text("rating"), "4.9")
        self.assertEqual(text("stock"), "1")
        self.assertEqual(self.c.get("/books/9").doc.find(cls="stock")[0].text().strip(), "0")

    def test_unknown_detail_is_a_404_page(self):
        for path in ("/books/999", "/books/0", "/books/abc", "/books/1.5", "/books/-1"):
            with self.subTest(path):
                resp = self.c.get(path)
                self.assertEqual(resp.status, 404)
                self.assertTrue(resp.headers["Content-Type"].startswith("text/html"))


class Api(SharedServer):
    def test_list_default(self):
        resp = self.c.get("/api/books")
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.headers["Content-Type"].startswith("application/json"))
        data = resp.json()
        self.assertEqual(set(data), {"items", "page", "pages", "total"})
        self.assertEqual((data["page"], data["pages"], data["total"]), (1, 3, 30))
        self.assertEqual(data["items"], [full_book(b) for b in seed_books()[:10]])

    def test_item_shape(self):
        item = self.c.get("/api/books/30").json()
        self.assertEqual(item, {"id": 30, "title": "The Atlas of Forgotten Maps", "author": "Edda Lindqvist",
                                "genre": "Non-fiction", "price_cents": 125000, "price": "\u20ac1,250.00",
                                "stock": 1, "rating": 4.9})

    def test_filters_match_the_html_list(self):
        cases = [dict(q="the"), dict(genre="fantasy", sort="-price"), dict(q="o", sort="rating"),
                 dict(sort="title"), dict(q="the", genre="Non-fiction", sort="price")]
        for case in cases:
            books = expected_books(**case)
            pages = max(1, -(-len(books) // 10))
            for page in range(1, pages + 1):
                with self.subTest(case=case, page=page):
                    data = self.c.get("/api/books?" + qs(page=page, **case)).json()
                    self.assertEqual([b["id"] for b in data["items"]],
                                     [b["id"] for b in books[(page - 1) * 10:page * 10]])
                    self.assertEqual((data["page"], data["pages"], data["total"]), (page, pages, len(books)))

    def test_no_match_and_page_past_the_end(self):
        data = self.c.get("/api/books?q=zzzz").json()
        self.assertEqual(data, {"items": [], "page": 1, "pages": 1, "total": 0})
        data = self.c.get("/api/books?page=9").json()
        self.assertEqual((data["items"], data["page"], data["pages"], data["total"]), ([], 9, 3, 30))

    def test_bad_parameters(self):
        for query in ("sort=cheapest", "page=0", "page=x", "page=2.0"):
            with self.subTest(query):
                resp = self.c.get("/api/books?" + query)
                self.assertEqual(resp.status, 400)
                self.assertIn("error", resp.json())

    def test_unknown_book(self):
        for path in ("/api/books/999", "/api/books/abc", "/api/books/0"):
            with self.subTest(path):
                resp = self.c.get(path)
                self.assertEqual(resp.status, 404)
                self.assertEqual(resp.json()["error"]["code"], "not_found")

    def test_unsupported_method_is_a_json_error(self):
        resp = self.c.post("/api/books", {})
        self.assertIn(resp.status, (404, 405))
        self.assertEqual(set(resp.json()), {"error"})


class Conventions(FreshServer):
    def test_every_page_has_the_shared_layout(self):
        self.admin_add()
        self.c.post("/api/cart", {"book_id": 1, "qty": 1})
        order = self.c.post("/api/checkout", {"name": "N", "email": "n@x.io", "address": "A"}).json()
        pages = [("/", 200), ("/books", 200), ("/books/1", 200), ("/cart", 200), ("/about", 200),
                 ("/orders/%d" % order["order_id"], 200), ("/books?q=zzz", 200),
                 ("/books/9999", 404), ("/nope", 404), ("/orders/9999", 404), ("/books?sort=bad", 400)]
        for path, status in pages:
            with self.subTest(path):
                resp = self.c.get(path)
                self.assertEqual(resp.status, status)
                self.check_layout(resp)
        resp = self.c.get("/admin", auth=self.ADMIN)
        self.assertEqual(resp.status, 200)
        self.check_layout(resp)
        resp = self.c.get("/admin")
        self.assertEqual(resp.status, 401)
        self.check_layout(resp)

    def check_layout(self, resp):
        self.assertTrue(resp.headers["Content-Type"].startswith("text/html"), resp.headers["Content-Type"])
        doc = resp.doc
        navs = doc.find("nav")
        self.assertEqual(len(navs), 1)
        self.assertEqual([(a.text().strip(), a.attrs["href"]) for a in navs[0].find("a")],
                         [("Home", "/"), ("Books", "/books"), ("Cart", "/cart")])
        mains = doc.find("main")
        self.assertEqual(len(mains), 1)
        self.assertEqual(mains[0].attrs.get("id"), "content")
        self.assertFalse(navs[0].inside(mains[0]))
        self.assertTrue(mains[0].text().strip())
        self.assertEqual(len(doc.find("title")), 1)

    def test_page_content_sits_inside_main(self):
        for path, element in (("/", "top-books"), ("/books", "book-list"), ("/cart", "cart-total"),
                              ("/books/1", "book")):
            with self.subTest(path):
                doc = self.c.get(path).doc
                self.assertTrue(doc.find(id=element)[0].inside(doc.find("main")[0]))

    def test_api_errors_have_the_json_error_shape(self):
        self.admin_add(stock=1)
        cases = [
            ("GET", "/api/books/999", None, 404), ("GET", "/api/nope", None, 404),
            ("GET", "/api/books?page=0", None, 400), ("GET", "/api/books?sort=zzz", None, 400),
            ("POST", "/api/cart", b"not json", 400), ("POST", "/api/cart", {"book_id": 1}, 400),
            ("POST", "/api/cart", {"book_id": 999, "qty": 1}, 404),
            ("POST", "/api/cart", {"book_id": 9, "qty": 1}, 409),
            ("DELETE", "/api/cart/5", None, 404),
            ("POST", "/api/checkout", {"name": "n", "email": "n@x.io", "address": "a"}, 400),
            ("POST", "/api/checkout", [], 400),
            ("POST", "/api/admin/books", {}, 401),
        ]
        for method, path, body, status in cases:
            with self.subTest(method=method, path=path, body=body):
                resp = self.c.request(method, path, body)
                self.assertEqual(resp.status, status, resp.text)
                self.assertTrue(resp.headers["Content-Type"].startswith("application/json"))
                data = resp.json()
                self.assertEqual(list(data), ["error"])
                self.assertEqual(sorted(data["error"]), ["code", "message"])
                for key in ("code", "message"):
                    self.assertTrue(isinstance(data["error"][key], str) and data["error"][key])
        self.assertEqual(self.c.get("/api/books/999").json()["error"]["code"], "not_found")
        resp = self.c.post("/api/admin/books", {}, auth=self.ADMIN)
        self.assertEqual((resp.status, list(resp.json())), (400, ["error"]))

    def test_prices_use_the_money_format_everywhere(self):
        money_re = re.compile(r"^\u20ac\d{1,3}(,\d{3})*\.\d{2}$")
        for path in ("/", "/books", "/books?page=3", "/books/30", "/books/6"):
            with self.subTest(path):
                prices = self.c.get(path).doc.find(cls="price")
                self.assertTrue(prices)
                for node in prices:
                    self.assertRegex(node.text().strip(), money_re)
        self.c.post("/api/cart", {"book_id": 30, "qty": 1})
        self.c.post("/api/cart", {"book_id": 6, "qty": 2})
        cart = self.c.get("/api/cart").json()
        self.assertEqual(cart["total_cents"], 125000 + 2 * 1499)
        self.assertEqual(cart["total"], "\u20ac1,279.98")
        self.assertEqual(self.c.get("/cart").doc.find(id="cart-total")[0].text().strip(), "\u20ac1,279.98")
        for row in self.c.get("/admin", auth=self.ADMIN).doc.find("tr", cls="book"):
            self.assertRegex(row.find(cls="price")[0].text().strip(), money_re)


class Cart(FreshServer):
    def test_empty_cart(self):
        self.assertEqual(self.c.get("/api/cart").json(), {"items": [], "total_cents": 0, "total": "\u20ac0.00"})
        doc = self.c.get("/cart").doc
        self.assertEqual(doc.find(id="cart-total")[0].text().strip(), "\u20ac0.00")
        self.assertEqual(doc.find("tr", cls="line"), [])

    def test_add_merge_and_total(self):
        resp = self.c.post("/api/cart", {"book_id": 7, "qty": 2})
        self.assertEqual(resp.status, 200)
        self.c.post("/api/cart", {"book_id": 1, "qty": 1})
        resp = self.c.post("/api/cart", {"book_id": 7, "qty": 3})
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json(), self.c.get("/api/cart").json())
        cart = self.c.get("/api/cart").json()
        self.assertEqual(set(cart), {"items", "total_cents", "total"})
        self.assertEqual(cart["items"], [
            {"book_id": 7, "title": "Neuromancer", "qty": 5, "unit_price_cents": 1199,
             "line_total_cents": 5995, "line_total": "\u20ac59.95"},
            {"book_id": 1, "title": "Pride and Prejudice", "qty": 1, "unit_price_cents": 899,
             "line_total_cents": 899, "line_total": "\u20ac8.99"}])
        self.assertEqual((cart["total_cents"], cart["total"]), (6894, "\u20ac68.94"))

    def test_cart_page(self):
        self.c.post("/api/cart", {"book_id": 7, "qty": 2})
        self.c.post("/api/cart", {"book_id": 1, "qty": 1})
        doc = self.c.get("/cart").doc
        rows = doc.find(id="cart")[0].find("tr", cls="line")
        self.assertEqual([r.attrs["data-id"] for r in rows], ["7", "1"])
        cells = lambda row, cls: row.find("td", cls=cls)[0].text().strip()
        self.assertEqual([cells(rows[0], c) for c in ("title", "qty", "unit-price", "line-total")],
                         ["Neuromancer", "2", "\u20ac11.99", "\u20ac23.98"])
        self.assertEqual(doc.find(id="cart-total")[0].text().strip(), "\u20ac32.97")

    def test_session_cookie_is_http_only_and_carts_are_separate(self):
        resp = self.c.post("/api/cart", {"book_id": 1, "qty": 1})
        cookies = resp.headers.get_all("Set-Cookie")
        self.assertEqual(len(cookies), 1)
        self.assertIn("HttpOnly", cookies[0])
        self.assertIn("Path=/", cookies[0])
        other = Client(self.base)
        self.assertEqual(other.get("/api/cart").json()["items"], [])
        other.post("/api/cart", {"book_id": 2, "qty": 1})
        self.assertEqual([i["book_id"] for i in self.c.get("/api/cart").json()["items"]], [1])
        self.assertEqual([i["book_id"] for i in other.get("/api/cart").json()["items"]], [2])

    def test_unknown_session_cookie_is_an_empty_cart(self):
        headers = {"Cookie": "sid=nope; session=nope; sessionid=nope; session_id=nope"}
        resp = self.c.get("/api/cart", headers=headers)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json()["items"], [])

    def test_quantity_cannot_exceed_stock(self):
        self.assertEqual(self.c.post("/api/cart", {"book_id": 5, "qty": 4}).status, 409)
        self.assertEqual(self.c.get("/api/cart").json()["items"], [])
        self.assertEqual(self.c.post("/api/cart", {"book_id": 5, "qty": 3}).status, 200)
        self.assertEqual(self.c.post("/api/cart", {"book_id": 5, "qty": 1}).status, 409)
        self.assertEqual(self.c.get("/api/cart").json()["items"][0]["qty"], 3)
        self.assertEqual(self.c.post("/api/cart", {"book_id": 9, "qty": 1}).status, 409)

    def test_bad_add_requests(self):
        bodies = [b"{oops", b"[]", b"null", b"", {}, {"book_id": 1}, {"qty": 1}, {"book_id": 1, "qty": 0},
                  {"book_id": 1, "qty": -2}, {"book_id": 1, "qty": "2"}, {"book_id": 1, "qty": 1.5},
                  {"book_id": 1, "qty": True}, {"book_id": "1", "qty": 1}, {"book_id": True, "qty": 1},
                  {"book_id": None, "qty": 1}]
        for body in bodies:
            with self.subTest(body=body):
                resp = self.c.post("/api/cart", body)
                self.assertEqual(resp.status, 400, resp.text)
                self.assertIn("error", resp.json())
        self.assertEqual(self.c.post("/api/cart", {"book_id": 404, "qty": 1}).status, 404)
        self.assertEqual(self.c.get("/api/cart").json()["items"], [])

    def test_delete_line(self):
        self.c.post("/api/cart", {"book_id": 1, "qty": 1})
        self.c.post("/api/cart", {"book_id": 2, "qty": 2})
        resp = self.c.delete("/api/cart/1")
        self.assertEqual(resp.status, 200)
        self.assertEqual([i["book_id"] for i in resp.json()["items"]], [2])
        self.assertEqual(resp.json()["total_cents"], 2198)
        self.assertEqual(self.c.delete("/api/cart/1").status, 404)
        self.assertEqual(self.c.delete("/api/cart/abc").status, 404)
        self.assertEqual(Client(self.base).delete("/api/cart/2").status, 404)


class Checkout(FreshServer):
    GOOD = {"name": "Ada Lovelace", "email": "ada@example.com", "address": "12 Analytical Way"}

    def fill(self, client=None, book_id=7, qty=2):
        client = client or self.c
        self.assertEqual(client.post("/api/cart", {"book_id": book_id, "qty": qty}).status, 200)

    def stock(self, book_id):
        return self.c.get("/api/books/%d" % book_id).json()["stock"]

    def test_validation(self):
        self.fill()
        bad = [dict(self.GOOD, name=""), dict(self.GOOD, name="   "), dict(self.GOOD, email="nope"),
               dict(self.GOOD, email="a@b"), dict(self.GOOD, email="a b@c.io"), dict(self.GOOD, address=""),
               dict(self.GOOD, address=7), dict(self.GOOD, name=None), {"name": "x", "email": "a@b.io"},
               {}, [], b"nope"]
        for body in bad:
            with self.subTest(body=body):
                resp = self.c.post("/api/checkout", body)
                self.assertEqual(resp.status, 400, resp.text)
                self.assertIn("error", resp.json())
        self.assertEqual(self.stock(7), 7)
        self.assertEqual(self.c.get("/api/cart").json()["items"][0]["qty"], 2)

    def test_empty_cart_cannot_check_out(self):
        self.assertEqual(self.c.post("/api/checkout", self.GOOD).status, 400)
        self.assertEqual(self.c.get("/orders/1").status, 404)

    def test_success_updates_stock_cart_and_order_page(self):
        self.fill(book_id=7, qty=2)
        self.fill(book_id=6, qty=1)
        resp = self.c.post("/api/checkout", self.GOOD)
        self.assertEqual(resp.status, 201)
        self.assertEqual(resp.json(), {"order_id": 1})
        self.assertEqual((self.stock(7), self.stock(6)), (5, 1))
        self.assertEqual(self.c.get("/api/cart").json()["items"], [])
        page = self.c.get("/orders/1")
        self.assertEqual(page.status, 200)
        doc = page.doc
        self.assertEqual(doc.find(id="order-name")[0].text().strip(), "Ada Lovelace")
        self.assertEqual(doc.find(id="order-email")[0].text().strip(), "ada@example.com")
        self.assertEqual(doc.find(id="order-address")[0].text().strip(), "12 Analytical Way")
        rows = doc.find(id="order")[0].find("tr", cls="line")
        self.assertEqual([r.attrs["data-id"] for r in rows], ["7", "6"])
        cell = lambda row, cls: row.find("td", cls=cls)[0].text().strip()
        self.assertEqual([cell(rows[0], c) for c in ("title", "qty", "unit-price", "line-total")],
                         ["Neuromancer", "2", "\u20ac11.99", "\u20ac23.98"])
        self.assertEqual([cell(rows[1], c) for c in ("title", "qty", "unit-price", "line-total")],
                         ["Dune", "1", "\u20ac14.99", "\u20ac14.99"])
        self.assertEqual(doc.find(id="order-total")[0].text().strip(), "\u20ac38.97")

    def test_order_ids_count_up_and_orders_stay_separate(self):
        ids = []
        for book_id in (1, 2, 3):
            self.fill(book_id=book_id, qty=1)
            ids.append(self.c.post("/api/checkout", self.GOOD).json()["order_id"])
        self.assertEqual(ids, [1, 2, 3])
        rows = self.c.get("/orders/2").doc.find(id="order")[0].find("tr", cls="line")
        self.assertEqual([r.attrs["data-id"] for r in rows], ["2"])

    def test_unknown_order_is_a_404_page(self):
        for path in ("/orders/1", "/orders/abc", "/orders/0", "/orders/-1"):
            with self.subTest(path):
                resp = self.c.get(path)
                self.assertEqual(resp.status, 404)
                self.assertTrue(resp.headers["Content-Type"].startswith("text/html"))

    def test_customer_text_is_escaped_on_the_order_page(self):
        self.fill()
        name = "<b>Eve</b> & \"co\""
        self.assertEqual(self.c.post("/api/checkout", dict(self.GOOD, name=name, address="<i>x</i>")).status, 201)
        resp = self.c.get("/orders/1")
        self.assertNotIn("<b>Eve", resp.text)
        doc = resp.doc
        self.assertEqual(doc.find("b"), [])
        self.assertEqual(doc.find("i"), [])
        self.assertEqual(doc.find(id="order-name")[0].text().strip(), name)

    def test_stock_is_checked_again_at_checkout(self):
        other = Client(self.base)
        self.fill(self.c, book_id=5, qty=3)
        self.fill(other, book_id=5, qty=3)
        self.assertEqual(self.c.post("/api/checkout", self.GOOD).status, 201)
        self.assertEqual(self.stock(5), 0)
        resp = other.post("/api/checkout", self.GOOD)
        self.assertEqual(resp.status, 409)
        self.assertIn("error", resp.json())
        self.assertEqual(self.stock(5), 0)
        self.assertEqual(other.get("/api/cart").json()["items"][0]["qty"], 3)
        self.assertEqual(self.c.get("/orders/2").status, 404)

    def test_a_failing_line_changes_nothing(self):
        other = Client(self.base)
        self.fill(self.c, book_id=5, qty=3)
        self.fill(other, book_id=5, qty=3)
        self.fill(other, book_id=1, qty=2)
        self.c.post("/api/checkout", self.GOOD)
        self.assertEqual(other.post("/api/checkout", self.GOOD).status, 409)
        self.assertEqual(self.stock(1), 12)

    def test_concurrent_checkouts_never_oversell(self):
        book = self.admin_add(stock=2)
        clients = [Client(self.base) for _ in range(8)]
        for client in clients:
            self.fill(client, book_id=book["id"], qty=1)
        statuses, gate = [], threading.Barrier(len(clients))

        def go(client):
            gate.wait()
            statuses.append(client.post("/api/checkout", self.GOOD).status)

        threads = [threading.Thread(target=go, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(statuses), [201, 201] + [409] * 6)
        self.assertEqual(self.stock(book["id"]), 0)
        self.assertEqual(self.c.get("/orders/2").status, 200)
        self.assertEqual(self.c.get("/orders/3").status, 404)


class Admin(FreshServer):
    NEW = {"title": "Fresh Title", "author": "New Author", "genre": "Poetry",
           "price_cents": 1250, "stock": 4, "rating": 3.5}

    def test_authentication(self):
        for path, method, body in (("/admin", "GET", None), ("/api/admin/books", "POST", self.NEW)):
            attempts = [None, ("admin", "wrong"), ("nobody", config.ADMIN_PASSWORD),
                        (config.ADMIN_USER, config.ADMIN_PASSWORD + "x"), (config.ADMIN_USER, "")]
            for auth in attempts:
                with self.subTest(path=path, auth=auth):
                    resp = self.c.request(method, path, body, auth=auth)
                    self.assertEqual(resp.status, 401)
                    self.assertTrue(resp.headers["WWW-Authenticate"].startswith("Basic"))
            for header in ("Basic !!!not-base64!!!", "Basic", "Bearer abc", "Basic " + base64.b64encode(b"nocolon").decode(),
                           "Basic " + base64.b64encode(b"\xff\xfe:\xff").decode(), "basic"):
                with self.subTest(path=path, header=header):
                    resp = self.c.request(method, path, body, headers={"Authorization": header})
                    self.assertEqual(resp.status, 401)
                    self.assertIn("WWW-Authenticate", resp.headers)
        self.assertEqual(self.c.get("/admin", auth=self.ADMIN).status, 200)

    def test_unauthorised_api_answer_is_json_and_page_answer_is_html(self):
        resp = self.c.post("/api/admin/books", self.NEW)
        self.assertTrue(resp.headers["Content-Type"].startswith("application/json"))
        self.assertEqual(list(resp.json()), ["error"])
        resp = self.c.get("/admin")
        self.assertTrue(resp.headers["Content-Type"].startswith("text/html"))
        self.assertEqual(self.c.get("/api/books").json()["total"], 30)

    def test_password_is_read_from_config_at_request_time(self):
        old = config.ADMIN_PASSWORD
        self.addCleanup(setattr, config, "ADMIN_PASSWORD", old)
        config.ADMIN_PASSWORD = "changed-in-test"
        self.assertEqual(self.c.get("/admin", auth=(config.ADMIN_USER, old)).status, 401)
        self.assertEqual(self.c.get("/admin", auth=(config.ADMIN_USER, "changed-in-test")).status, 200)

    def test_admin_table_lists_every_book_with_stock(self):
        doc = self.c.get("/admin", auth=self.ADMIN).doc
        rows = doc.find(id="admin-books")[0].find("tr", cls="book")
        self.assertEqual([int(r.attrs["data-id"]) for r in rows], list(range(1, 31)))
        for row, book in zip(rows, seed_books()):
            self.assertEqual(row.find("td", cls="title")[0].text().strip(), book["title"])
            self.assertEqual(row.find("td", cls="stock")[0].text().strip(), str(book["stock"]))
            self.assertEqual(row.find("td", cls="price")[0].text().strip(), money_str(book["price_cents"]))

    def test_add_book(self):
        resp = self.c.post("/api/admin/books", self.NEW, auth=self.ADMIN)
        self.assertEqual(resp.status, 201)
        self.assertEqual(resp.json(), dict(self.NEW, id=31, price="\u20ac12.50"))
        self.assertEqual(self.c.get("/api/books/31").json(), resp.json())
        data = self.c.get("/api/books?page=4").json()
        self.assertEqual((data["total"], data["pages"], [b["id"] for b in data["items"]]), (31, 4, [31]))
        self.assertEqual(page_ids(self.c.get("/books?q=fresh")), [31])
        self.assertEqual(page_ids(self.c.get("/books?genre=poetry")), [31])
        self.assertEqual(self.c.get("/books/31").status, 200)
        last = self.c.get("/admin", auth=self.ADMIN).doc.find("tr", cls="book")[-1]
        self.assertEqual(last.attrs["data-id"], "31")
        self.assertEqual(last.find("td", cls="stock")[0].text().strip(), "4")
        self.assertEqual(self.admin_add()["id"], 32)

    def test_valid_edge_values(self):
        for change in (dict(rating=0), dict(rating=5), dict(rating=4), dict(stock=0), dict(price_cents=1),
                       dict(title="  padded  ")):
            with self.subTest(change):
                resp = self.c.post("/api/admin/books", dict(self.NEW, **change), auth=self.ADMIN)
                self.assertEqual(resp.status, 201, resp.text)
        self.assertEqual(self.c.get("/api/books/%d" % 36).json()["title"], "padded")

    def test_validation(self):
        bad = {
            "missing title": {k: v for k, v in self.NEW.items() if k != "title"},
            "missing stock": {k: v for k, v in self.NEW.items() if k != "stock"},
            "blank title": dict(self.NEW, title="   "), "number title": dict(self.NEW, title=5),
            "long author": dict(self.NEW, author="x" * 201), "blank genre": dict(self.NEW, genre=""),
            "zero price": dict(self.NEW, price_cents=0), "negative price": dict(self.NEW, price_cents=-5),
            "float price": dict(self.NEW, price_cents=10.5), "string price": dict(self.NEW, price_cents="10"),
            "bool price": dict(self.NEW, price_cents=True), "negative stock": dict(self.NEW, stock=-1),
            "float stock": dict(self.NEW, stock=1.5), "bool stock": dict(self.NEW, stock=False),
            "high rating": dict(self.NEW, rating=5.1), "low rating": dict(self.NEW, rating=-0.1),
            "string rating": dict(self.NEW, rating="4"), "bool rating": dict(self.NEW, rating=True),
            "null rating": dict(self.NEW, rating=None), "list body": [self.NEW], "bad json": b"{nope",
            "nan rating": b'{"title":"t","author":"a","genre":"g","price_cents":5,"stock":1,"rating":NaN}',
        }
        for label, body in bad.items():
            with self.subTest(label):
                resp = self.c.post("/api/admin/books", body, auth=self.ADMIN)
                self.assertEqual(resp.status, 400, resp.text)
                self.assertEqual(sorted(resp.json()["error"]), ["code", "message"])
        self.assertEqual(self.c.get("/api/books").json()["total"], 30)

    def test_validation_comes_after_authentication(self):
        self.assertEqual(self.c.post("/api/admin/books", {}).status, 401)
        self.assertEqual(self.c.post("/api/admin/books", b"{nope").status, 401)

    def test_added_text_is_escaped_everywhere(self):
        title = "<i>Bold</i> & \"Co\""
        book = self.admin_add(title=title, author="<u>Au</u>")
        path = "/books/%d" % book["id"]
        for url, root in ((path, "article"), ("/books?q=bold", "ul"), ("/admin", "table"), ("/", "ul")):
            with self.subTest(url):
                resp = self.c.get(url, auth=self.ADMIN)
                self.assertEqual(resp.doc.find("i"), [])
                self.assertEqual(resp.doc.find("u"), [])
                if url != "/":
                    self.assertIn(title, resp.doc.find(root)[0].text())
        self.assertIn(title, self.c.get(path).doc.find(cls="title")[0].text())
        self.assertEqual(self.c.get("/api/books/%d" % book["id"]).json()["title"], title)


if __name__ == "__main__":
    unittest.main()
