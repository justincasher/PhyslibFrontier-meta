"""The writers' own self-review page on a change's size (Self-Review/Size.md): only for a change on a goal.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
import handbook  # noqa: E402


class SelfReview(unittest.TestCase):
    def test_a_change_on_a_goal_is_scored_on_its_size(self):
        for works_on in ("question", "direction", "paper"):
            pages = handbook.self_review(works_on)
            self.assertEqual(list(pages), ["Writer"], works_on)
            self.assertIn("Size.md", pages["Writer"])
            self.assertNotIn("README.md", pages["Writer"])

    def test_a_general_task_isnt(self):
        self.assertEqual(handbook.self_review(None), {})   # clean-up, bump, attribution

    def test_the_reviewers_never_see_it(self):
        reviewer_toml = (handbook.REVIEWER / "reviewer.toml").read_text()
        self.assertNotIn("Self-Review", reviewer_toml)


if __name__ == "__main__":
    unittest.main()
