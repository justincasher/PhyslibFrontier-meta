"""When the AI provider fails: a key at its spend limit is out of credit, and a failure that is neither the key's
nor the change's fault is tried again later instead of counting against the change.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
try:
    import anthropic
    import ai
    import main
    from reviewer_keys import ProviderError
    LOADED = True
except ImportError:
    LOADED = False


def bad_request(message):
    response = mock.Mock(status_code=400, headers={}, request=mock.Mock())
    return anthropic.BadRequestError(message, response=response, body=None)


@unittest.skipUnless(LOADED, "needs the reviewer's packages")
class SpendLimits(unittest.TestCase):
    def test_an_account_out_of_credit_or_at_its_limit(self):
        for message in ("Your credit balance is too low to access the Anthropic API.",
                        "You have reached your specified workspace API usage limits.",
                        "This workspace has reached its spend limit."):
            self.assertEqual(ai.AIReviewer.key_problem(bad_request(message))[0], "out_of_credit", message)
        self.assertIsNone(ai.AIReviewer.key_problem(bad_request("prompt is too long")))

    def test_what_the_provider_said_is_logged_without_anything_like_a_key(self):
        detail = ai.AIReviewer.error_detail(bad_request("bad key sk-ant-api03-ABCDEFGHIJKL in request"))
        self.assertNotIn("sk-ant", detail)
        self.assertIn("[redacted]", detail)


@unittest.skipUnless(LOADED, "needs the reviewer's packages")
class TriedAgain(unittest.TestCase):
    def reviewer(self):
        r = main.Reviewer.__new__(main.Reviewer)
        r.cfg = {"gerrit": {"max_attempts": 3, "max_provider_errors": 3}}
        r.state = mock.Mock(data={"reviewed": {}, "attempts": {}})
        r.ai, r.posted = None, []
        r._post = lambda change, rev, labels, message, comments: r.posted.append(message)
        r.review = mock.Mock(side_effect=ProviderError("BadRequestError from the Anthropic API: overloaded"))
        return r

    def test_it_waits_longer_each_time_and_doesnt_count_as_a_crash(self):
        r = self.reviewer()
        change = {"_number": 165, "current_revision": "abc"}
        r.review_with_retries(change)
        waiting = r.state.data["provider_errors"]["abc"]
        self.assertEqual(waiting["count"], 1)
        self.assertGreater(waiting["next"], time.time() + 9 * 60)
        self.assertNotIn("abc", r.state.data["attempts"])     # not a crash
        self.assertEqual(r.posted, [])                          # nothing said on the change yet
        r.review_with_retries(change)
        self.assertGreater(r.state.data["provider_errors"]["abc"]["next"], time.time() + 19 * 60)

    def test_after_so_many_it_says_so(self):
        r = self.reviewer()
        change = {"_number": 165, "current_revision": "abc"}
        with mock.patch.object(main, "STATE", Path(tempfile.mkdtemp()) / "state.json"):
            for _ in range(3):
                r.review_with_retries(change)
        self.assertEqual(len(r.posted), 1)
        self.assertIn("AI provider failed 3 times", r.posted[0])
        self.assertIn("abc", r.state.data["reviewed"])
        self.assertNotIn("abc", r.state.data.get("provider_errors", {}))


if __name__ == "__main__":
    unittest.main()
