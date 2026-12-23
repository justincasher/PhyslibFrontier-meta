"""What waits for a maintainer: the Arena's own changes that a reviewer sent back.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402


def change(number, task, status, votes):
    return {"number": number, "subject": f"Change {number}", "url": f"https://core/c/{number}", "kind": "Direction",
            "task": task, "status": status, "status_text": "", "updated": 0, "events": [], "votes": votes}


SENT_BACK = {"Security check": -1, "CI": 0, "Code review": 0}
PASSED = {"Security check": 1, "CI": 1, "Code review": 1}


class Stuck(unittest.TestCase):
    def numbers(self, *changes):
        return [c["number"] for c in server.stuck(list(changes))]

    def test_an_arena_change_a_reviewer_sent_back_waits_for_a_maintainer(self):
        for task in ("add-question", "add-direction", "add-paper", "edit-question", "remove-paper",
                     "question-to-direction", "direction-to-question"):
            self.assertEqual(self.numbers(change(1, task, "sent_back", SENT_BACK)), [1], task)

    def test_a_writers_change_sent_back_is_its_writers(self):
        for task in ("question", "direction", "paper", "clean-up", "bump", None):
            self.assertEqual(self.numbers(change(1, task, "sent_back", SENT_BACK)), [], task)

    def test_one_only_being_brought_up_to_date_is_the_reviewers(self):
        self.assertEqual(self.numbers(change(1, "add-direction", "sent_back", PASSED)), [])

    def test_one_in_review_merged_or_abandoned_isnt_waiting(self):
        for status in ("in_review", "approved", "merged", "abandoned"):
            self.assertEqual(self.numbers(change(1, "add-direction", status, SENT_BACK)), [], status)


if __name__ == "__main__":
    unittest.main()
