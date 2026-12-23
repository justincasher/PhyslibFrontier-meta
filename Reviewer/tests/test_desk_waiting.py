"""With no reviewer key and no trusted reviewer, a change waits and is tried every round; and with no key to fall
back on, a trusted reviewer online is offered a change again at once, even soon after a hand-off failed.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import sys
import time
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
class Waiting(unittest.TestCase):
    def reviewer(self, online, key, failed_lately):
        r = main.Reviewer.__new__(main.Reviewer)
        r.cfg = {"gerrit": {"project": "PhyslibFrontier", "branch": "main", "poll_seconds": 0}, "code_review": {}}
        rev = "a" * 40
        r.state = mock.Mock(data={"reviewed": {}, "attempts": {},
                                  "hand_off_failed": {rev: time.time()} if failed_lately else {}})
        r.review_version = "v"
        r.desk = mock.Mock()
        r.desk.online.return_value = online
        r.choose_key = mock.Mock(return_value=key)
        r.reviewed_by = mock.Mock(return_value=None)
        r.reviewed = []
        r.review_with_retries = lambda change: r.reviewed.append(r._may_hand_off(change))
        r.gerrit = mock.Mock()
        r.gerrit.open_changes.return_value = [{"_number": 1, "current_revision": rev, "revisions": {rev: {}},
                                              "messages": []}]
        for step in ("abandon_stale", "_prune", "review_again", "keep_claims", "submit_approved", "refresh_main_build"):
            setattr(r, step, mock.Mock())
        r.gerrit.get.return_value = {"_account_id": 1, "username": "reviewer-1"}
        return r

    def one_round(self, r):
        with mock.patch.object(main.time, "sleep", side_effect=KeyboardInterrupt), \
                mock.patch.object(main, "uploader", return_value="bob"), \
                mock.patch.object(main.changelog, "closed_for_good", return_value=None):
            r.sandbox = mock.Mock()
            r.keys = mock.Mock()
            r.cfg["gerrit"]["reviewer_accounts"] = ["reviewer-1"]
            with mock.patch.object(main.handbooks, "refresh_physlib"):
                try:
                    r.run_forever()
                except KeyboardInterrupt:
                    pass

    def test_neither_key_nor_trusted_reviewer_the_change_waits(self):
        r = self.reviewer(online=False, key=False, failed_lately=False)
        self.one_round(r)
        self.assertEqual(r.reviewed, [])      # not reviewed, nothing counted: tried again next round

    def test_no_key_but_a_trusted_reviewer_online_it_is_offered_again_at_once(self):
        r = self.reviewer(online=True, key=False, failed_lately=True)
        self.one_round(r)
        self.assertEqual(r.reviewed, [True])  # handed to the trusted reviewer despite the recent failure

    def test_with_a_key_a_recent_failure_still_goes_to_the_key(self):
        r = self.reviewer(online=True, key=True, failed_lately=True)
        self.one_round(r)
        self.assertEqual(r.reviewed, [False])


if __name__ == "__main__":
    unittest.main()
