"""Packages pinned only to code upstream has merged or released (app/sandbox.py: check_revisions_upstream).

Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
import sandbox  # noqa: E402

MASTER, RELEASED, BRANCH_ONLY = "a" * 40, "b" * 40, "c" * 40


def github(contains):
    """GitHub's API for one repository whose refs contain the commits `contains` says: {ref: {commits}}."""
    asked = []

    def fetch(url):
        asked.append(url)
        if url.endswith("/repos/leanprover-community/mathlib4"):
            return {"default_branch": "master"}
        rev, ref = url.split("/compare/")[1].split("?")[0].split("...")
        if ref not in contains:
            return {}                                   # GitHub's 404: no such tag
        return {"status": "identical" if rev in contains[ref] else "diverged"}
    fetch.asked = asked
    return fetch


def manifest(rev, input_rev):
    return json.dumps({"packages": [{"name": "mathlib", "type": "git", "rev": rev, "inputRev": input_rev,
                                     "url": "https://github.com/leanprover-community/mathlib4"}]})


class Upstream(unittest.TestCase):
    def setUp(self):
        self.fetch = github({"master": {MASTER}, "refs/tags/v4.37.1": {RELEASED, MASTER}, "bump/v4.38": {BRANCH_ONLY}})

    def test_a_commit_on_the_default_branch(self):
        sandbox.check_revisions_upstream(manifest(MASTER, "master"), fetch=self.fetch)

    def test_a_release_tag_off_the_default_branch_as_mathlib_tags_its_releases(self):
        sandbox.check_revisions_upstream(manifest(RELEASED, "v4.37.1"), fetch=self.fetch)
        self.assertTrue(self.fetch.asked[-1].endswith(f"/compare/{RELEASED}...refs/tags/v4.37.1?per_page=1"))

    def test_not_a_commit_only_on_another_branch_even_named_as_a_release(self):
        for input_rev in ("bump/v4.38", "master", "v4.38.0", "v4.37.1"):
            with self.assertRaises(sandbox.DependencyError) as error:
                sandbox.check_revisions_upstream(manifest(BRANCH_ONLY, input_rev), fetch=self.fetch)
            self.assertIn("isn't on the `master` branch", str(error.exception))

    def test_only_release_shaped_tags_count(self):
        fetch = github({"master": set(), "refs/tags/nightly-2026-12-20": {RELEASED}})
        with self.assertRaises(sandbox.DependencyError):
            sandbox.check_revisions_upstream(manifest(RELEASED, "nightly-2026-12-20"), fetch=fetch)
        self.assertFalse(any("nightly" in url for url in fetch.asked))   # never even asked


if __name__ == "__main__":
    unittest.main()
