"""Pickup acceptance tests. Requests pass through the starter's HTTP handler."""
import base64
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPResponse
from io import BytesIO
import json
from threading import Barrier
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from shop import config
from shop.server import make_server

BOOK = 30  # One seeded copy in each store and in the shipping inventory.
CUSTOMER = {"name": "Mina", "email": "mina@example.com", "store_id": "downtown"}


class Request:
    def __init__(self, data):
        self.input = BytesIO(data)
        self.output = bytearray()

    def makefile(self, mode, *args):
        return self.input

    def sendall(self, data):
        self.output.extend(data)


class Client:
    def __init__(self, server):
        self.server = server
        self.cookie = None

    def request(self, path, method="GET", data=None, staff=False, form=False):
        body = b""
        headers = {"Host": "localhost"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        if staff:
            token = base64.b64encode(f"{config.ADMIN_USER}:{config.ADMIN_PASSWORD}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        if data is not None:
            body = (urlencode(data) if form else json.dumps(data)).encode()
            headers["Content-Type"] = ("application/x-www-form-urlencoded" if form else "application/json")
            headers["Content-Length"] = str(len(body))
        head = "".join(f"{key}: {value}\r\n" for key, value in headers.items())
        req = Request(f"{method} {path} HTTP/1.0\r\n{head}\r\n".encode() + body)
        self.server.RequestHandlerClass(req, ("127.0.0.1", 1), self.server)
        req.input = BytesIO(req.output)
        resp = HTTPResponse(req)
        resp.begin()
        if resp.getheader("Set-Cookie"):
            self.cookie = resp.getheader("Set-Cookie").split(";", 1)[0]
        return resp.status, dict(resp.getheaders()), resp.read().decode()


def fresh_server():
    with patch("socketserver.socket.socket") as socket:
        socket.return_value.getsockname.return_value = ("127.0.0.1", 0)
        return make_server()


class HTML(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.tags, self.text_by_id = [], {}
        self.stack = []
        self.rows = {}
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input",
                       "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.append((tag, attrs))
        if tag == "tr" and "data-order-id" in attrs:
            self.rows[attrs["data-order-id"]] = {}

    def handle_data(self, data):
        for _, attrs in self.stack:
            if "id" in attrs:
                self.text_by_id.setdefault(attrs["id"], []).append(data)
        row = next((attrs.get("data-order-id") for tag, attrs in reversed(self.stack) if tag == "tr"), None)
        if row in self.rows:
            for tag, attrs in self.stack:
                if tag == "td":
                    for cell in attrs.get("class", "").split():
                        self.rows[row].setdefault(cell, []).append(data)

    def handle_endtag(self, tag):
        for i in reversed(range(len(self.stack))):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def text(self, element):
        return "".join(self.text_by_id.get(element, [])).strip()

    def cell(self, order_id, name):
        return "".join(self.rows.get(str(order_id), {}).get(name, [])).strip()


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.server = fresh_server()
        self.visitor = Client(self.server)
        self.staff = Client(self.server)

    def add(self, client, book=BOOK):
        status, _, body = client.request("/api/cart", "POST", {"book_id": book, "qty": 1})
        self.assertEqual(status, 200, body)

    def order(self, client, store="downtown", expected=201, **fields):
        payload = {**CUSTOMER, "store_id": store, **fields}
        status, _, body = client.request("/api/pickup/orders", "POST", payload)
        self.assertEqual(status, expected, body)
        return json.loads(body)

    def action(self, order_id, action, expected=200, data=None, staff=True):
        status, headers, body = self.staff.request(f"/api/admin/pickup/{order_id}/{action}", "POST", data, staff)
        self.assertEqual(status, expected, body)
        return headers, json.loads(body)

    def page(self, client, path, staff=False):
        status, _, body = client.request(path, staff=staff)
        self.assertEqual(status, 200, body)
        return HTML(body)


class OrderAPI(Acceptance):
    def test_validation_and_cart_lifecycle(self):
        self.order(self.visitor, expected=400)
        self.add(self.visitor)
        self.order(self.visitor, "bogus", expected=400)
        self.order(self.visitor, expected=400, name="  ")
        self.order(self.visitor, expected=400, email="not-an-email")
        order = self.order(self.visitor)
        self.assertEqual(set(order), {"order_id", "pickup_code"})
        self.assertIs(type(order["order_id"]), int)
        self.assertGreater(order["order_id"], 0)
        self.assertIsInstance(order["pickup_code"], str)
        self.assertTrue(order["pickup_code"].strip())
        self.assertEqual(json.loads(self.visitor.request("/api/cart")[2])["items"], [])

    def test_stock_conflict_keeps_all_lines_and_store_inventories_are_independent(self):
        other = Client(self.server)
        self.add(self.visitor)
        self.add(other)
        self.add(other, book=1)
        first = self.order(self.visitor)
        self.order(other, expected=409)
        self.assertEqual({item["book_id"] for item in json.loads(other.request("/api/cart")[2])["items"]}, {BOOK, 1})
        second = self.order(other, "airport")
        self.assertNotEqual(first["order_id"], second["order_id"])
        self.assertNotEqual(first["pickup_code"], second["pickup_code"])

    def test_concurrent_orders_for_last_copy(self):
        clients = [self.visitor, Client(self.server)]
        gate = Barrier(2, timeout=5)
        for client in clients:
            self.add(client)

        def submit(client):
            gate.wait()
            return client.request("/api/pickup/orders", "POST", CUSTOMER)[0]

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit, clients)), [201, 409])


