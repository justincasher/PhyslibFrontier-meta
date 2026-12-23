"""Who someone is on the Arena: a GitHub login stays with the GitHub account that first used it, and a
limit on how fast anyone can post comments.

Run from the repository root: python3 -m unittest discover -s Arena/backend/tests
"""

import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import github_auth  # noqa: E402
import votes  # noqa: E402


class SignInReturn(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.auth = github_auth.GithubAuth(Path(folder.name) / "auth.sqlite3", "client_id", "s" * 20,
                                           "https://arena.example", "/")
        self.auth._github_user = lambda code, verifier: github_auth.GithubUser("1", "alice")

    def destination(self, fragment):
        url, cookie = self.auth.start(fragment)
        state = parse_qs(urlsplit(url).query)["state"][0]
        target, _ = self.auth.complete(cookie.split(";")[0], state, "code")
        return target

    def test_return_to_the_same_page(self):
        for fragment in ("#goals", "#workflow", "#submit", "#mine/reviewer-keys", "#direction/optics",
                         "#question/q", "#paper/2101.01234", "#behaviour/Writer", "#reviewing/Code%3ABasic.md"):
            with self.subTest(fragment=fragment):
                self.assertEqual(self.destination(fragment), "/" + fragment)

    def test_unrecognised_destinations_return_home(self):
        for fragment in ("https://example.org", "//example.org", "#mine/other", "#workflow?next=elsewhere",
                         "#direction/a/b", "#reviewing/Code%3Apage%0A"):
            with self.subTest(fragment=fragment):
                self.assertEqual(self.destination(fragment), "/")


class ALoginStaysWithItsAccount(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.auth = github_auth.GithubAuth(folder / "auth.sqlite3", "client_id", "s" * 20, "https://arena.example", "/")
        self.auth._consume = lambda cookie, state: {"verifier": "v", "return_hash": "#home"}

    def sign_in(self, github_id, login):
        self.auth._github_user = lambda code, verifier: github_auth.GithubUser(github_id, login)
        return self.auth.complete(None, "state", "code")

    def test_the_same_account_signs_in_again(self):
        self.sign_in("1", "alice")
        self.sign_in("1", "alice")

    def test_another_account_with_a_login_someone_gave_up_is_refused(self):
        self.sign_in("1", "alice")      # alice later renames her GitHub account; someone registers "alice"
        with self.assertRaises(github_auth.AuthError):
            self.sign_in("2", "Alice")

    def test_a_deleted_account_frees_its_login(self):
        self.sign_in("1", "alice")
        self.auth.logout_everywhere("alice")
        self.sign_in("2", "alice")


class CommentsHaveALimit(unittest.TestCase):
    def test_at_most_so_many_an_hour(self):
        store = votes.Votes(Path(tempfile.mkdtemp()) / "arena.sqlite3")
        now = [1000.0]
        store.clock = lambda: now[0]
        for _ in range(votes.COMMENTS_PER_HOUR):
            store.comment("question/q", "bob", "a comment")
        with self.assertRaises(ValueError):
            store.comment("question/q", "bob", "one too many")
        store.comment("question/q", "carol", "someone else still can")
        now[0] += 3601
        store.comment("question/q", "bob", "an hour later")


if __name__ == "__main__":
    unittest.main()
