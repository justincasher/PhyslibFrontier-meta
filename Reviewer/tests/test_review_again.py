"""A maintainer's request to review a patch set again: honoured only for one the server gave no verdict on.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
try:
    import main
    LOADED = True
except ImportError:
    LOADED = False


@unittest.skipUnless(LOADED, "needs the reviewer's packages")
class ReviewAgain(unittest.TestCase):
    def test_which_results_gave_no_verdict(self):
        self.assertTrue(main.no_vote("gave up"))
        self.assertTrue(main.no_vote("gave up: provider"))
        self.assertTrue(main.no_vote({}))
        self.assertTrue(main.no_vote({"Security-Check": 1, "Verified": 1}))
        self.assertFalse(main.no_vote({"Security-Check": 1, "Verified": 1, "Code-Review": 1}))
        self.assertFalse(main.no_vote({"Verified": -1}))
        self.assertFalse(main.no_vote(None))

    def test_only_a_patch_set_without_a_verdict_is_reviewed_again(self):
        r = main.Reviewer.__new__(main.Reviewer)
        r.cfg = {"gerrit": {"project": "PhyslibFrontier"}}
        r.state = mock.Mock(data={"reviewed": {"a" * 40: {"result": "gave up"},
                                               "b" * 40: {"result": {"Verified": -1}}},
                                  "attempts": {"a" * 40: 3}})
        r.note = mock.Mock()
        taken = []
        requests = [{"id": "1", "change": 165, "revision": "a" * 40, "asked_by": "jstoobysmith"},
                    {"id": "2", "change": 160, "revision": "b" * 40, "asked_by": "jstoobysmith"},
                    {"id": "3", "change": 170, "revision": "c" * 40, "asked_by": "jstoobysmith"}]

        def request(path, body):
            if path.endswith("/taken"):
                taken.append(body["id"])
                return {}
            return {"requests": requests}
        r.desk = mock.Mock(enabled=True, _request=request)
        r.review_again()
        self.assertNotIn("a" * 40, r.state.data["reviewed"])        # reviewed afresh in the loop
        self.assertNotIn("a" * 40, r.state.data["attempts"])
        self.assertIn("b" * 40, r.state.data["reviewed"])            # it was sent back: a verdict stands
        self.assertEqual(r.note.call_count, 1)
        self.assertIn("@jstoobysmith", r.note.call_args[0][3])
        self.assertEqual(taken, ["1", "2", "3"])                      # each request seen once


if __name__ == "__main__":
    unittest.main()