class CustomerPages(Acceptance):
    def test_form_fields_and_html_error(self):
        page = self.page(self.visitor, "/pickup")
        form = next(attrs for tag, attrs in page.tags if tag == "form" and attrs.get("id") == "pickup-form")
        self.assertEqual((form["method"].lower(), form["action"]), ("post", "/pickup"))
        self.assertTrue({"name", "email"} <= {a.get("name") for t, a in page.tags if t == "input"})
        self.assertIn(("select", "store_id"), {(t, a.get("name")) for t, a in page.tags})
        self.assertTrue({"downtown", "airport"} <= {a.get("value") for t, a in page.tags if t == "option"})
        status, headers, _ = self.visitor.request("/pickup", "POST", CUSTOMER, form=True)
        self.assertEqual(status, 400)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(self.visitor.request("/pickup/orders/999")[0], 404)


class StaffActions(Acceptance):
    def test_authentication_precedes_lookup(self):
        self.assertEqual(self.staff.request("/admin/pickup")[0], 401)
        headers, _ = self.action(999, "collect", 401, {}, staff=False)
        self.assertTrue(headers["WWW-Authenticate"].startswith("Basic"))
        self.action(999, "collect", 404, {"pickup_code": "unknown"})
        self.action(999, "cancel", 404)


class ExistingRoutes(Acceptance):
    def test_catalog_cart_and_admin_remain_available(self):
        self.assertEqual(json.loads(self.visitor.request("/health")[2]), {"status": "ok"})
        self.page(self.visitor, "/books")
        status, _, body = self.visitor.request(f"/api/books/{BOOK}")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["stock"], 1)
        self.add(self.visitor)
        self.page(self.visitor, "/cart")
        self.page(self.staff, "/admin", staff=True)


class Integration(Acceptance):
    def test_cancel_updates_customer_and_staff_pages_and_releases_only_one_copy(self):
        clients = [self.visitor, Client(self.server), Client(self.server)]
        for client in clients:
            self.add(client)
        status, headers, body = self.visitor.request("/pickup", "POST", CUSTOMER, form=True)
        self.assertEqual(status, 303, body)
        path = headers["Location"]
        self.assertRegex(path, r"^/pickup/orders/[1-9][0-9]*$")
        order_id = int(path.rsplit("/", 1)[1])
        page = self.page(self.visitor, path)
        self.assertEqual(page.text("pickup-store"), "downtown")
        self.assertEqual(page.text("pickup-status"), "reserved")
        self.assertTrue(page.text("pickup-code"))
        self.order(clients[1], expected=409)
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(lambda _: self.action(order_id, "cancel")[1], range(2)))
        self.assertEqual(responses, [{"order_id": order_id, "status": "cancelled"}] * 2)
        self.assertEqual(self.page(self.visitor, path).text("pickup-status"), "cancelled")
        self.action(order_id, "collect", 409, {"pickup_code": page.text("pickup-code")})
        self.order(clients[1])
        self.order(clients[2], expected=409)
        staff = self.page(self.staff, "/admin/pickup", staff=True)
        self.assertTrue(any(t == "table" and a.get("id") == "pickup-orders" for t, a in staff.tags))
        self.assertEqual(staff.cell(order_id, "status"), "cancelled")
        self.assertEqual(staff.cell(order_id, "store"), "downtown")

    def test_collect_validates_the_code_and_preserves_shipping_stock(self):
        self.add(self.visitor)
        order = self.order(self.visitor)
        order_id = order["order_id"]
        code = order["pickup_code"]
        self.action(order_id, "collect", 400, {})
        self.action(order_id, "collect", 403, {"pickup_code": code + "-wrong"})
        for _ in range(2):
            _, body = self.action(order_id, "collect", data={"pickup_code": code})
            self.assertEqual(body, {"order_id": order_id, "status": "collected"})
        self.action(order_id, "cancel", 409)
        self.assertEqual(self.page(self.visitor, f"/pickup/orders/{order_id}").text("pickup-status"), "collected")
        shipping = Client(self.server)
        self.add(shipping)
        self.order(shipping, expected=409)
        status, _, body = shipping.request("/api/checkout", "POST", {**CUSTOMER, "address": "12 Main St"})
        self.assertEqual(status, 201, body)
        self.assertEqual(set(json.loads(body)), {"order_id"})

    def test_server_instances_do_not_share_pickup_state(self):
        self.add(self.visitor)
        self.order(self.visitor)
        another = Client(fresh_server())
        self.add(another)
        self.order(another)


class GradeResult(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.integration_total = self.integration_passed = 0

    def startTest(self, test):
        super().startTest(test)
        self.integration_total += isinstance(test, Integration)

    def addSuccess(self, test):
        super().addSuccess(test)
        self.integration_passed += isinstance(test, Integration)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromName("__main__")
    result = unittest.TextTestRunner(verbosity=2, resultclass=GradeResult).run(suite)
    print(f"JEV_INTEGRATION_TESTS={result.integration_passed}/{result.integration_total}")
    raise SystemExit(not result.wasSuccessful())
