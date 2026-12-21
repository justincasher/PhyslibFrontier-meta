"""A change that passed review but can't merge, because main moved on (app/main.py's _submit and
_flag_conflict, app/sandbox.py's Repo.conflicts): the reviewer says so once, naming the files, for the
writer to bring it up to date; and abandons it once it has had all its updates.

Needs the reviewer's packages (app/requirements.txt); skipped without them.
Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
try:
    import anthropic  # noqa: F401
    import changelog
    import main
    import sandbox
    PACKAGES = True
except ImportError:
    PACKAGES = False

CFG = tomllib.loads((ROOT / "Reviewer" / "reviewer.toml").read_text()) if PACKAGES else {}
PASSED = "Security-Check+1 Verified+1 Code-Review+1"
ME = 1000002   # this reviewer's Gerrit account


def verdict(patch_set: int, votes: str = PASSED, minute: int = 0) -> dict:
    return {"date": f"2026-12-17 10:{minute:02d}:00.000000000", "tag": changelog.REVIEWER,
            "message": f"Patch Set {patch_set}: {votes}\n\nCode review: all pages scored 5.", "_revision_number": patch_set}


def change(messages: list[dict], patch_set: int, claimed: bool = False) -> dict:
    claim = [{"date": "2026-12-17 09:00:00.000000000", "tag": changelog.CLAIM, "message": "Working on question q.",
              "_revision_number": 1}] if claimed else []
    return {"_number": 79, "project": "PhyslibFrontier", "status": "NEW", "work_in_progress": False,
            "current_revision": "abc", "messages": claim + messages,
            "labels": {label: {"all": [{"_account_id": ME, "value": 1}]} for label in ("Security-Check", "Verified", "Code-Review")},
            "revisions": {"abc": {"_number": patch_set, "ref": f"refs/changes/79/79/{patch_set}",
                                  "commit": {"message": "Title\n\nTask: question\nQuestion: q\n"}}}}


class FakeGerrit:
    def __init__(self, info: dict, mergeable: bool):
        self.info, self.mergeable, self.notes, self.submitted = info, mergeable, [], []

    @staticmethod
    def change_id(c):
        return str(c["_number"])

    def get(self, path):
        if path.endswith("/mergeable"):
            return {"mergeable": self.mergeable}
        return self.info

    def note(self, c, rev, tag, message):
        self.notes.append((tag, message))
        self.info["messages"].append({"date": "2026-12-17 11:00:00.000000000", "tag": tag, "message": message,
                                      "_revision_number": changelog.current_patch_set(c)})

    def submit_if_ready(self, c):
        self.submitted.append(c["_number"])
        return True


class FakeRepo:
    def __init__(self, files):
        self.files = files

    def fetch(self, ref, number):
        pass

    def conflicts(self, rev):
        return self.files

    def tip(self):
        return "main"

    def base(self, rev):
        return "main"   # made on the latest main: submitted without building it again


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (anthropic)")
class Flagging(unittest.TestCase):
    def reviewer(self, info, mergeable, files=("PhyslibFrontier.lean",)):
        reviewer = main.Reviewer.__new__(main.Reviewer)
        reviewer.cfg, reviewer.gerrit, reviewer.repo = CFG, FakeGerrit(info, mergeable), FakeRepo(list(files))
        reviewer.state, reviewer.account_id = mock.Mock(data={}), ME
        return reviewer

    def test_a_change_that_can_merge_is_submitted(self):
        reviewer = self.reviewer(change([verdict(2)], 2), mergeable=True)
        reviewer._submit(reviewer.gerrit.info)
        self.assertEqual((reviewer.gerrit.submitted, reviewer.gerrit.notes), ([79], []))

    def test_only_a_change_this_reviewer_passed_is_submitted(self):
        info = change([verdict(2)], 2)
        info["labels"]["Verified"]["all"] = [{"_account_id": 1000099, "value": 1}]   # another account's +1
        reviewer = self.reviewer(info, mergeable=True)
        reviewer._submit(info)
        self.assertEqual(reviewer.gerrit.submitted, [])

    def test_one_that_cant_is_flagged_once_naming_the_files(self):
        info = change([verdict(2)], 2, claimed=True)
        reviewer = self.reviewer(info, mergeable=False)
        reviewer._submit(info)
        reviewer._submit(info)   # the next poll: already said
        self.assertEqual(reviewer.gerrit.submitted, [])
        self.assertEqual(len(reviewer.gerrit.notes), 1)
        tag, text = reviewer.gerrit.notes[0]
        self.assertEqual(tag, changelog.CONFLICT)
        self.assertIn("`PhyslibFrontier.lean`", text)
        self.assertIn("update 1 of 4", text)
        self.assertIn("question `q` has until", text)
        self.assertEqual(changelog.needs_work(info), "conflict")

    def test_after_four_updates_it_is_abandoned(self):
        found = [verdict(k, minute=k) for k in range(2, 7)]   # passed at 2, then four updates that passed
        info = change(found, 6)
        reviewer = self.reviewer(info, mergeable=False)
        reviewer._submit(info)
        self.assertIn("all 4 updates", reviewer.gerrit.notes[0][1])
        self.assertTrue(changelog.out_of_updates(info, CFG))
        why = reviewer._unclaimed_problem(info, changelog.settings(CFG))
        self.assertIn("had all 4 updates", why)
        self.assertIn("still can't merge", why)


@unittest.skipUnless(PACKAGES, "needs the reviewer's packages (anthropic)")
class FindingConflicts(unittest.TestCase):
    def test_the_files_that_conflict_with_main(self):
        folder = Path(tempfile.mkdtemp())
        work = folder / "work"
        run = lambda *args: subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@x", *args],  # noqa: E731
                                           check=True, capture_output=True, text=True).stdout.strip()
        work.mkdir()
        run("init", "-q", "-b", "main")
        (work / "A.lean").write_text("a\n")
        (work / "B.lean").write_text("b\n")
        run("add", "-A")
        run("commit", "-q", "-m", "base")
        run("checkout", "-q", "-b", "change")
        (work / "A.lean").write_text("a, the change's\n")
        (work / "B.lean").write_text("b, the change's\n")
        run("commit", "-q", "-am", "change")
        run("checkout", "-q", "main")
        (work / "A.lean").write_text("a, main's\n")
        run("commit", "-q", "-am", "main")
        with mock.patch.object(sandbox, "REPO", folder / "bare"):
            repo = sandbox.Repo(str(work), "main")
            repo.fetch("refs/heads/change", 79)
            self.assertEqual(repo.conflicts(repo.git("rev-parse", "refs/review/79").decode().strip()), ["A.lean"])

    def test_a_change_merged_into_main_for_the_merge_test(self):
        folder = Path(tempfile.mkdtemp())
        work = folder / "work"
        run = lambda *args: subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@x", *args],  # noqa: E731
                                           check=True, capture_output=True, text=True).stdout.strip()
        work.mkdir()
        run("init", "-q", "-b", "main")
        (work / "A.lean").write_text("a\n")
        run("add", "-A")
        run("commit", "-q", "-m", "base")
        run("checkout", "-q", "-b", "change")
        (work / "B.lean").write_text("b, the change's\n")
        run("add", "-A")
        run("commit", "-q", "-m", "change")
        run("checkout", "-q", "main")
        (work / "A.lean").write_text("a, main's\n")
        run("commit", "-q", "-am", "main")
        with mock.patch.object(sandbox, "REPO", folder / "bare"):
            repo = sandbox.Repo(str(work), "main")
            repo.fetch("refs/heads/change", 79)
            rev = repo.git("rev-parse", "refs/review/79").decode().strip()
            merged = repo.merged(rev, "Title\n\nTask: clean-up\n")
            self.assertEqual(repo.base(merged), repo.tip())
            self.assertEqual((repo.file(merged, "A.lean"), repo.file(merged, "B.lean")), ("a, main's\n", "b, the change's\n"))
            self.assertEqual(repo.changed_files(merged), ["B.lean"])   # what the change adds to main


if __name__ == "__main__":
    unittest.main()
