"""The review desk's protocol (app/desk.py): fingerprints, checking a trusted reviewer's answer, handing a job
off and falling back, and the credit a review then carries.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import base64
import re
import sys
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
import desk  # noqa: E402

PAGES = {"Code": {"Basic.md": "rules", "Naming.md": "names"}}
PAYLOAD = {"version": "abc123def4567890abcd1234", "change_number": 7, "patch_set": 2, "revision": "f00",
           "change": "<change>diff</change>", "security_prompt": "be safe", "code_prompt": "be strict",
           "pages": PAGES}
AI = {"model": "claude-opus-5-5", "openai": {"model": "gpt-6.2-sol"}}
GOOD = {"version": PAYLOAD["version"], "backend": "claude", "model": "claude-opus-5-5",
        "security": {"decision": "pass", "reason": ""},
        "pages": {"Code": {"Basic.md": {"applies": True, "score": 5, "points": []},
                           "Naming.md": {"applies": True, "score": 4,
                                         "points": [{"path": "A.lean", "line": 3, "point": "Rename it."}]}}}}


class Unavailable(Exception):
    pass


ALICE = Ed25519PrivateKey.generate()
MALLORY = Ed25519PrivateKey.generate()


def public(key):
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                          serialization.PublicFormat.Raw)).decode()


def signature(key, result, fingerprint=None, job="job-1"):
    return base64.b64encode(key.sign(desk.signed_text(fingerprint or desk.fingerprint(PAYLOAD), job, result))).decode()


PINNED = {"reviewers": [{"login": "alice", "public_key": public(ALICE)}]}


class Fingerprint(unittest.TestCase):
    def test_it_covers_everything_reviewed(self):
        base = desk.fingerprint(PAYLOAD)
        self.assertEqual(base, desk.fingerprint(dict(PAYLOAD)))
        for field, value in (("change", "other"), ("security_prompt", "x"), ("code_prompt", "x"), ("version", "0" * 24),
                             ("pages", {"Code": {"Basic.md": "other rules"}}), ("patch_set", 3), ("revision", "bar")):
            self.assertNotEqual(base, desk.fingerprint({**PAYLOAD, field: value}), field)

    def test_too_many_or_too_long_pages_are_refused(self):
        self.assertIsNone(desk.pages_problem(PAGES))
        self.assertTrue(desk.pages_problem({"Code": {f"{n}.md": "x" for n in range(desk.MAX_PAGES + 1)}}))
        self.assertTrue(desk.pages_problem({"Code": {"A.md": "x" * (desk.MAX_PAGE_CHARACTERS + 1)}}))
        self.assertIsNone(desk.pages_problem({}))   # PhyslibArena's change: the security check alone
        self.assertTrue(desk.pages_problem({"Code": {}}))

    def test_the_review_version_is_the_same_from_any_checkout(self):
        config = APP.parent / "reviewer.toml"
        self.assertEqual(desk.review_version(config), desk.review_version(config))
        self.assertRegex(desk.review_version(config), r"^[0-9a-f]{24}$")


class CheckResult(unittest.TestCase):
    def test_a_good_answer(self):
        security, pages = desk.check_result(GOOD, PAGES)
        self.assertEqual(security["decision"], "pass")
        self.assertEqual(pages[("Code", "Naming.md")]["score"], 4)

    def test_what_is_refused(self):
        bad = [
            {**GOOD, "security": {"decision": "maybe", "reason": ""}},
            {**GOOD, "pages": {"Code": {"Basic.md": GOOD["pages"]["Code"]["Basic.md"]}}},   # a page missing
            {**GOOD, "pages": {"Code": {**GOOD["pages"]["Code"], "Extra.md": {"applies": False, "score": 5,
                                                                             "points": []}}}},
            {**GOOD, "pages": {"Code": {**GOOD["pages"]["Code"], "Basic.md": {"applies": True, "score": 9,
                                                                             "points": []}}}},
            {**GOOD, "pages": {"Code": {**GOOD["pages"]["Code"], "Basic.md": {"applies": True, "score": True,
                                                                             "points": []}}}},
            "not a review",
        ]
        for result in bad:
            with self.assertRaises(ValueError):
                desk.check_result(result, PAGES)

    def test_a_low_score_must_say_what_to_change(self):
        result = {**GOOD, "pages": {"Code": {**GOOD["pages"]["Code"], "Basic.md": {"applies": True, "score": 3,
                                                                                  "points": []}}}}
        _, pages = desk.check_result(result, PAGES)
        self.assertIn("error", pages[("Code", "Basic.md")])

    def test_a_page_that_doesnt_apply_scores_five(self):
        result = {**GOOD, "pages": {"Code": {**GOOD["pages"]["Code"], "Basic.md": {"applies": False, "score": 2,
                                                                                  "points": []}}}}
        _, pages = desk.check_result(result, PAGES)
        self.assertEqual(pages[("Code", "Basic.md")], {"applies": False, "score": 5, "points": []})


class FakeKeys:
    enabled = True
    settings = {"arena_url": "https://arena"}
    _token = "t"
    server_id = "reviewer-1"


class HandOff(unittest.TestCase):
    def desk_with(self, answers, settings=None):
        clock = [0.0]
        made = desk.Desk({"ai": AI, "desk": {"enabled": True, "take_seconds": 60, "answer_seconds": 300, "poll_seconds": 5,
                                   **PINNED, **(settings or {})}}, FakeKeys(), self.logs.append,
                         clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        self.calls = []

        def request(path, body):
            self.calls.append(path)
            if path.endswith("/jobs"):
                return {"id": "job-1"}
            if path.endswith("/job"):
                return answers(clock[0])
            return {}
        made._request = request
        return made

    def setUp(self):
        self.logs = []

    def done(self, key=ALICE, **changes):
        answer = {"state": "done", "reviewer": "alice", "finished_at": 100.0, "fingerprint": desk.fingerprint(PAYLOAD),
                  "result": GOOD, **changes}
        answer.setdefault("signature", signature(key, answer["result"]))
        return lambda now: answer

    def test_an_answer_for_exactly_this_job_is_used(self):
        ai = self.desk_with(self.done()).hand_off(PAYLOAD, "bob", Unavailable)
        self.assertIsNotNone(ai)
        self.assertEqual(ai.security_review("be safe", PAYLOAD["change"])["decision"], "pass")
        pages = ai.review_pages("be strict", PAGES, PAYLOAD["change"])
        self.assertEqual(pages[("Code", "Naming.md")]["score"], 4)
        with self.assertRaises(Unavailable):   # only for the text it was given
            ai.security_review("be safe", "another change")
        with self.assertRaises(Unavailable):
            ai.review_pages("be strict", {"Code": {"Basic.md": "other"}}, PAYLOAD["change"])

    def test_with_codex_it_is_openais_model(self):
        ai = self.desk_with(self.done(result={**GOOD, "backend": "codex", "model": "gpt-6.2-sol"})).hand_off(
            PAYLOAD, "bob", Unavailable)
        self.assertEqual(ai.provider, "openai")
        self.assertIn("with Codex on their ChatGPT subscription", ai.credit())
        self.assertEqual(self.desk_with(self.done()).hand_off(PAYLOAD, "bob", Unavailable).provider, "anthropic")

    def test_only_the_servers_own_model_for_how_it_was_run(self):
        for result in ({**GOOD, "backend": "codex", "model": "claude-opus-5-5"},   # Codex can't run Claude
                       {**GOOD, "backend": "codex", "model": "gpt-5"},
                       {**GOOD, "backend": "claude", "model": "gpt-6.2-sol"},
                       {**GOOD, "backend": "ollama", "model": "qwen3.5:9b"}, {**GOOD, "backend": None}):
            self.assertIsNone(self.desk_with(self.done(result=result)).hand_off(PAYLOAD, "bob", Unavailable), result)
        # A server with no OpenAI model takes no answer made with one.
        made = self.desk_with(self.done(result={**GOOD, "backend": "codex", "model": "gpt-6.2-sol"}))
        made.cfg = {**made.cfg, "ai": {"model": "claude-opus-5-5"}}
        self.assertIsNone(made.hand_off(PAYLOAD, "bob", Unavailable))

    def test_answers_that_arent_used(self):
        for answer in (self.done(fingerprint="0" * 64), self.done(result={**GOOD, "version": "0" * 24}),
                       self.done(result={"error": "couldn't"}), self.done(result={**GOOD, "pages": {}}),
                       self.done(reviewer=None)):
            self.assertIsNone(self.desk_with(answer).hand_off(PAYLOAD, "bob", Unavailable))

    def test_only_an_answer_signed_by_the_reviewers_listed_key_counts(self):
        forged_by_the_arena = self.done(signature=None)
        signed_by_someone_else = self.done(key=MALLORY)
        tampered_after_signing = self.done(signature=signature(ALICE, {**GOOD, "security": {"decision": "block",
                                                                                            "reason": ""}}))
        not_listed = self.done(reviewer="carol")
        for_another_job = self.done(signature=signature(ALICE, GOOD, job="job-0"))
        for answer in (forged_by_the_arena, signed_by_someone_else, tampered_after_signing, not_listed,
                       for_another_job):
            self.assertIsNone(self.desk_with(answer).hand_off(PAYLOAD, "bob", Unavailable))
        self.assertIsNotNone(self.desk_with(self.done()).hand_off(PAYLOAD, "bob", Unavailable))

    def test_any_of_the_reviewers_computers_keys_counts(self):
        laptop = Ed25519PrivateKey.generate()
        both = {"reviewers": [{"login": "alice", "public_key": public(ALICE)},
                              {"login": "alice", "public_key": public(laptop)}]}
        self.assertEqual(desk.pinned_reviewers({"desk": both}), {"alice": [public(ALICE), public(laptop)]})
        made = self.desk_with(self.done(key=laptop), both)
        self.assertIsNotNone(made.hand_off(PAYLOAD, "bob", Unavailable))

    def test_a_server_may_refuse_reviews_of_their_own_changes(self):
        made = self.desk_with(self.done(), {"allow_own_changes": False})
        self.assertIsNone(made.hand_off(PAYLOAD, "alice", Unavailable))
        self.assertIsNotNone(self.desk_with(self.done()).hand_off(PAYLOAD, "alice", Unavailable))

    def test_no_one_takes_it_so_the_server_reviews_it(self):
        made = self.desk_with(lambda now: {"state": "open"})
        self.assertIsNone(made.hand_off(PAYLOAD, "bob", Unavailable))
        self.assertIn("/api/desk/server/cancel", self.calls)

    def test_taking_too_long_or_lapsing_falls_back_too(self):
        self.assertIsNone(self.desk_with(lambda now: {"state": "reserved", "reserved_at": 0.0}).hand_off(
            PAYLOAD, "bob", Unavailable))
        self.assertIsNone(self.desk_with(lambda now: {"state": "lapsed"}).hand_off(PAYLOAD, "bob", Unavailable))

    def test_the_arena_being_away_means_no_one_is_online(self):
        made = desk.Desk({"desk": {"enabled": True}}, FakeKeys(), self.logs.append)

        def away(path, body):
            raise OSError("unreachable")
        made._request = away
        self.assertFalse(made.online(PAYLOAD["version"]))
        self.assertIsNone(made.hand_off(PAYLOAD, "bob", Unavailable))

    def test_turned_off_it_asks_no_one(self):
        made = desk.Desk({"desk": {"enabled": False}}, FakeKeys(), self.logs.append)
        made._request = lambda path, body: self.fail("asked the Arena")
        self.assertFalse(made.online(PAYLOAD["version"]))


class Credit(unittest.TestCase):
    def test_the_review_names_the_trusted_reviewer_and_when(self):
        ai = desk.DeskAI(PAYLOAD, {"decision": "pass", "reason": ""}, {}, "alice", 0.0, "claude", Unavailable)
        line = f"AI reviewer: claude-opus-5-5 (Anthropic), {ai.credit()}"
        self.assertIn("@alice", line)
        self.assertIn("1970-01-01 00:00 UTC", line)
        # Still the reviewer's model line (Reviewer/app/main.py), which fixes the change's provider, and the
        # Arena's credit line (Arena/backend/activity.py).
        source = (APP / "main.py").read_text()
        model_line = re.compile(re.search(r'MODEL_LINE = re\.compile\(r"(.+?)", re\.MULTILINE\)', source).group(1),
                                re.MULTILINE)
        self.assertEqual(model_line.fullmatch(line).group(1), "Anthropic")
        arena = (APP.parent.parent / "Arena" / "backend" / "activity.py").read_text()
        key_credit = re.compile(re.search(r'KEY_CREDIT = re\.compile\(r"(.+?)",\n', arena).group(1), re.MULTILINE)
        self.assertTrue(key_credit.search(line))


if __name__ == "__main__":
    unittest.main()
