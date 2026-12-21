"""Reviewer keys on the Arena (backend/reviewer_keys.py): adding, choosing one for a review, reports.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import base64
import hashlib
import json
import sys
import tempfile
import unittest
import unittest.mock
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import reviewer_keys as rk  # noqa: E402

TOKEN = "server-token"
CIPHERTEXT = base64.b64encode(b"\x01" + b"x" * 1200).decode()      # the first format: Anthropic keys only
CIPHERTEXT_V2 = base64.b64encode(b"\x02" + b"x" * 1200).decode()   # with the provider sealed in


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class ReviewerKeysTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "reviewer-keys").mkdir()
        (self.dir / "reviewer-keys" / "servers.json").write_text(json.dumps({"servers": [
            {"id": "reviewer-1", "encryption_key": "PUBLIC", "token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest()}]}))
        self.clock = Clock()
        self.keys = rk.ReviewerKeys(self.dir / "keys.sqlite3", self.dir, self.clock)

    def add(self, owner="alice", scope="anyone", limit=2, **extra):
        payload = {"id": str(uuid.uuid4()), "scope": scope, "hint": "abcd", "daily_limit": limit, "consent": True,
                   "consent_version": rk.CONSENT_VERSION, "ciphertexts": {"reviewer-1": CIPHERTEXT}, **extra}
        return self.keys.add(owner, payload)

    def test_servers_prove_who_they_are_with_their_token(self):
        self.assertEqual(self.keys.server_for("reviewer-1", f"Bearer {TOKEN}"), "reviewer-1")
        self.assertIsNone(self.keys.server_for("reviewer-1", "Bearer wrong"))
        self.assertIsNone(self.keys.server_for("reviewer-2", f"Bearer {TOKEN}"))
        self.assertIsNone(self.keys.server_for("reviewer-1", None))

    def test_adding_checks_what_was_sent(self):
        for bad in ({"scope": "everyone"}, {"consent": False}, {"daily_limit": 0}, {"daily_limit": 501},
                    {"hint": "too long"}, {"ciphertexts": {}}, {"ciphertexts": {"reviewer-1": "not base64!"}},
                    {"id": "not-a-uuid"}):
            with self.assertRaises(ValueError, msg=bad):
                self.add(**bad)
        for _ in range(rk.MAX_PER_PERSON):
            self.add()
        with self.assertRaises(ValueError):
            self.add()
        self.assertEqual(len(self.keys.mine("alice")), rk.MAX_PER_PERSON)
        self.assertNotIn("ciphertexts", self.keys.mine("alice")[0])   # never shown back

    def test_the_authors_own_key_comes_first_then_anyone_keys(self):
        mine = self.add(owner="Bob", scope="own")
        shared = self.add(owner="alice", scope="anyone")
        self.assertEqual(self.keys.lease("reviewer-1", "bob")["id"], mine["id"])   # logins match case-insensitively
        self.assertEqual(self.keys.lease("reviewer-1", "carol")["id"], shared["id"])   # bob's key isn't for carol

    def test_own_keys_are_only_for_their_owner(self):
        self.add(owner="bob", scope="own")
        self.assertIsNone(self.keys.lease("reviewer-1", "carol"))
        self.assertIsNone(self.keys.lease("reviewer-1", ""))

    def test_daily_limit_pause_and_new_day(self):
        key = self.add(limit=2)
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))
        self.assertIsNone(self.keys.lease("reviewer-1", "x"))   # 2 a day
        self.assertEqual(self.keys.mine("alice")[0]["reviews_today"], 2)
        self.clock.now += 86400
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))   # a new day
        self.keys.update("alice", {"id": key["id"], "paused": True})
        self.assertIsNone(self.keys.lease("reviewer-1", "x"))
        self.keys.update("alice", {"id": key["id"], "paused": False, "daily_limit": 5})
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))
        self.assertEqual(self.keys.mine("alice")[0]["total_reviews"], 4)

    def test_one_author_has_at_most_so_many_reviews_a_day_on_keys_open_to_anyone(self):
        self.keys.anyone_per_author = 2
        key = self.add(limit=50)
        mine = self.add(owner="mallory", scope="own", limit=50)
        first = self.keys.lease("reviewer-1", "carol", change=1, patch_set=1)
        self.assertIsNotNone(self.keys.lease("reviewer-1", "Carol", change=1, patch_set=2))
        self.assertIsNone(self.keys.lease("reviewer-1", "carol", change=1, patch_set=3))   # 2 a day for carol
        self.assertIsNotNone(self.keys.lease("reviewer-1", "dave", change=2, patch_set=1))   # others aren't held up
        self.keys.report("reviewer-1", {"id": key["id"], "state": "", "used": False, "use": first["use"]})
        self.assertIsNotNone(self.keys.lease("reviewer-1", "carol", change=1, patch_set=3))   # one given back
        for patch_set in range(5):   # someone's own key isn't counted
            self.assertEqual(self.keys.lease("reviewer-1", "mallory", change=3, patch_set=patch_set)["id"], mine["id"])
        self.clock.now += 86400
        self.assertIsNotNone(self.keys.lease("reviewer-1", "carol", change=1, patch_set=4))   # a new day

    def test_an_unused_review_is_given_back(self):
        key = self.add(limit=1)
        self.keys.lease("reviewer-1", "x")
        self.assertTrue(self.keys.report("reviewer-1", {"id": key["id"], "state": "", "used": False}))
        self.assertEqual(self.keys.mine("alice")[0]["reviews_today"], 0)
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))

    def test_failed_keys_rest_or_wait_for_their_owner(self):
        key = self.add(limit=50)
        self.keys.report("reviewer-1", {"id": key["id"], "state": "rate_limited", "message": "slow down"})
        self.assertIsNone(self.keys.lease("reviewer-1", "x"))
        self.assertIsNotNone(self.keys.mine("alice")[0]["resting_until"])
        self.clock.now += 3601
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))   # rested for an hour
        self.keys.report("reviewer-1", {"id": key["id"], "state": "invalid", "message": "refused"})
        self.clock.now += 10 * 86400
        self.assertIsNone(self.keys.lease("reviewer-1", "x"))   # refused: until its owner retries
        self.assertEqual(self.keys.mine("alice")[0]["message"], "refused")
        self.keys.update("alice", {"id": key["id"], "retry": True})
        self.assertIsNotNone(self.keys.lease("reviewer-1", "x"))

    def test_reports_are_checked(self):
        key = self.add()
        with self.assertRaises(ValueError):
            self.keys.report("reviewer-1", {"id": key["id"], "state": "made-up"})
        self.assertFalse(self.keys.report("reviewer-2", {"id": key["id"], "state": "working"}))   # not encrypted for it
        self.assertFalse(self.keys.report("reviewer-1", {"id": "nope", "state": "working"}))

    def test_only_the_owner_changes_or_deletes_a_key(self):
        key = self.add(owner="alice")
        with self.assertRaises(KeyError):
            self.keys.update("mallory", {"id": key["id"], "paused": True})
        with self.assertRaises(KeyError):
            self.keys.delete("mallory", key["id"])
        self.keys.delete("alice", key["id"])
        self.assertEqual(self.keys.mine("alice"), [])
        self.assertIsNone(self.keys.lease("reviewer-1", "x"))

    def test_keys_say_whose_they_are_and_servers_lease_only_what_they_can_use(self):
        claude = self.add(owner="alice")
        gpt = self.add(owner="bob", provider="openai", ciphertexts={"reviewer-1": CIPHERTEXT_V2})
        self.assertEqual(self.keys.mine("bob")[0]["provider"], "openai")
        self.assertEqual(self.keys.lease("reviewer-1", "x", ["openai"])["id"], gpt["id"])
        self.assertEqual(self.keys.lease("reviewer-1", "x", ["openai"])["provider"], "openai")
        self.assertEqual(self.keys.lease("reviewer-1", "x", ["anthropic"])["id"], claude["id"])
        self.assertIsNone(self.keys.lease("reviewer-1", "x", ["openai"]))   # 2 a day, both used
        # A server that names no providers predates OpenAI keys: it gets Anthropic keys only.
        other = self.add(owner="carol", provider="openai", ciphertexts={"reviewer-1": CIPHERTEXT_V2})
        self.assertNotEqual(self.keys.lease("reviewer-1", "x")["id"], other["id"])
        with self.assertRaises(ValueError):
            self.keys.lease("reviewer-1", "x", ["made-up"])

    def test_an_openai_key_must_have_its_provider_sealed_in(self):
        with self.assertRaises(ValueError):   # the first format has no provider in it: Anthropic keys only
            self.add(provider="openai")
        with self.assertRaises(ValueError):
            self.add(provider="google", ciphertexts={"reviewer-1": CIPHERTEXT_V2})
        self.assertEqual(self.add(ciphertexts={"reviewer-1": CIPHERTEXT_V2})["provider"], "anthropic")
        self.assertIn("OpenAI API key", self.keys.setup()["consent"]["openai"]["anyone"])
        self.assertIn("the OpenAI dashboard", self.keys.setup()["consent"]["openai"]["own"])

    def test_keys_added_before_providers_are_anthropic_keys(self):
        import sqlite3
        old = self.dir / "old.sqlite3"
        conn = sqlite3.connect(old)
        conn.executescript(rk.SCHEMA.replace("    provider TEXT NOT NULL DEFAULT 'anthropic',   -- whose API key it is: "
                                             "\"anthropic\" or \"openai\"\n", ""))
        self.assertNotIn("provider", {row[1] for row in conn.execute("PRAGMA table_info(reviewer_keys)")})
        conn.execute("INSERT INTO reviewer_keys (id, owner, created_at, scope, daily_limit, hint, consent_version, "
                     "ciphertexts) VALUES ('k', 'alice', 0, 'anyone', 5, 'abcd', 1, ?)",
                     (json.dumps({"reviewer-1": CIPHERTEXT}),))
        conn.commit()
        conn.close()
        keys = rk.ReviewerKeys(old, self.dir, self.clock)
        self.assertEqual(keys.mine("alice")[0]["provider"], "anthropic")
        self.assertEqual(keys.lease("reviewer-1", "x")["provider"], "anthropic")

    def test_each_use_is_recorded_for_its_owner_with_the_change_it_reviewed(self):
        key = self.add(limit=50)
        first = self.keys.lease("reviewer-1", "x", change=92, patch_set=2)
        second = self.keys.lease("reviewer-1", "x", change=93, patch_set=1)
        self.assertIsInstance(first["use"], int)
        self.assertEqual([(u["change"], u["patch_set"]) for u in self.keys.mine("alice")[0]["uses"]], [(93, 1), (92, 2)])
        # A key given back unused drops off its owner's list; another server can't drop someone else's use.
        self.assertTrue(self.keys.report("reviewer-1", {"id": key["id"], "state": "", "used": False, "use": second["use"]}))
        self.assertEqual([u["change"] for u in self.keys.mine("alice")[0]["uses"]], [92])
        other = self.add(owner="bob", limit=50)
        self.keys.report("reviewer-1", {"id": other["id"], "state": "", "used": False, "use": first["use"]})
        self.assertEqual([u["change"] for u in self.keys.mine("alice")[0]["uses"]], [92])
        self.keys.delete("bob", other["id"])   # alice's key alone from here, so every lease is hers
        # A server that doesn't say which change records nothing, and only the latest uses are kept.
        self.keys.lease("reviewer-1", "x")
        self.assertEqual(len(self.keys.mine("alice")[0]["uses"]), 1)
        with unittest.mock.patch.object(rk, "USES_SHOWN", 3):
            for number in range(100, 105):
                self.keys.lease("reviewer-1", "x", change=number, patch_set=1)
            self.assertEqual([u["change"] for u in self.keys.mine("alice")[0]["uses"]], [104, 103, 102])
        self.keys.forget("alice")
        import sqlite3
        self.assertEqual(sqlite3.connect(self.dir / "keys.sqlite3").execute(
            "SELECT COUNT(*) FROM reviewer_key_uses").fetchone()[0], 0)

    def test_being_named_on_reviews_is_the_owners_choice(self):
        quiet = self.add()
        self.assertFalse(quiet["named"])
        self.assertFalse(self.keys.lease("reviewer-1", "x")["named"])
        loud = self.add(owner="bob", named=True)
        self.assertTrue(loud["named"])
        with self.assertRaises(ValueError):
            self.add(named="yes")
        self.keys.update("alice", {"id": quiet["id"], "named": True})
        self.assertTrue(self.keys.mine("alice")[0]["named"])
        with self.assertRaises(ValueError):
            self.keys.update("alice", {"id": quiet["id"], "named": 1})

    def test_keys_added_before_naming_was_a_choice_are_not_named(self):
        import sqlite3
        old = self.dir / "before-naming.sqlite3"
        conn = sqlite3.connect(old)
        conn.executescript(rk.SCHEMA.replace(",\n    named INTEGER NOT NULL DEFAULT 0   -- whether the reviews it does "
                                             "name its owner, as they chose\n", "\n"))
        self.assertNotIn("named", {row[1] for row in conn.execute("PRAGMA table_info(reviewer_keys)")})
        conn.execute("INSERT INTO reviewer_keys (id, owner, created_at, scope, daily_limit, hint, consent_version, "
                     "ciphertexts) VALUES ('k', 'alice', 0, 'anyone', 5, 'abcd', 2, ?)",
                     (json.dumps({"reviewer-1": CIPHERTEXT}),))
        conn.commit()
        conn.close()
        keys = rk.ReviewerKeys(old, self.dir, self.clock)
        self.assertFalse(keys.mine("alice")[0]["named"])
        self.assertFalse(keys.lease("reviewer-1", "x")["named"])

    def test_closed_without_servers(self):
        (self.dir / "reviewer-keys" / "servers.json").write_text('{"servers": []}')
        with self.assertRaises(ValueError):
            self.add()
        self.assertEqual(self.keys.setup()["servers"], [])


if __name__ == "__main__":
    unittest.main()
