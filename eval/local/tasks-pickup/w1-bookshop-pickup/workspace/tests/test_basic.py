import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from shop.server import make_server


class BasicRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = make_server("127.0.0.1", 0)
        cls.base = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def get(self, path):
        try:
            resp = urlopen(self.base + path, timeout=5)
        except HTTPError as err:
            resp = err
        return resp.code, resp.headers.get("Content-Type"), resp.read().decode("utf-8")

    def test_health(self):
        code, ctype, body = self.get("/health")
        self.assertEqual(code, 200)
        self.assertTrue(ctype.startswith("application/json"))
        self.assertEqual(json.loads(body), {"status": "ok"})

    def test_about_is_a_page(self):
        code, ctype, body = self.get("/about")
        self.assertEqual(code, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn('<main id="content">', body)
        self.assertIn('href="/books"', body)

    def test_unknown_page_is_an_html_404(self):
        code, ctype, body = self.get("/no-such-page")
        self.assertEqual(code, 404)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn('<main id="content">', body)

    def test_unknown_api_path_is_a_json_404(self):
        code, ctype, body = self.get("/api/no-such-thing")
        self.assertEqual(code, 404)
        self.assertTrue(ctype.startswith("application/json"))
        self.assertEqual(json.loads(body)["error"]["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
