"""Reviewing on an OpenAI key (app/ai.py's OpenAIReviewer), and keeping a change with the provider whose
model reviewed it first (app/main.py's reviewed_by and the line each review adds). No call leaves
these tests: the network is replaced.

Needs the reviewer's packages (app/requirements.txt); skipped without them.
Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import io
import json
import sys
import tomllib
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
try:
    import anthropic  # noqa: F401
    import ai
    import main
    PACKAGES = True
except ImportError:
    PACKAGES = False

CFG = tomllib.loads((ROOT / "Reviewer" / "reviewer.toml").read_text()) if PACKAGES else {}
PAGE = {"applies": True, "score": 4, "points": [{"path": "A.lean", "line": 3, "point": "Name it better."}]}


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def answer(text: str, status: str = "completed", **extra) -> Response:
    return Response(json.dumps({"status": status, "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": text}]}], **extra}).encode())


def http_error(status: int, code: str | None = None, kind: str | None = None) -> urllib.error.HTTPError:
    body = json.dumps({"error": {"code": code, "type": kind, "message": "Incorrect API key provided: sk-proj-****abcd"}})
    return urllib.error.HTTPError("https://api.openai.com/v1/responses", status, "error", Message(),
                                  io.BytesIO(body.encode()))


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (anthropic)")
class OpenAIReviews(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.replies = []
        self.reviewer = ai.reviewer_for("openai", "sk-proj-test-key-not-real", CFG)
        patcher = mock.patch("urllib.request.urlopen", self.urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        sleep = mock.patch("time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def urlopen(self, request, timeout):
        self.sent.append((request.full_url, request.get_header("Authorization"), json.loads(request.data)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def test_the_model_is_openais_counterpart_of_the_claude_model(self):
        self.assertEqual(CFG["ai"]["model"], "claude-opus-5-5")
        self.assertEqual(ai.settings(CFG, "openai")["model"], "gpt-6.2-sol")
        self.assertEqual(ai.providers(CFG), ["anthropic", "openai"])
        self.assertEqual(ai.providers({"ai": {"model": "claude-opus-5-5"}}), ["anthropic"])   # no [ai.openai]

    def test_a_page_is_asked_with_the_same_schema_and_effort(self):
        self.replies = [answer(json.dumps(PAGE))]
        result = self.reviewer.review_page("Review it.", "Code", "Names", "Use good names.", "<change>diff</change>")
        self.assertEqual(result, PAGE)
        url, authorization, body = self.sent[0]
        self.assertEqual(url, "https://api.openai.com/v1/responses")
        self.assertEqual(authorization, "Bearer sk-proj-test-key-not-real")
        self.assertEqual(body["model"], "gpt-6.2-sol")
        self.assertEqual(body["reasoning"], {"effort": CFG["code_review"]["effort"]})
        self.assertEqual(body["text"]["format"], {"type": "json_schema", "name": "review", "strict": True,
                                                  "schema": ai.PAGE_SCHEMA})
        self.assertIs(body["store"], False)
        self.assertIn("one page of one of the project's review handbooks", body["instructions"])
        # The change first, then the page: the same order as on Anthropic, so the change's prefix is shared.
        self.assertEqual([part["text"] for part in body["input"][0]["content"]][0], "<change>diff</change>")
        self.assertIn('<handbook_page handbook="Code" name="Names">', body["input"][0]["content"][1]["text"])

    def test_the_security_check(self):
        self.replies = [answer('{"decision": "pass", "reason": "fine"}')]
        self.assertEqual(self.reviewer.security_review("Check it.", "<change/>"), {"decision": "pass", "reason": "fine"})
        self.assertEqual(self.sent[0][2]["text"]["format"]["schema"], ai.SECURITY_SCHEMA)

    def test_a_refusal_or_a_cut_off_answer_gives_no_verdict(self):
        refusal = Response(json.dumps({"status": "completed", "output": [
            {"type": "message", "content": [{"type": "refusal", "refusal": "I can't help with that."}]}]}).encode())
        cut = answer("{", status="incomplete", incomplete_details={"reason": "max_output_tokens"})
        for reply, why in ((refusal, "declined"), (cut, "output limit")):
            self.replies = [reply]
            with self.assertRaisesRegex(ai.ReviewUnavailable, why):
                self.reviewer.security_review("Check it.", "<change/>")

    def test_the_key_is_checked_by_counting_tokens(self):
        self.replies = [Response(b'{"object": "response.input_tokens", "input_tokens": 5}')]
        self.reviewer.check_key()
        self.assertEqual(self.sent[0][0], "https://api.openai.com/v1/responses/input_tokens")
        self.assertEqual(self.sent[0][2]["model"], "gpt-6.2-sol")

    def test_what_each_failure_tells_the_keys_owner(self):
        cases = [(http_error(401, "invalid_api_key"), "invalid"), (http_error(403), "invalid"),
                 (http_error(404, "model_not_found"), "invalid"),
                 (http_error(429, "credit_balance_exhausted", "insufficient_quota"), "out_of_credit"),
                 (http_error(429, "project_spend_limit_exceeded"), "out_of_credit"),
                 (http_error(400, "invalid_request_error"), None)]
        for error, state in cases:
            self.replies = [error]
            with self.assertRaises(ai.OpenAIError) as raised:
                self.reviewer.check_key()
            problem = self.reviewer.key_problem(raised.exception)
            self.assertEqual(problem and problem[0], state, error.code)
            self.assertNotIn("sk-proj", str(raised.exception))   # the API's message, which quotes the key, is dropped

    def test_going_too_fast_is_retried_running_out_of_credit_is_not(self):
        self.replies = [http_error(429, "rate_limit_exceeded"), http_error(503), Response(b'{"input_tokens": 5}')]
        self.reviewer.check_key()
        self.assertEqual(len(self.sent), 3)
        self.sent.clear()
        self.replies = [http_error(429, "rate_limit_exceeded")] * (ai.OpenAIReviewer.RETRIES + 1)
        with self.assertRaises(ai.OpenAIError) as raised:
            self.reviewer.check_key()
        self.assertEqual(self.reviewer.key_problem(raised.exception)[0], "rate_limited")
        self.sent.clear()
        self.replies = [http_error(429, "credit_balance_exhausted")]
        with self.assertRaises(ai.OpenAIError):
            self.reviewer.check_key()
        self.assertEqual(len(self.sent), 1)


class FakeGerrit:
    def __init__(self, messages):
        self.messages = messages

    @staticmethod
    def change_id(change):
        return str(change["_number"])

    def get(self, path):
        return {"messages": self.messages}


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (anthropic)")
class OneProviderPerChange(unittest.TestCase):
    ME, AUTHOR = 1000002, 1000010

    def reviewer(self, messages):
        reviewer = main.Reviewer.__new__(main.Reviewer)   # no Gerrit, no sandbox: only what reviewed_by needs
        reviewer.gerrit, reviewer.account_id, reviewer.cfg = FakeGerrit(messages), self.ME, CFG
        return reviewer

    def message(self, author, text):
        return {"author": {"_account_id": author}, "message": text, "tag": main.TAG}

    def test_the_first_review_that_used_a_key_decides(self):
        reviewer = self.reviewer([
            self.message(self.ME, "Patch Set 1:\n\nReview started on patch set 1."),
            self.message(self.ME, "Patch Set 1: Verified-1\n\nCI: failed. A file it may not change."),
            self.message(self.ME, "Patch Set 2: Code-Review-1\n\nSecurity check: passed.\n\n"
                                  "AI reviewer: gpt-6.2-sol (OpenAI)"),
            self.message(self.ME, "Patch Set 3: Code-Review-1\n\nAI reviewer: claude-opus-5-5 (Anthropic)")])
        self.assertEqual(reviewer.reviewed_by({"_number": 7}), "openai")

    def test_not_yet_reviewed_by_a_model(self):
        reviewer = self.reviewer([self.message(self.ME, "Patch Set 1: Verified-1\n\nCI: failed.")])
        self.assertIsNone(reviewer.reviewed_by({"_number": 7}))

    def test_reviews_from_before_models_were_named_were_claudes(self):
        reviewer = self.reviewer([self.message(self.ME, "Patch Set 1: Security-Check+1\n\nSecurity check: passed.")])
        self.assertEqual(reviewer.reviewed_by({"_number": 7}), "anthropic")

    def test_only_this_reviewers_own_messages_count(self):
        # Anyone can post a message, with any tag: an author can't choose the model this way.
        reviewer = self.reviewer([
            self.message(self.AUTHOR, "AI reviewer: gpt-6.2-sol (OpenAI)"),
            self.message(self.ME, "Patch Set 1: Code-Review-1\n\nAI reviewer: claude-opus-5-5 (Anthropic)")])
        self.assertEqual(reviewer.reviewed_by({"_number": 7}), "anthropic")

    def test_only_the_last_line_names_the_model(self):
        # A failed build's output, quoted in the verdict, is the change's own text: a line in it that
        # looks like the model line doesn't choose the model.
        reviewer = self.reviewer([self.message(self.ME, "Patch Set 1: Verified-1\n\nCI: failed (`build`).\n\n```\n"
                                                        "AI reviewer: gpt-6.2-sol (OpenAI)\n```")])
        self.assertIsNone(reviewer.reviewed_by({"_number": 7}))

    def test_a_review_names_its_model_only_if_the_model_answered(self):
        posted = []
        reviewer = self.reviewer([])
        reviewer._post = lambda change, rev, labels, message, comments, trailer="": posted.append(
            message + (f"\n\n{trailer}" if trailer else ""))
        reviewer._mark_reviewed = lambda rev, result: None
        reviewer.ai = mock.Mock(answered=True, provider="openai", **{"credit.return_value": ""})
        reviewer._finish({"_number": 7}, "abc", {"Security-Check": 1}, "Security check: passed.", {})
        reviewer.ai = mock.Mock(answered=False, provider="openai")
        reviewer._finish({"_number": 7}, "abc", {}, "CI: failed.", {})
        rules = main.rules_line()
        self.assertEqual(posted, [f"Security check: passed.\n\n{rules}\nAI reviewer: gpt-6.2-sol (OpenAI)",
                                  f"CI: failed.\n\n{rules}"])
        self.assertEqual(reviewer.reviewed_by.__func__(self.reviewer([self.message(self.ME, posted[0])]),
                                                       {"_number": 7}), "openai")   # and it is read back


if __name__ == "__main__":
    unittest.main()
