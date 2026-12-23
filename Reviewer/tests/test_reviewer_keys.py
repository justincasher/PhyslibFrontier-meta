"""Reviewer keys on the reviewer (it has no API key of its own): decrypting in the key process
(app/keyholder.py), switching keys during a review (app/reviewer_keys.py), the reviews on an OpenAI
key (app/ai.py), and keeping a change with the provider that reviewed it first (app/main.py).

Needs the reviewer's packages (app/requirements.txt); skipped without them. The browser's side
(Arena/web/src/keys/reviewer-key-encrypt.js) is checked too when Node is installed.

Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
try:
    import cryptography  # noqa: F401
    import anthropic  # noqa: F401
    import keyholder
    import reviewer_keys
    from ai import ReviewUnavailable
    PACKAGES = True
except ImportError:
    PACKAGES = False

KEY_ID = "11111111-2222-4333-8444-555555555555"
API_KEY = "sk-ant-api03-test-key-not-real-0000"


def encrypt(public: str, api_key: str, key_id: str, owner: str, scope: str, provider: str = "anthropic",
            version: int = 2) -> str:
    """The browser's encryption (reviewer-key-encrypt.js), in Python, for the tests."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    raw = base64.b64decode(public)
    pk_x, pk_m = raw[:32], raw[32:]
    ss_m, ct_m = mlkem.MLKEM768PublicKey.from_public_bytes(pk_m).encapsulate()
    ephemeral = x25519.X25519PrivateKey.generate()
    ct_x = ephemeral.public_key().public_bytes_raw()
    ss_x = ephemeral.exchange(x25519.X25519PublicKey.from_public_bytes(pk_x))
    shared = hashlib.sha3_256(ss_m + ss_x + ct_x + pk_x + keyholder.XWING_LABEL).digest()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=keyholder.HKDF_INFO).derive(shared)
    nonce = os.urandom(12)
    sealed = AESGCM(key).encrypt(nonce, api_key.encode(),
                                 keyholder.associated_data(key_id, owner, scope, provider, version))
    return base64.b64encode(bytes([version]) + ct_x + ct_m + nonce + sealed).decode()


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (cryptography, anthropic)")
class KeyProcess(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.private = self.dir / "reviewer-keys" / "private-key"
        self.public = keyholder.public_key(self.private)

    def test_the_key_pair_is_made_once_readable_only_by_its_owner(self):
        self.assertEqual(len(base64.b64decode(self.public)), 32 + 1184)
        self.assertEqual(self.private.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.private.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(keyholder.public_key(self.private), self.public)   # the same pair next time

    def test_decrypts_only_with_the_id_owner_scope_and_provider_it_was_encrypted_with(self):
        ciphertext = encrypt(self.public, API_KEY, KEY_ID, "Alice", "own", "openai")
        self.assertEqual(keyholder.decrypt(ciphertext, KEY_ID, "alice", "own", "openai", self.private), API_KEY)
        for changed in ((KEY_ID, "alice", "anyone", "openai"), (KEY_ID, "mallory", "own", "openai"),
                        ("11111111-2222-4333-8444-555555555556", "alice", "own", "openai"),
                        (KEY_ID, "alice", "own", "anthropic")):   # relabelled as another provider's
            with self.assertRaises(ValueError):
                keyholder.decrypt(ciphertext, *changed, path=self.private)
        other = self.dir / "other" / "private-key"
        keyholder.public_key(other)
        with self.assertRaises(ValueError):   # another server's key can't read it
            keyholder.decrypt(ciphertext, KEY_ID, "alice", "own", "openai", other)

    def test_keys_in_the_first_format_are_anthropic_keys(self):
        ciphertext = encrypt(self.public, API_KEY, KEY_ID, "alice", "own", version=1)
        self.assertEqual(keyholder.decrypt(ciphertext, KEY_ID, "alice", "own", "anthropic", self.private), API_KEY)
        with self.assertRaises(ValueError):   # it has no provider sealed in, so it can't be passed off as OpenAI's
            keyholder.decrypt(ciphertext, KEY_ID, "alice", "own", "openai", self.private)

    @unittest.skipUnless(shutil.which("node"), "needs Node, to run the browser's encryption")
    def test_the_browsers_encryption_decrypts_here(self):
        script = (f"import {{ encryptKey }} from {json.dumps(str(ROOT / 'Arena/web/src/keys/reviewer-key-encrypt.js'))};\n"
                  f"console.log(await encryptKey({json.dumps(self.public)}, {json.dumps(API_KEY)}, "
                  f"{{ id: {json.dumps(KEY_ID)}, owner: 'Alice', scope: 'anyone', provider: 'openai' }}));")
        result = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(keyholder.decrypt(result.stdout.strip(), KEY_ID, "alice", "anyone", "openai", self.private),
                         API_KEY)

    def request(self, op="security", scope="own", provider="anthropic"):
        return {"key": {"id": KEY_ID, "owner": "alice", "scope": scope, "provider": provider,
                        "ciphertext": encrypt(self.public, API_KEY, KEY_ID, "alice", scope, provider)},
                "op": op, "args": {"prompt": "p", "change": "c"}, "cfg": {"ai": {"model": "m"}}}

    def test_refuses_a_reviewer_key_it_cannot_protect(self):
        with mock.patch.object(keyholder, "harden", return_value=["mlockall: not allowed"]):
            self.assertEqual(keyholder.run(self.request()), {"refused": "mlockall: not allowed"})

    def test_decrypts_checks_and_uses_the_key_returning_only_results(self):
        used = []

        class FakeReviewer:   # stands in for ai.AIReviewer and ai.OpenAIReviewer: no call leaves this test
            api_error = RuntimeError

            def __init__(self, provider, api_key, cfg):
                used.append((provider, api_key))

            def check_key(self):
                pass

            def security_review(self, prompt, change):
                return {"verdict": "pass"}

        with mock.patch.object(keyholder, "harden", return_value=[]), \
                mock.patch.object(keyholder, "PRIVATE_KEY", self.private), mock.patch("ai.reviewer_for", FakeReviewer):
            outcome = keyholder.run(self.request())
            self.assertEqual(outcome, {"result": {"verdict": "pass"}})
            self.assertEqual(keyholder.run(self.request(provider="openai")), {"result": {"verdict": "pass"}})
            self.assertEqual(used, [("anthropic", API_KEY), ("openai", API_KEY)])
            self.assertNotIn(API_KEY, json.dumps(outcome))
            tampered = self.request()
            tampered["key"]["scope"] = "anyone"   # as if the Arena widened it
            self.assertEqual(keyholder.run(tampered)["key_problem"][0], "unreadable")

    def test_the_hardening_on_this_computer(self):
        problems = keyholder.harden()
        if sys.platform.startswith("linux") and not problems:
            self.assertEqual(__import__("resource").getrlimit(__import__("resource").RLIMIT_CORE), (0, 0))
        else:
            self.assertTrue(problems)   # not Linux, or no memlock room: it says so, and refuses reviewer keys


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (cryptography, anthropic)")
class SwitchingKeys(unittest.TestCase):
    def setUp(self):
        self.reports, self.leases, self.log, self.asked = [], [], [], []
        test = self

        class FakeKeys:
            enabled = True

            def lease(self, change, owner, providers, patch_set=None):
                test.asked.append(providers)
                return test.leases.pop(0) if test.leases else None

            def report(self, lease, state, message="", used=True):
                test.reports.append((lease.id, state, used))

            def run(self, lease, op, args):
                return test.behaviour[lease.id]()

        self.keys = FakeKeys()

    def ai(self, lease):
        return reviewer_keys.KeyedAI(self.keys, 7, "alice", lease, self.log.append)

    @staticmethod
    def lease(name, provider="anthropic"):
        return reviewer_keys.Lease(name, "alice", "anyone", "ciphertext", provider)

    def test_a_failing_key_is_reported_and_the_call_made_again_on_another(self):
        def refused():
            raise reviewer_keys.KeyProblem("invalid", "refused")
        self.behaviour = {"a": refused, "b": lambda: {"verdict": "pass"}}
        self.leases = [self.lease("b")]
        ai = self.ai(self.lease("a"))
        self.assertEqual(ai.security_review("p", "c"), {"verdict": "pass"})
        ai.finish()
        self.assertEqual(self.reports, [("a", "invalid", False), ("b", "working", True)])

    def test_another_key_is_of_the_same_provider(self):
        def refused():
            raise reviewer_keys.KeyProblem("rate_limited", "slow down")
        self.behaviour = {"a": refused, "b": lambda: {"verdict": "pass"}}
        self.leases = [self.lease("b", "openai")]
        ai = self.ai(self.lease("a", "openai"))
        ai.security_review("p", "c")
        self.assertEqual(self.asked, [["openai"]])   # the whole review is by one model
        self.assertTrue(ai.answered)

    def test_a_declined_call_still_used_the_key(self):
        def declined():
            raise ReviewUnavailable("the model declined to review this change")
        self.behaviour = {"a": declined}
        ai = self.ai(self.lease("a"))
        with self.assertRaises(ReviewUnavailable):
            ai.security_review("p", "c")
        ai.finish()
        self.assertTrue(ai.answered)
        self.assertEqual(self.reports, [("a", "working", True)])   # not given back: the provider billed it

    def test_with_no_other_key_the_review_waits(self):
        def out():
            raise reviewer_keys.KeyProblem("out_of_credit", "no credit")
        self.behaviour = {"a": out}
        with self.assertRaises(reviewer_keys.NoKey):   # there is no server key to fall back on
            self.ai(self.lease("a")).security_review("p", "c")
        self.assertEqual(self.reports, [("a", "out_of_credit", False)])

    def test_an_unused_key_is_given_back(self):
        ai = self.ai(self.lease("a"))
        ai.finish()   # the review stopped before any AI call, say at a file it may not change
        self.assertEqual(self.reports, [("a", "", False)])

    def test_a_key_process_that_cannot_protect_keys_turns_reviewer_keys_off(self):
        def refuse():
            raise reviewer_keys.KeyRefused("mlockall: not allowed")
        self.behaviour = {"a": refuse}
        ai = self.ai(self.lease("a"))
        with self.assertRaises(reviewer_keys.NoKey):
            ai.security_review("p", "c")
        self.assertFalse(self.keys.enabled)
        self.assertEqual(self.reports, [("a", "", False)])   # the review is given back
        ai.finish()
        self.assertEqual(len(self.reports), 1)

    def test_pages_come_back_with_unavailable_ones_as_errors(self):
        self.behaviour = {"a": lambda: [["Code", "Style", {"applies": True, "score": 5, "points": []}],
                                        ["Code", "Names", {"unavailable": "it declined"}]]}
        results = self.ai(self.lease("a")).review_pages("p", {}, "c")
        self.assertEqual(results[("Code", "Style")]["score"], 5)
        self.assertIsInstance(results[("Code", "Names")], ReviewUnavailable)


if __name__ == "__main__":
    unittest.main()
