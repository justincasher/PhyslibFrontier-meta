"""The review desk's endpoints over HTTP: who may call which, and a whole job from server to trusted reviewer.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import base64
import hashlib
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import review_desk as rd  # noqa: E402
import server  # noqa: E402
from core import Core  # noqa: E402
from reviewer_keys import ReviewerKeys  # noqa: E402
from submissions import Submissions  # noqa: E402
from votes import Votes  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
SERVER_TOKEN = "server-token"
VERSION = "abc123def4567890abcd1234"
try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    SIGNING = True
except ImportError:
    SIGNING = False


def public(key) -> str:
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                          serialization.PublicFormat.Raw)).decode()


class Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        reviewer_dir = cls.dir / "Reviewer"
        (reviewer_dir / "reviewer-keys").mkdir(parents=True)
        (reviewer_dir / "reviewer-keys" / "servers.json").write_text(json.dumps({"servers": [
            {"id": "reviewer-1", "encryption_key": "PUBLIC",
             "token_sha256": hashlib.sha256(SERVER_TOKEN.encode()).hexdigest()}]}))
        cls.pinned = {}
        cls.desk = rd.ReviewDesk(cls.dir / "desk.sqlite3", pinned=lambda: cls.pinned)
        handler = server.make_handler(
            frontend=ROOT / "Arena" / "public", submissions=Submissions(cls.dir / "s.sqlite3"),
            votes=Votes(cls.dir / "v.sqlite3"),
            core=Core("https://core/", "https://core/", "PhyslibFrontier", "main", cls.dir / "repo"),
            auth=None, maintainers={"alice"}, public_origin="https://arena.example", dev_login=None,
            reviewer_dir=reviewer_dir, data_dir=cls.dir,
            reviewer_keys=ReviewerKeys(cls.dir / "keys.sqlite3", reviewer_dir), review_desk=cls.desk)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def post(self, path, body, headers=None, data=None):
        data = json.dumps(body, ensure_ascii=False).encode() if data is None else data
        request = urllib.request.Request(self.base + path, data=data, method="POST",
                                         headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def as_reviewer(self, login, key, path, body):
        """A trusted reviewer's request, signed as their writer signs it (Writer/writer/review.py)."""
        data = json.dumps(body, ensure_ascii=False).encode()
        moment = str(int(time.time()))
        signature = base64.b64encode(key.sign(rd.request_text("POST", path, moment, data))).decode()
        return self.post(path, None, {"X-Reviewer-Login": login, "X-Reviewer-Time": moment,
                                      "X-Reviewer-Signature": signature}, data)

    def test_server_endpoints_need_a_servers_token(self):
        for headers in ({}, {"X-Reviewer": "reviewer-1", "Authorization": "Bearer wrong"},
                        {"X-Reviewer": "reviewer-2", "Authorization": f"Bearer {SERVER_TOKEN}"}):
            self.assertEqual(self.post("/api/desk/server/available", {"version": VERSION}, headers)[0], 401)
        ok = self.post("/api/desk/server/available", {"version": VERSION},
                       {"X-Reviewer": "reviewer-1", "Authorization": f"Bearer {SERVER_TOKEN}"})
        self.assertEqual(ok, (200, {"available": False}))

    @unittest.skipUnless(SIGNING, "needs cryptography (Arena/backend/requirements.txt)")
    def test_reviewer_endpoints_need_a_trusted_reviewers_signature(self):
        carol = Ed25519PrivateKey.generate()
        self.assertEqual(self.post("/api/desk/reviewer/me", {})[0], 401)
        status, answer = self.as_reviewer("carol", carol, "/api/desk/reviewer/me", {})
        self.assertEqual((status, answer["reason"]), (401, "not_trusted"))
        self.desk.set_trusted("carol", "alice", True)
        self.assertEqual(self.as_reviewer("carol", carol, "/api/desk/reviewer/me", {})[1]["reason"], "no_key")
        self.pinned["carol"] = [public(carol)]
        self.assertEqual(self.as_reviewer("carol", carol, "/api/desk/reviewer/me", {}),
                         (200, {"login": "carol", "trusted": True, "has_key": True,
                                "computer": rd.key_id(public(carol))}))
        # A run of the writer is a check-in of its own: its id (inside what's signed) goes with the computer's.
        self.assertEqual(self.as_reviewer("carol", carol, "/api/desk/reviewer/me", {"instance": "0123abcd"})[1]
                         ["computer"], rd.key_id(public(carol)) + ":0123abcd")
        # Someone else's key, or a server's token, isn't carol.
        self.assertEqual(self.as_reviewer("carol", Ed25519PrivateKey.generate(), "/api/desk/reviewer/me", {})[1]
                         ["reason"], "bad_signature")
        self.assertEqual(self.post("/api/desk/reviewer/me", {}, {"X-Reviewer": "reviewer-1",
                                                                 "Authorization": f"Bearer {SERVER_TOKEN}"})[0], 401)
        self.desk.set_trusted("carol", "alice", False)
        self.assertEqual(self.as_reviewer("carol", carol, "/api/desk/reviewer/me", {})[0], 401)
        self.pinned.pop("carol")

    @unittest.skipUnless(SIGNING, "needs cryptography (the reviewer's packages)")
    def test_a_whole_job_from_server_to_trusted_reviewer_and_back(self):
        """The reviewer server's own hand-off (Reviewer/app/desk.py) and a trusted reviewer, through these endpoints."""
        sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
        import desk
        erin = Ed25519PrivateKey.generate()
        self.pinned["erin"] = [public(erin)]
        self.desk.set_trusted("erin", "alice", True)
        version = desk.review_version(ROOT / "Reviewer" / "reviewer.toml")
        self.assertEqual(self.as_reviewer("erin", erin, "/api/desk/reviewer/online",
                                          {"capacity": 1, "version": version})[0], 200)

        class Keys:
            enabled, settings, _token, server_id = True, {"arena_url": self.base}, SERVER_TOKEN, "reviewer-1"
        server_side = desk.Desk({"desk": {"enabled": True, "take_seconds": 30, "answer_seconds": 30, "poll_seconds": 0.2,
                                          "reviewers": [{"login": "erin", "public_key": public(erin)}]}},
                                Keys(), lambda message: None)
        self.assertTrue(server_side.online(version))
        pages = {"Code": {"Basic.md": "rules ∀ ℝ"}}
        payload = {"version": version, "change_number": 99, "patch_set": 1, "revision": "abc",
                   "change": "lemma l (x : ℝ) : ∀ y, x ≤ x := by intro; rfl\n" * 9000,   # ~500 KB of Lean
                   "security_prompt": "sec", "code_prompt": "code", "pages": pages}
        found = {}
        worker = threading.Thread(target=lambda: found.setdefault("ai", server_side.hand_off(payload, "bob", RuntimeError)))
        worker.start()
        job = None
        for _ in range(100):
            status, body = self.as_reviewer("erin", erin, "/api/desk/reviewer/take", {"version": version})
            if body.get("job"):
                job = body["job"]
                break
            threading.Event().wait(0.1)
        self.assertIsNotNone(job)
        self.assertEqual(job["payload"]["change"], payload["change"])   # the Unicode arrives as it was sent
        self.assertEqual(desk.fingerprint(job["payload"]), job["fingerprint"])
        result = {"version": version, "backend": "claude", "model": "m", "security": {"decision": "pass", "reason": ""},
                  "pages": {"Code": {"Basic.md": {"applies": True, "score": 5, "points": []}}}}
        signed = base64.b64encode(erin.sign(desk.signed_text(job["fingerprint"], job["id"], result))).decode()
        self.assertEqual(self.as_reviewer("erin", erin, "/api/desk/reviewer/answer",
                                          {"id": job["id"], "fingerprint": job["fingerprint"], "result": result,
                                           "signature": signed})[0], 200)
        worker.join(timeout=30)
        ai = found.get("ai")
        self.assertIsNotNone(ai)
        self.assertEqual(ai.reviewer, "erin")
        self.assertEqual(ai.security_review("sec", payload["change"])["decision"], "pass")
        self.desk.set_trusted("erin", "alice", False)
        self.pinned.pop("erin")

    def test_making_someone_trusted_needs_a_signed_in_browser_from_the_arena(self):
        # No one is signed in (and this Arena has no sign-in): refused before anything is read.
        self.assertEqual(self.post("/api/trusted", {"login": "mallory", "trusted": True})[0], 403)
        self.assertFalse(self.desk.is_trusted("mallory"))


if __name__ == "__main__":
    unittest.main()
