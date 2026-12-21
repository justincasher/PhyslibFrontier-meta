"""Where the writer's web requests go: your Gerrit password only to the Core server (main.gerrit_request
refuses redirects), and the agent's fetch_url only to public addresses, connecting to the address it
checked (agents/base.py). And a PDF from the internet is read only in a sandbox container.

Run from Writer/: python3 -m unittest discover -s tests
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
from agents import base  # noqa: E402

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


PUBLIC = "93.184.215.14"   # stands for any public address


def resolving(*answers: str):
    """socket.getaddrinfo answering with each address in turn (the last one from then on), as a name whose
    DNS answer changes between lookups does."""
    real, queue = socket.getaddrinfo, list(answers)

    def getaddrinfo(host, port, *args, **kwargs):
        if host != "pages.example":
            return real(host, port, *args, **kwargs)
        address = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]
    return mock.patch.object(socket, "getaddrinfo", getaddrinfo)


class FetchingPages(unittest.TestCase):
    def setUp(self):
        self.server = Server(lambda handler: ok(handler, b"<p>Hello</p>", "text/html"))
        self.addCleanup(self.server.close)
        self.url = f"http://pages.example:{self.server.port}/page"

    def test_a_name_that_resolves_to_this_computer_is_refused(self):
        with resolving("127.0.0.1"), self.assertRaises(ValueError):
            base.fetch_text(self.url)
        self.assertEqual(self.server.requests, [])

    def test_a_name_that_turns_local_after_the_check_is_refused(self):
        # Public when the address is checked, this computer when it is read (DNS rebinding).
        with resolving(PUBLIC, "127.0.0.1"), self.assertRaises(ValueError):
            base.fetch_text(self.url)
        self.assertEqual(self.server.requests, [])

    def test_the_connection_goes_to_the_checked_address_naming_the_host(self):
        # Treat 127.0.0.1 as public here, to see where the connection goes and what it says.
        with resolving("127.0.0.1"), mock.patch.object(base, "_is_public", lambda address: True):
            self.assertEqual(base.fetch_text(self.url), "Hello")
        self.assertEqual(self.server.requests[0]["host"], f"pages.example:{self.server.port}")

    def test_no_proxy_from_the_environment_is_used(self):
        proxy = Server(lambda handler: ok(handler, b"<p>From the proxy</p>", "text/html"))
        self.addCleanup(proxy.close)
        address = f"http://127.0.0.1:{proxy.port}"
        with resolving("127.0.0.1"), mock.patch.object(base, "_is_public", lambda address: True), \
                mock.patch.dict(os.environ, {"http_proxy": address, "HTTP_PROXY": address, "no_proxy": ""}):
            self.assertEqual(base.fetch_text(self.url), "Hello")
        self.assertEqual(proxy.requests, [])


def image_has_pdftotext() -> bool:
    image = "physlib-writer-sandbox:latest"
    return bool(shutil.which("docker")) and subprocess.run(
        ["docker", "run", "--rm", "--pull", "never", "--network", "none", image, "sh", "-c", "command -v pdftotext"],
        capture_output=True).returncode == 0


class ReadingPDFs(unittest.TestCase):
    def test_a_pdf_is_read_in_a_container_with_no_network_and_nothing_mounted(self):
        done = subprocess.CompletedProcess([], 0, stdout=b"Page one\f", stderr=b"")
        with mock.patch.object(base.subprocess, "run", return_value=done) as run:
            self.assertEqual(base.pdf_text(b"%PDF-1.7 ..."), "Page one\f")
        command, given = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(command[:2], ["docker", "run"])
        for setting in (["--network", "none"], ["--read-only"], ["--cap-drop", "ALL"]):
            self.assertTrue(any(command[i:i + len(setting)] == setting for i in range(len(command))), setting)
        self.assertNotIn("--mount", command)
        self.assertNotIn("-v", command)
        self.assertEqual(given["input"], b"%PDF-1.7 ...")   # the PDF goes in on its input

    def test_no_text_when_docker_fails(self):
        with mock.patch.object(base.subprocess, "run", side_effect=FileNotFoundError("docker")):
            self.assertIsNone(base.pdf_text(b"%PDF"))
        failed = subprocess.CompletedProcess([], 127, stdout=b"", stderr=b"pdftotext: not found")
        with mock.patch.object(base.subprocess, "run", return_value=failed):
            self.assertIsNone(base.pdf_text(b"%PDF"))

    @unittest.skipUnless(image_has_pdftotext(), "needs Docker and a sandbox image with pdftotext")
    def test_the_sandbox_image_reads_a_pdf(self):
        blank_page = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>"
                      b"endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>endobj\ntrailer<</Root 1 0 R>>\n")
        self.assertEqual(base.pdf_text(blank_page), "\f")


if __name__ == "__main__":
    unittest.main()
