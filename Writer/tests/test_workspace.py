"""What the writer uploads (workspace.py): a new patch set is exactly the change's parent plus the
agent's allowed changes, whatever earlier patch sets contained; bringing a change up to date
with the latest main (Workspace.onto), resolving a conflict in the root file's imports itself; and
git never running anything a repository planted in the workspace sets up.

Run from Writer/: python3 -m unittest discover -s tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "writer"))
from workspace import GIT_SAFETY, ROOT_FILE, PathError, Workspace, merge_root_imports  # noqa: E402

CHANGE_ID = "Change-Id: I" + "0" * 40


class Uploading(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(Path(folder.name) / "data")
        self.ws.root.mkdir(parents=True)
        self.ws.git("init", "-q")
        self.write({"A.lean": "original\n", "B.lean": "b\n", "C.lean": "c\n"})
        self.ws.git("add", "-A")
        self.commit("parent")
        self.base = self.ws.git("rev-parse", "HEAD").strip()

    def write(self, files):
        for name, text in files.items():
            (self.ws.root / name).write_text(text)

    def commit(self, message):
        self.ws.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", message)

    def tree(self):
        return {name: self.ws.git("show", f"HEAD:{name}")
                for name in self.ws.git("ls-tree", "-r", "--name-only", "HEAD").split()}

    def test_a_revision_can_delete_or_undo_what_an_earlier_patch_set_did(self):
        # Patch set 1 adds X.lean and edits A.lean.
        self.write({"X.lean": "added in patch set 1\n", "A.lean": "edited in patch set 1\n"})
        self.ws.git("add", "-A")
        self.commit(f"patch set 1\n\n{CHANGE_ID}")
        # The revision deletes X.lean, puts A.lean back as in the parent, and edits B.lean.
        (self.ws.root / "X.lean").unlink()
        self.write({"A.lean": "original\n", "B.lean": "b, revised\n"})
        changed, deleted = self.ws.changes(self.base)
        self.ws.amend(self.base, changed + deleted, f"patch set 2\n\n{CHANGE_ID}", "t", "t@example.com")
        self.assertEqual(self.tree(), {"A.lean": "original\n", "B.lean": "b, revised\n", "C.lean": "c\n"})
        self.assertEqual(self.ws.git("rev-parse", "HEAD~1").strip(), self.base)   # the same parent

    def test_only_the_files_given_are_uploaded(self):
        self.write({"A.lean": "edited in patch set 1\n"})
        self.ws.git("add", "-A")
        self.commit(f"patch set 1\n\n{CHANGE_ID}")
        self.write({"B.lean": "b, revised\n", "C.lean": "c, but the task may not change it\n"})
        self.ws.amend(self.base, ["A.lean", "B.lean"], f"patch set 2\n\n{CHANGE_ID}", "t", "t@example.com")
        self.assertEqual(self.tree(), {"A.lean": "edited in patch set 1\n", "B.lean": "b, revised\n", "C.lean": "c\n"})

    def test_a_new_change_is_the_parent_plus_its_files(self):
        self.write({"A.lean": "edited\n"})
        (self.ws.root / "B.lean").unlink()
        self.ws.commit(["A.lean", "B.lean"], "a new change", "t", "t@example.com")
        self.assertEqual(self.tree(), {"A.lean": "edited\n", "C.lean": "c\n"})

    def test_an_empty_list_is_refused_rather_than_staging_everything(self):
        self.write({"A.lean": "edited\n"})
        with self.assertRaises(ValueError):
            self.ws.commit([], "nothing", "t", "t@example.com")
        with self.assertRaises(ValueError):
            self.ws.amend(self.base, [], "nothing", "t", "t@example.com")


ROOT = "import Init\nimport PhyslibFrontier.A\nimport PhyslibFrontier.C\n"


class BringingUpToDate(unittest.TestCase):
    """main moves on after a change's patch set: the writer puts the change onto the latest main."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(Path(folder.name) / "data")
        self.ws.root.mkdir(parents=True)
        self.ws.git("init", "-q")
        self.write({ROOT_FILE: ROOT, "Notes.md": "one\ntwo\nthree\n", "Old.lean": "old\n"})
        self.commit("base")
        self.base = self.head()

    def write(self, files):
        for name, text in files.items():
            (self.ws.root / name).write_text(text)

    def commit(self, message):
        self.ws.git("add", "-A")
        self.ws.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", message)

    def head(self):
        return self.ws.git("rev-parse", "HEAD").strip()

    def branches(self, change: dict, main: dict, delete: str | None = None):
        """A patch set making `change` (and deleting `delete`) on the base, and main moving on with `main`."""
        self.write(change)
        if delete:
            (self.ws.root / delete).unlink()
        self.commit(f"the change\n\n{CHANGE_ID}")
        patch_set = self.head()
        self.ws.git("checkout", "-q", "--detach", self.base)
        self.write(main)
        self.commit("main moves on")
        return patch_set, self.head()

    def files(self):
        return {p.name: p.read_text() for p in self.ws.root.iterdir() if p.is_file()}

    def test_without_conflicts_the_change_lands_on_the_latest_main(self):
        patch_set, main = self.branches({"B.lean": "new\n"}, {"Other.md": "from main\n"}, delete="Old.lean")
        self.assertEqual(self.ws.onto(patch_set, main), ([], False))
        self.assertEqual(self.ws.changes(main), (["B.lean"], ["Old.lean"]))   # only the change's own files
        self.ws.commit(["B.lean", "Old.lean"], f"the change, up to date\n\n{CHANGE_ID}", "t", "t@example.com")
        self.assertEqual(self.ws.git("rev-parse", "HEAD~1").strip(), main)   # on the latest main
        self.assertEqual(sorted(self.ws.git("ls-tree", "--name-only", "HEAD").split()),
                         ["B.lean", "Notes.md", "Other.md", ROOT_FILE])

    def test_a_conflict_in_the_root_files_imports_is_resolved_here(self):
        patch_set, main = self.branches(
            {ROOT_FILE: ROOT.replace("A\n", "A\nimport PhyslibFrontier.B\n"), "B.lean": "b\n"},
            {ROOT_FILE: ROOT.replace("A\n", "A\nimport PhyslibFrontier.Ab\n"), "Ab.lean": "ab\n"})
        self.assertEqual(self.ws.onto(patch_set, main), ([], True))
        self.assertEqual(self.files()[ROOT_FILE], "import Init\nimport PhyslibFrontier.A\nimport PhyslibFrontier.Ab\n"
                                                  "import PhyslibFrontier.B\nimport PhyslibFrontier.C\n")
        self.assertEqual(self.ws.marked([ROOT_FILE]), [])

    def test_other_conflicts_are_left_marked_for_the_agent(self):
        patch_set, main = self.branches({"Notes.md": "one\nTWO, the change's\nthree\n"},
                                        {"Notes.md": "one\nTWO, main's\nthree\n"})
        conflicts, resolved = self.ws.onto(patch_set, main)
        self.assertEqual((conflicts, resolved), (["Notes.md"], False))
        self.assertEqual(self.ws.marked(["Notes.md"]), ["Notes.md"])
        self.assertIn("TWO, main's", self.files()["Notes.md"])
        self.assertIn("TWO, the change's", self.files()["Notes.md"])
        self.assertFalse((self.ws.git_dir / "CHERRY_PICK_HEAD").exists())
        self.assertEqual(self.ws.git("diff", "--cached", "--name-only"), "")   # nothing staged

    def test_a_snapshot_tells_whether_anything_changed(self):
        before = self.ws.snapshot()
        self.assertEqual(self.ws.snapshot(), before)
        self.write({"Notes.md": "changed\n"})
        self.assertNotEqual(self.ws.snapshot(), before)


