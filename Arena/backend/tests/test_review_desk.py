"""The review desk (review_desk.py): trusted reviewers, their signed requests and check-ins, and the jobs
reviewer servers hand them.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import base64
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    SIGNING = True
except ImportError:
    SIGNING = False

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import review_desk as rd  # noqa: E402

VERSION = "abc123def4567890abcd1234"
FINGERPRINT = "f" * 64


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


PINNED = {"alice": ["A" * 43 + "="], "bob": ["B" * 43 + "="], "dave": []}


class Desk(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.desk = rd.ReviewDesk(Path(tempfile.mkdtemp()) / "desk.sqlite3", self.clock, pinned=lambda: PINNED)

    def trusted(self, login="alice", capacity=1):
        self.desk.set_trusted(login, "maintainer", True)
        self.desk.check_in(login, capacity, VERSION)

    def job(self, change=10, version=VERSION, server="reviewer-1"):
        return self.desk.post(server, {"change_number": change, "patch_set": 2, "version": version, "change": "diff"},
                              FINGERPRINT, "bob")

    def test_removing_trust_ends_everything(self):
        self.trusted()
        job = self.job()
        self.assertEqual(self.desk.take("alice", VERSION)["id"], job)
        self.desk.set_trusted("alice", "maintainer", False)
        self.assertEqual(self.desk.status("reviewer-1", job)["state"], "lapsed")
        self.assertFalse(self.desk.available(VERSION))

    def test_available_only_when_online_with_the_same_version_and_room(self):
        self.assertFalse(self.desk.available(VERSION))
        self.trusted(capacity=1)
        self.assertTrue(self.desk.available(VERSION))
        self.assertFalse(self.desk.available("0" * 24))   # another review version
        self.job()
        self.desk.take("alice", VERSION)
        self.assertFalse(self.desk.available(VERSION))      # busy: capacity 1
        self.clock.now += rd.ONLINE_SECONDS + 1
        self.assertFalse(self.desk.available(VERSION))      # the check-in lapsed

    def test_take_answer_and_status(self):
        self.trusted()
        job = self.job()
        self.assertIsNone(self.desk.take("alice", "0" * 24))   # only jobs of its own version
        taken = self.desk.take("alice", VERSION)
        self.assertEqual((taken["id"], taken["fingerprint"], taken["payload"]["change"]), (job, FINGERPRINT, "diff"))
        self.assertIsNone(self.desk.take("alice", VERSION))     # nothing else open
        with self.assertRaises(KeyError):
            self.desk.answer("carol", job, FINGERPRINT, {"error": "not mine"}, "sig")   # only its reviewer answers
        self.desk.answer("alice", job, FINGERPRINT, {"security": {"decision": "pass", "reason": ""}, "pages": {}}, "sig")
        status = self.desk.status("reviewer-1", job)
        self.assertEqual((status["state"], status["reviewer"], status["fingerprint"]), ("done", "alice", FINGERPRINT))
        self.assertEqual(self.desk.status("reviewer-2", job)["state"], "missing")   # only its own server reads it

    def test_a_reservation_runs_out(self):
        self.trusted()
        job = self.job()
        self.desk.take("alice", VERSION)
        self.clock.now += rd.RESERVE_SECONDS + 1
        self.desk.check_in("alice", 1, VERSION)
        self.assertEqual(self.desk.status("reviewer-1", job)["state"], "lapsed")
        with self.assertRaises(KeyError):
            self.desk.answer("alice", job, FINGERPRINT, {"error": "too late"}, "sig")

    def test_going_offline_gives_jobs_back_to_the_server(self):
        self.trusted()
        job = self.job()
        self.desk.take("alice", VERSION)
        self.desk.check_out("alice")
        self.assertEqual(self.desk.status("reviewer-1", job)["state"], "lapsed")

    def test_a_newer_job_for_a_change_replaces_an_open_one(self):
        first = self.job()
        second = self.job()
        self.assertEqual(self.desk.status("reviewer-1", first)["state"], "cancelled")
        self.assertEqual(self.desk.status("reviewer-1", second)["state"], "open")

    def test_what_is_refused(self):
        self.desk.set_trusted("alice", "m", True)
        for capacity in (0, rd.MAX_CAPACITY + 1, "2", True):
            with self.assertRaises(ValueError):
                self.desk.check_in("alice", capacity, VERSION)
        with self.assertRaises(ValueError):
            self.desk.check_in("alice", 1, "not a version")
        with self.assertRaises(ValueError):
            self.desk.post("reviewer-1", {"change_number": "10", "patch_set": 1, "version": VERSION}, FINGERPRINT, "b")
        with self.assertRaises(ValueError):
            self.desk.post("reviewer-1", {"change_number": 10, "patch_set": 1, "version": VERSION,
                                          "change": "x" * (rd.MAX_PAYLOAD + 1)}, FINGERPRINT, "b")
        with self.assertRaises(ValueError):
            self.desk.set_trusted("not a login!", "m", True)

    def test_a_reviewer_of_only_their_own_changes_takes_only_those(self):
        self.desk.set_trusted("bob", "maintainer", True)
        self.desk.check_in("bob", 1, VERSION, own_only=True)
        self.assertTrue(self.desk.available(VERSION, "bob"))
        self.assertTrue(self.desk.available(VERSION, "BOB"))          # logins match whatever their case
        self.assertFalse(self.desk.available(VERSION, "carol"))       # the server won't wait for bob on carol's
        carols = self.desk.post("reviewer-1", {"change_number": 11, "patch_set": 1, "version": VERSION}, FINGERPRINT,
                                "carol")
        self.assertIsNone(self.desk.take("bob", VERSION))
        bobs = self.job(change=12)                                     # uploaded by bob
        self.assertEqual(self.desk.take("bob", VERSION)["id"], bobs)
        self.assertEqual(self.desk.status("reviewer-1", carols)["state"], "open")
        with self.assertRaises(ValueError):
            self.desk.check_in("bob", 1, VERSION, own_only="yes")

    def test_only_reviewers_with_a_listed_key_go_online(self):
        self.desk.set_trusted("dave", "m", True)
        with self.assertRaises(ValueError):
            self.desk.check_in("dave", 1, VERSION)        # trusted on the Arena, but no key in reviewer.toml
        self.trusted()
        self.assertEqual({k: v["has_key"] for k, v in self.desk.trusted().items()}, {"alice": True, "dave": False})

    def test_a_paused_reviewer_takes_nothing_new_but_keeps_what_it_holds(self):
        self.trusted(capacity=2)
        job = self.job()
        self.desk.take("alice", VERSION)
        self.desk.check_in("alice", 2, VERSION, paused=True)
        self.assertFalse(self.desk.available(VERSION))
        self.job(change=20)
        self.assertIsNone(self.desk.take("alice", VERSION))
        self.assertEqual(self.desk.status("reviewer-1", job)["state"], "reserved")   # still theirs to finish

    def test_a_server_can_have_only_so_many_jobs_waiting(self):
        for change in range(rd.MAX_OPEN_PER_SERVER):
            self.job(change=change)
        with self.assertRaises(ValueError):
            self.job(change=999)

    def test_each_computer_has_its_own_check_in_and_jobs(self):
        self.desk.set_trusted("alice", "maintainer", True)
        self.desk.check_in("alice", 1, VERSION, computer="desktop")
        self.desk.check_in("alice", 1, VERSION, own_only=True, computer="laptop")
        first, second = self.job(change=1), self.job(change=2)
        self.assertEqual(self.desk.take("alice", VERSION, "desktop")["id"], first)
        self.assertIsNone(self.desk.take("alice", VERSION, "desktop"))     # the desktop's one slot is full
        self.assertIsNone(self.desk.take("alice", VERSION, "laptop"))      # the laptop only reviews alice's own
        with self.assertRaises(KeyError):                                  # only the computer holding it answers
            self.desk.answer("alice", first, FINGERPRINT, {"error": "x"}, "sig", "laptop")
        self.desk.check_out("alice", "laptop")                             # the laptop stopping leaves the desktop's
        self.assertEqual(self.desk.status("reviewer-1", first)["state"], "reserved")
        self.assertEqual(self.desk.trusted()["alice"]["computers_online"], 1)
        self.desk.answer("alice", first, FINGERPRINT, {"error": "x"}, "sig", "desktop")
        self.assertEqual(self.desk.status("reviewer-1", second)["state"], "open")

    def test_two_runs_on_one_computer_are_separate_check_ins(self):
        self.desk.set_trusted("alice", "maintainer", True)
        self.desk.check_in("alice", 1, VERSION, computer="desktop:run1")                 # review
        self.desk.check_in("alice", 1, VERSION, own_only=True, computer="desktop:run2")  # write-review
        mine, theirs = self.job(change=1, server="reviewer-1"), self.desk.post(
            "reviewer-1", {"change_number": 2, "patch_set": 1, "version": VERSION}, FINGERPRINT, "alice")
        self.assertEqual(self.desk.take("alice", VERSION, "desktop:run1")["id"], mine)    # anyone's
        self.assertEqual(self.desk.take("alice", VERSION, "desktop:run2")["id"], theirs)  # its own, despite run1 busy
        self.desk.check_out("alice", "desktop:run2")                                      # write-review ends
        self.assertEqual(self.desk.status("reviewer-1", mine)["state"], "reserved")       # review's job untouched
        self.assertEqual(self.desk.trusted()["alice"]["computers_online"], 1)

    def test_deleting_an_account_forgets_the_trust(self):
        self.trusted()
        self.assertEqual(self.desk.forget("alice"), {"trusted_reviewer": 1})
        self.assertFalse(self.desk.is_trusted("alice"))


@unittest.skipUnless(SIGNING, "needs cryptography (Arena/backend/requirements.txt)")
class SignedRequests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.key = Ed25519PrivateKey.generate()
        public = base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.Raw,
                                                                     serialization.PublicFormat.Raw)).decode()
        self.pinned = {"alice": [public]}
        self.desk = rd.ReviewDesk(Path(tempfile.mkdtemp()) / "desk.sqlite3", self.clock, pinned=lambda: self.pinned)
        self.desk.set_trusted("Alice", "maintainer", True)

    def signed(self, body=b"{}", path="/api/desk/reviewer/take", moment=None, key=None):
        moment = str(int(self.clock.now if moment is None else moment))
        signature = base64.b64encode((key or self.key).sign(rd.request_text("POST", path, moment, body))).decode()
        return moment, signature

    def test_a_trusted_reviewer_signing_with_their_listed_key(self):
        moment, signature = self.signed()
        self.assertEqual(self.desk.reviewer_for("alice", moment, signature, "POST", "/api/desk/reviewer/take", b"{}"),
                         ("Alice", rd.key_id(self.pinned["alice"][0]), ""))

    def test_what_is_refused_and_why(self):
        moment, signature = self.signed()
        cases = [
            (("alice", moment, signature, "POST", "/api/desk/reviewer/answer", b"{}"), "bad_signature"),  # other path
            (("alice", moment, signature, "POST", "/api/desk/reviewer/take", b'{"x":1}'), "bad_signature"),  # body
            (("alice", *self.signed(key=Ed25519PrivateKey.generate()), "POST", "/api/desk/reviewer/take", b"{}"),
             "bad_signature"),                                                                        # someone else
            (("alice", *self.signed(moment=self.clock.now - rd.REQUEST_SECONDS - 1), "POST",
              "/api/desk/reviewer/take", b"{}"), "stale"),
            (("carol", moment, signature, "POST", "/api/desk/reviewer/take", b"{}"), "not_trusted"),
            (("alice", moment, None, "POST", "/api/desk/reviewer/take", b"{}"), "bad_signature"),
        ]
        for arguments, reason in cases:
            self.assertEqual(self.desk.reviewer_for(*arguments), (None, "", reason), arguments)
        self.desk.set_trusted("carol", "maintainer", True)
        self.assertEqual(self.desk.reviewer_for("carol", moment, signature, "POST", "/api/desk/reviewer/take", b"{}"),
                         (None, "", "no_key"))

    def test_a_request_counts_only_once(self):
        moment, signature = self.signed()
        arguments = ("alice", moment, signature, "POST", "/api/desk/reviewer/take", b"{}")
        self.assertEqual(self.desk.reviewer_for(*arguments)[0], "Alice")
        self.assertEqual(self.desk.reviewer_for(*arguments), (None, "", "replayed"))

    def test_removing_trust_or_the_key_stops_them_at_once(self):
        self.desk.set_trusted("alice", "maintainer", False)
        self.assertEqual(self.desk.reviewer_for("alice", *self.signed(), "POST", "/api/desk/reviewer/take", b"{}")[2],
                         "not_trusted")
        self.desk.set_trusted("alice", "maintainer", True)
        self.pinned = {}
        self.assertEqual(self.desk.reviewer_for("alice", *self.signed(), "POST", "/api/desk/reviewer/take", b"{}")[2],
                         "no_key")

    def test_one_key_per_computer(self):
        laptop = Ed25519PrivateKey.generate()
        laptop_public = base64.b64encode(laptop.public_key().public_bytes(serialization.Encoding.Raw,
                                                                          serialization.PublicFormat.Raw)).decode()
        self.pinned["alice"].append(laptop_public)
        desktop = self.desk.reviewer_for("alice", *self.signed(), "POST", "/api/desk/reviewer/take", b"{}")
        other = self.desk.reviewer_for("alice", *self.signed(key=laptop), "POST", "/api/desk/reviewer/take", b"{}")
        self.assertEqual((desktop[0], other[0]), ("Alice", "Alice"))
        self.assertNotEqual(desktop[1], other[1])     # told apart, by key
        self.pinned["alice"].remove(laptop_public)    # removing one computer's line stops only that one
        self.assertEqual(self.desk.reviewer_for("alice", *self.signed(key=laptop), "POST", "/api/desk/reviewer/take",
                                                b"{}")[2], "bad_signature")
        self.clock.now += 1   # a new request (the same one again would be a replay)
        self.assertEqual(self.desk.reviewer_for("alice", *self.signed(), "POST", "/api/desk/reviewer/take", b"{}")[0],
                         "Alice")

    def test_the_writer_signs_the_same_text(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Reviewer" / "app"))
        import desk
        self.assertEqual(desk.request_text("POST", "/p", "1", b"x"), rd.request_text("POST", "/p", "1", b"x"))


if __name__ == "__main__":
    unittest.main()
