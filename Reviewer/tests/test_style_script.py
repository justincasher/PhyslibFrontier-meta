"""The style check's line length (CI-scripts/20-style, long_lines_check): at most 100 characters, except a line
with a URL and an import line of any kind, since a module's name can't be split across lines.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "CI-scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
_loader = importlib.machinery.SourceFileLoader("style_script", str(SCRIPTS / "20-style"))
_spec = importlib.util.spec_from_loader("style_script", _loader)
style = importlib.util.module_from_spec(_spec)
_loader.exec_module(style)

LONG_MODULE = "PhyslibFrontier.Particles.BeyondTheStandardModel.PatiSalam.TwoGenerationsWithFlavorSymmetryEmbedding"


def flagged(*lines: str) -> list[int]:
    """The numbers of the lines the check flags (lines as the script reads them, with their newline)."""
    return [number for _, number in style.long_lines_check([(n, line + "\n") for n, line in enumerate(lines, 1)])]


class LineLength(unittest.TestCase):
    def test_a_line_over_100_characters_is_flagged(self):
        self.assertEqual(flagged("x" * 100, "x" * 101), [2])
        self.assertEqual(flagged("lemma " + "a" * 100 + " : True := trivial"), [1])

    def test_every_kind_of_import_line_may_be_longer(self):
        for kind in ("import", "public import", "meta import", "public meta import", "private import"):
            line = f"{kind} {LONG_MODULE}"
            self.assertGreater(len(line), 100)
            self.assertEqual(flagged(line), [], kind)

    def test_only_an_import_at_the_start_of_a_line(self):
        # A long line that only mentions an import, such as a comment, is still flagged.
        self.assertEqual(flagged(f"-- this used to be the import {LONG_MODULE}"), [1])
        self.assertEqual(flagged(f"/-- see `import {LONG_MODULE}` -/"), [1])

    def test_a_line_with_a_url_may_be_longer(self):
        self.assertEqual(flagged("-- https://example.org/" + "a" * 120), [])


if __name__ == "__main__":
    unittest.main()
