"""A maintainer's two actions on an Arena change a reviewer sent back: review it again, or withdraw it.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import Core, CoreError  # noqa: E402

MESSAGE = ("Add direction: Lenses\n\nProposed by @alice on PhyslibArena and approved by @bob.\n\n"
           "Task: add-direction\nDirection: lenses\nApproved-by: bob\nChange-Id: I123\n")


class FakeCore(Core):
    def __init__(self, rebase_status=None):
        super().__init__("https://core/", "https://core/", "PhyslibFrontier", "main", Path(tempfile.mkdtemp()),
                         user="arena", password="secret")
        self.calls, self.rebase_status, self.message = [], rebase_status, MESSAGE

    def _rest(self, method, path, body=None, content_type="application/json"):
        self.calls.append((method, path, body))
        if path.endswith("/rebase") and self.rebase_status:
            raise CoreError("refused", self.rebase_status)
        if method == "GET" and path.endswith("/message"):
            return {"full_message": self.message}
        if method == "PUT" and path.endswith("/message"):
            self.message = body["message"]
        return {}


class ReviewAgain(unittest.TestCase):
    def test_a_change_behind_main_is_brought_up_to_date(self):
        core = FakeCore()
        self.assertEqual(core.review_again(123, "Review-again: requested by @bob"), "rebased")
        self.assertEqual(core.calls, [("POST", "changes/PhyslibFrontier~123/rebase", {})])

    def test_one_already_up_to_date_gets_a_line_in_its_commit_message(self):
        core = FakeCore(rebase_status=409)
        self.assertEqual(core.review_again(123, "Review-again: requested by @bob, 1"), "message")
        lines = core.message.splitlines()
        self.assertEqual(lines[-2:], ["Review-again: requested by @bob, 1", "Change-Id: I123"])
        self.assertIn("Approved-by: bob", lines)   # the reviewer still needs it
        core.review_again(123, "Review-again: requested by @carol, 2")   # a second time: the line is replaced
        self.assertEqual([l for l in core.message.splitlines() if l.startswith("Review-again:")],
                         ["Review-again: requested by @carol, 2"])

    def test_any_other_refusal_is_reported(self):
        with self.assertRaises(CoreError):
            FakeCore(rebase_status=403).review_again(123, "Review-again: x")


class Withdraw(unittest.TestCase):
    def test_it_abandons_the_change(self):
        core = FakeCore()
        core.withdraw(120, "Withdrawn on PhyslibArena by @bob.")
        self.assertEqual(core.calls, [("POST", "changes/PhyslibFrontier~120/abandon",
                                       {"message": "Withdrawn on PhyslibArena by @bob.", "notify": "NONE"})])

    def test_without_a_gerrit_account_nothing_happens(self):
        core = FakeCore()
        core.user = None
        for act in (lambda: core.withdraw(1, "x"), lambda: core.review_again(1, "Review-again: x")):
            with self.assertRaises(CoreError):
                act()
        self.assertEqual(core.calls, [])


if __name__ == "__main__":
    unittest.main()