class PlantedRepositories(unittest.TestCase):
    """Code run in the sandbox can write anything in the workspace, such as a git repository of its own whose
    settings run a command. The writer's git commands must never run it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.ws = Workspace(self.folder / "data")
        self.ws.root.mkdir(parents=True)
        self.ws.git("init", "-q")
        (self.ws.root / "A.lean").write_text("a\n")
        self.ws.git("add", "-A")
        self.ws.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base")
        self.base = self.ws.git("rev-parse", "HEAD").strip()

    def plant(self) -> tuple[Path, Path]:
        """A repository in PhyslibFrontier/X whose filter, run by any git status in it, makes a marker file."""
        nested, marker = self.ws.root / "PhyslibFrontier" / "X", self.folder / "marker"
        nested.mkdir(parents=True)

        def git(*args):
            subprocess.run(["git", "-C", str(nested), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                           check=True, capture_output=True)
        git("init", "-q")
        (nested / ".gitattributes").write_text("* filter=planted\n")
        (nested / "f.txt").write_text("one\n")
        git("add", "-A")
        git("commit", "-q", "-m", "planted")
        git("config", "filter.planted.clean", f"touch '{marker}'; cat")
        (nested / "f.txt").write_text("changed, so git status runs the filter\n")
        return nested, marker

    def test_a_planted_repository_is_removed_and_its_filter_never_runs(self):
        for read in (lambda: self.ws.changes(self.base), self.ws.snapshot,
                     lambda: self.ws.diff(self.base, 3, ["PhyslibFrontier/X"]),
                     lambda: self.ws.line_counts(self.base, ["PhyslibFrontier/X"])):
            nested, marker = self.plant()
            read()
            self.assertFalse(marker.exists())
            self.assertFalse((nested / ".git").exists())
            self.assertTrue((nested / "f.txt").exists())   # its files are left, as ordinary files
            subprocess.run(["rm", "-rf", str(nested)], check=True)

    def test_a_git_file_or_link_anywhere_is_removed_but_not_followed(self):
        outside = self.folder / "outside"
        outside.mkdir()
        (outside / "keep").write_text("mine\n")
        (self.ws.root / "Questions" / "q").mkdir(parents=True)
        (self.ws.root / "Questions" / "q" / ".git").symlink_to(outside)
        (self.ws.root / "Questions" / ".GIT").write_text("gitdir: /somewhere\n")
        self.ws.changes(self.base)
        self.assertFalse((self.ws.root / "Questions" / "q" / ".git").is_symlink())
        self.assertFalse((self.ws.root / "Questions" / ".GIT").exists())
        self.assertEqual((outside / "keep").read_text(), "mine\n")

    def test_the_build_folder_is_left_alone(self):
        packages = self.ws.root / ".lake" / "packages" / "mathlib"
        (packages / ".git").mkdir(parents=True)
        self.ws.changes(self.base)
        self.assertTrue((packages / ".git").is_dir())

    def test_a_submodule_is_refused(self):
        self.ws.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},Sub")
        self.ws.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "a submodule")
        with self.assertRaises(PathError):
            self.ws.changes(self.ws.git("rev-parse", "HEAD").strip())


class MergingRootImports(unittest.TestCase):
    def test_both_sides_imports_sorted_with_removals_kept(self):
        base = "import Init\nimport M.A\nimport M.B\n"
        ours = "import Init\nimport M.A\nimport M.B\nimport M.D\n"          # main added D
        theirs = "import Init\nimport M.A\nimport M.C\n"                     # the change removed B, added C
        self.assertEqual(merge_root_imports(base, ours, theirs), "import Init\nimport M.A\nimport M.C\nimport M.D\n")

    def test_a_change_that_edited_more_than_imports_is_left_to_the_agent(self):
        base = "/- header -/\nimport M.A\n"
        self.assertIsNone(merge_root_imports(base, base + "import M.B\n", "/- new header -/\nimport M.A\nimport M.C\n"))


class PushingOnlyTheChange(unittest.TestCase):
    def test_it_fetches_the_branch_just_before_pushing(self):
        # So git knows the Core's latest commit, and uploads only the change, not the project's whole history.
        from unittest import mock
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ws = Workspace(Path(folder.name) / "data")
        ws.data.mkdir(parents=True, exist_ok=True)
        order = []
        with mock.patch.object(ws, "git", side_effect=lambda *args: order.append(("git", args)) or ""), \
                mock.patch("subprocess.run", side_effect=lambda command, **kw: order.append(("push", command))
                           or subprocess.CompletedProcess(command, 0, "", "")):
            ws.push("https://frontier.example/PhyslibFrontier", "me", Path(folder.name) / "pw", "main")
        self.assertEqual(order[0], ("git", ("fetch", "-q", "--no-tags", "https://frontier.example/PhyslibFrontier",
                                            "+refs/heads/main:refs/remotes/core/main")))
        self.assertEqual(order[1][0], "push")
        # It's only for a smaller upload: if the fetch fails, the push still goes.
        order.clear()
        with mock.patch.object(ws, "git", side_effect=RuntimeError("offline")), \
                mock.patch("subprocess.run", side_effect=lambda command, **kw: order.append(("push", command))
                           or subprocess.CompletedProcess(command, 0, "", "")):
            ws.push("https://frontier.example/PhyslibFrontier", "me", Path(folder.name) / "pw", "main")
        self.assertEqual([kind for kind, _ in order], ["push"])


class OverHTTP11(unittest.TestCase):
    def test_every_git_command_talks_http_1_1_to_the_core(self):
        # Older gits (2.43, say) send a push bigger than 1 MB over HTTP/2 with their chunked framing still in it,
        # and the Core's Gerrit fails it with HTTP 500. Over HTTP/1.1 it goes through, at any size.
        settings = [GIT_SAFETY[i + 1] for i, arg in enumerate(GIT_SAFETY) if arg == "-c"]
        self.assertIn("http.version=HTTP/1.1", settings)


if __name__ == "__main__":
    unittest.main()
