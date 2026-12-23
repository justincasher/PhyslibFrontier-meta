"""CI-scripts/60-lean-linters: it skips loading the library only when no library file changed, saying exactly what
lib/lean_linters.lean says then; otherwise it runs that file, as before.

Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "CI-scripts" / "60-lean-linters"
LEAN_SAYS = "No declarations in the changed files to lint."   # lib/lean_linters.lean, with nothing to lint


class LeanLinters(unittest.TestCase):
    def run_with(self, changed: list[str] | None):
        folder = Path(tempfile.mkdtemp())
        (folder / "lake").write_text("#!/bin/sh\necho \"lake $*\"\n")           # stands in for Lean
        (folder / "lake").chmod(0o755)
        env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "CI_CHANGED_FILES": str(folder / "changed.txt")}
        if changed is not None:
            (folder / "changed.txt").write_text("".join(f"{line}\n" for line in changed))
        return subprocess.run(["sh", str(SCRIPT)], capture_output=True, text=True, env=env)

    def test_no_library_file_changed_says_so_without_lean(self):
        for changed in ([], ["Questions/q/Evidence/Basic.md"], ["lakefile.toml", "lake-manifest.json", "lean-toolchain"],
                        ["Questions/q/Evidence/Challenge.lean", "Papers/2101.00001/links.jsonl"]):
            done = self.run_with(changed)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, LEAN_SAYS), changed)
        self.assertIn(LEAN_SAYS, (SCRIPT.parent / "lib" / "lean_linters.lean").read_text())

    def test_a_library_file_runs_the_linters(self):
        for changed in (["PhyslibFrontier/Optics/Lens.lean"], ["README.md", "PhyslibFrontier.lean"]):
            done = self.run_with(changed)
            self.assertTrue(done.stdout.startswith("lake env lean --run "), (changed, done.stdout))
            self.assertTrue(done.stdout.strip().endswith("lib/lean_linters.lean"))

    def test_without_the_list_it_leaves_lean_to_report_it(self):
        self.assertTrue(self.run_with(None).stdout.startswith("lake env lean --run "))


if __name__ == "__main__":
    unittest.main()
