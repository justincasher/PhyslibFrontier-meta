"""Where the writer's web requests go: your Gerrit password only to the Core server (main.gerrit_request
refuses redirects), and the agent's fetch_url only to public addresses, connecting to the address it
checked (agents/base.py).

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
try:
    import main
    LOADED = True
except ImportError:   # the writer's packages aren't installed here
    LOADED = False


class Server:
    """An HTTP server on 127.0.0.1 that answers every GET with `answer(handler)` and records the requests."""

    def __init__(self, answer):
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                server.requests.append({"path": self.path, **{k.lower(): v for k, v in self.headers.items()}})
                answer(self)

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


def ok(handler, body: bytes = b"{}", kind: str = "application/json"):
    handler.send_response(200)
    handler.send_header("Content-Type", kind)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


@unittest.skipUnless(LOADED, "needs the writer's packages")
class GerritRedirects(unittest.TestCase):
    def test_a_redirect_is_refused_and_the_password_goes_nowhere_else(self):
        elsewhere = Server(ok)
        self.addCleanup(elsewhere.close)

        def redirect(handler):
            handler.send_response(302)
            handler.send_header("Location", f"http://127.0.0.1:{elsewhere.port}/a/accounts/self")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
        core = Server(redirect)
        self.addCleanup(core.close)
        secrets = Path(tempfile.mkdtemp())
        (secrets / "gerrit-http-password").write_text("secret\n")
        cfg = {"core": {"url": f"http://127.0.0.1:{core.port}/"}}
        with mock.patch.object(main, "SECRETS", secrets), self.assertRaises(main.Redirected) as raised:
            main.gerrit_request(cfg, {"GERRIT_USER": "me"}, "accounts/self")
        self.assertIn("doesn't follow", str(raised.exception))
        self.assertTrue(core.requests[0]["authorization"].startswith("Basic "))
        self.assertEqual(elsewhere.requests, [])
        self.assertIsInstance(raised.exception, OSError)   # handled wherever a Gerrit request may fail


if __name__ == "__main__":
    unittest.main()
