"""The maintainers' list of people on the Arena, with their roles.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
import submissions  # noqa: E402
import votes  # noqa: E402


class People(unittest.TestCase):
    def test_roles_and_what_each_has_done(self):
        listed = server.people_list(
            sign_ins={"Alice": 1000.0, "bob": None},
            proposals={"bob": {"proposals": 3, "approved": 1}},
            voting={"alice": {"votes": 4, "comments": 2}},
            keys={"carol": 1},
            changes=[{"owner": "carol"}, {"owner": "carol"}, {"owner": "physlib-arena"}, {"owner": None}],
            maintainers={"alice"}, arena_account="physlib-arena")
        by = {p["login"].lower(): p for p in listed}
        self.assertEqual(listed[0]["login"], "Alice")   # maintainers first; logins match whatever their case
        self.assertEqual(by["alice"]["roles"], ["Maintainer"])
        self.assertEqual((by["alice"]["votes"], by["alice"]["comments"], by["alice"]["last_sign_in"]), (4, 2, 1000.0))
        self.assertEqual(by["bob"]["roles"], ["User"])
        self.assertEqual((by["bob"]["proposals"], by["bob"]["approved"]), (3, 1))
        self.assertEqual(by["carol"]["roles"], ["Writer", "Reviewer key"])   # never signed in, but writes
        self.assertEqual(by["carol"]["changes"], 2)
        self.assertNotIn("physlib-arena", by)   # the Arena's own account isn't a person

    def test_the_stores_count_by_person(self):
        folder = Path(tempfile.mkdtemp())
        store = votes.Votes(folder / "arena.sqlite3")
        store.comment("question/q", "bob", "a comment")
        self.assertEqual(store.activity_by_person(), {"bob": {"comments": 1}})
        subs = submissions.Submissions(folder / "submissions.sqlite3")
        subs.submit("dana", "question", "A question", "Its text.")
        self.assertEqual(subs.counts_by_author(), {"dana": {"proposals": 1, "approved": 0}})


if __name__ == "__main__":
    unittest.main()
