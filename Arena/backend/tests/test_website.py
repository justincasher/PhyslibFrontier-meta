"""Serving the built website, and where signing in comes back to."""
import http.client
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from github_auth import RETURN_HASH
from server import make_handler


class WebsiteTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "secret.txt").write_text("secret")
        site = root / "dist"
        (site / "assets").mkdir(parents=True)
        (site / "index.html").write_text("<p>Arena</p>")
        (site / "assets" / "index-abc.js").write_text("1")
        (site / "link.txt").symlink_to(root / "secret.txt")
        handler = make_handler(frontend=site, submissions=mock.Mock(), votes=mock.Mock(),
                               core=mock.Mock(public_url="http://c/", api_url="http://c/", project="p"), auth=None,
                               maintainers=set(), public_origin=None, dev_login=None, data_dir=root)
        handler.log_message = lambda *args: None
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def get(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()

    def test_serves_the_built_files(self):
        self.assertEqual(self.get("/"), (200, "text/html; charset=utf-8", b"<p>Arena</p>"))
        status, kind, body = self.get("/assets/index-abc.js")
        self.assertEqual((status, body), (200, b"1"))
        self.assertIn("javascript", kind)

    def test_serves_nothing_else(self):
        for path in ("/../secret.txt", "/assets/../../secret.txt", "/%2e%2e/secret.txt", "/link.txt", "/assets/", "/nothing"):
            self.assertEqual(self.get(path)[0], 404, path)


class ReturnTest(unittest.TestCase):
    def test_signing_in_comes_back_to_the_websites_pages(self):
        for address in ("#home", "#workflow", "#submit", "#behaviour", "#mine/reviewer-keys", "#direction/band-theory",
                        "#question/a-question", "#paper/2104.14555"):
            self.assertTrue(RETURN_HASH.fullmatch(address), address)

    def test_and_nowhere_else(self):
        for address in ("", "https://example.com", "#mine/other", "#direction/", "#direction/../x", "#workflow#x"):
            self.assertFalse(RETURN_HASH.fullmatch(address), address)


if __name__ == "__main__":
    unittest.main()
