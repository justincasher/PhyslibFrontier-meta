"""Physlib's handbook pages, as the writer and the reviewers read them (Reviewer/app/handbooks.py): only
the copy's own files, never a link, which could point at any file on this computer.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "writer"))
import handbook  # noqa: E402

CFG = {"handbook_path": "docs/ContributionHandbook", "physlib_exclude": []}


class PhyslibPages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.checkout = self.folder / "handbook"
        (self.checkout / CFG["handbook_path"]).mkdir(parents=True)
        (self.folder / "secret").write_text("not a handbook page\n")

    def pages(self):
        return handbook._handbooks.physlib_pages(CFG, self.checkout, log=lambda _: None)

    def test_a_link_is_left_out(self):
        docs = self.checkout / CFG["handbook_path"]
        (docs / "Style.md").write_text("# Style\n")
        (docs / "Secret.md").symlink_to(self.folder / "secret")
        self.assertEqual(self.pages(), {"Style.md": "# Style\n"})

    def test_a_handbook_folder_leading_outside_the_copy_is_left_out(self):
        outside = self.folder / "elsewhere"
        outside.mkdir()
        (outside / "Page.md").write_text("from outside\n")
        docs = self.checkout / CFG["handbook_path"]
        docs.rmdir()
        docs.symlink_to(outside)
        self.assertEqual(self.pages(), {})


if __name__ == "__main__":
    unittest.main()
