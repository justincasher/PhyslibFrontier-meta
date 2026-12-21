"""Downloading the dependencies (writer/sandbox.py): only commits already on their repository's default
branch are fetched, as the reviewer checks, those lakefile.toml names included; and `lake update`'s new
manifest is checked the same way before it is accepted. GitHub and Docker are replaced here.

Run from Writer/: python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
import sandbox  # noqa: E402

DEPS = tomllib.loads((WRITER.parent / "Reviewer" / "reviewer.toml").read_text())["dependencies"]
MERGED, UNMERGED, LATER = "a" * 40, "b" * 40, "c" * 40
PHYSLIB = "https://github.com/leanprover-community/physlib.git"


def files(lakefile_rev: str = MERGED, manifest_rev: str = MERGED) -> dict[str, str]:
    lakefile = f'name = "PhyslibFrontier"\n\n[[require]]\nname = "Physlib"\ngit = "{PHYSLIB}"\nrev = "{lakefile_rev}"\n'
    manifest = {"version": "1.1.0", "packages": [
        {"name": "Physlib", "type": "git", "url": PHYSLIB, "rev": manifest_rev, "inputRev": lakefile_rev}]}
    return {"lean-toolchain": "leanprover/lean4:v4.36.0\n", "lakefile.toml": lakefile,
            "lake-manifest.json": json.dumps(manifest)}


class GitHub:
    """GitHub's API as check_revisions_upstream reads it: MERGED and LATER are on the default branch."""

    def __init__(self):
        self.asked = []

    def __call__(self, url: str) -> dict:
        self.asked.append(url)
        if "/compare/" not in url:
            return {"default_branch": "master"}
        rev = url.split("/compare/")[1].split("...")[0]
        return {"status": "ahead"} if rev in (MERGED, LATER) else {"status": "diverged"} if len(rev) == 40 else {}


class Upstream(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = Path(folder.name) / "workspace"
        self.workspace.mkdir()
        with mock.patch.object(sandbox, "docker", return_value="{}"):
            self.box = sandbox.Sandbox({"sandbox": {"image": "image"}}, DEPS, self.workspace, Path(folder.name) / "state")
        self.github = GitHub()
        patcher = mock.patch.object(sandbox.reviewer_sandbox, "_github_json", self.github)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, dependency_files: dict[str, str]) -> None:
        for name, text in dependency_files.items():
            (self.workspace / name).write_text(text)

    def test_merged_commits_pass(self):
        self.box.check_upstream(files())

    def test_a_manifest_commit_not_on_the_default_branch_is_refused(self):
        with self.assertRaises(sandbox.DependencyError):
            self.box.check_upstream(files(manifest_rev=UNMERGED))

    def test_a_lakefile_commit_not_on_the_default_branch_is_refused(self):
        # Lake would fetch it for a dependency the manifest doesn't pin, and `lake update` always does.
        with self.assertRaises(sandbox.DependencyError):
            self.box.check_upstream(files(lakefile_rev=UNMERGED))

    def test_a_lakefile_revision_must_be_a_commit(self):
        with self.assertRaises(sandbox.DependencyError):   # a branch can be moved to any commit
            self.box.check_upstream(files(lakefile_rev="some-branch"))

    def test_a_reservoir_dependency_is_checked_in_the_repository_the_manifest_names(self):
        found = files(lakefile_rev=UNMERGED)
        found["lakefile.toml"] = found["lakefile.toml"].replace(f'git = "{PHYSLIB}"\n', 'scope = "leanprover-community"\n')
        self.assertEqual(sandbox.lakefile_revisions(found), [{"name": "Physlib", "url": PHYSLIB, "rev": UNMERGED}])
        found["lake-manifest.json"] = json.dumps({"packages": []})
        with self.assertRaises(sandbox.DependencyError):   # no repository to check it in
            sandbox.lakefile_revisions(found)

    def test_a_commit_found_on_the_default_branch_is_not_asked_about_again(self):
        self.box.check_upstream(files())
        asked = len(self.github.asked)
        self.box.check_upstream(files())
        self.assertEqual(len(self.github.asked), asked)

    def test_lake_update_is_not_run_from_an_unmerged_commit(self):
        self.write(files(lakefile_rev=UNMERGED))
        with mock.patch.object(self.box, "_with_dependency_files") as run:
            result = self.box.update_dependencies("Physlib")
        run.assert_not_called()
        self.assertFalse(result.passed)

    def test_the_manifest_lake_update_writes_is_checked_before_it_is_accepted(self):
        self.write(files())
        for rev, accepted in ((UNMERGED, False), (LATER, True)):
            after = json.loads(files()["lake-manifest.json"])
            after["packages"][0]["rev"] = rev
            with mock.patch.object(self.box, "_with_dependency_files",
                                   return_value=(sandbox.Result(0, ""), {"lake-manifest.json": json.dumps(after)})):
                result = self.box.update_dependencies("Physlib")
            self.assertEqual(result.passed, accepted, result.output)
            written = json.loads((self.workspace / "lake-manifest.json").read_text())["packages"][0]["rev"]
            self.assertEqual(written, LATER if accepted else MERGED)


if __name__ == "__main__":
    unittest.main()
