"""CI-scripts/35-reference-keys: every `[ref: key]` in a changed Lean file has an entry in
docs/references.bib. Run from Reviewer/: python3 -m unittest discover -s tests
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "CI-scripts" / "35-reference-keys"

BIB = """@book{landau_mechanics,
  author = {Landau, L. D. and Lifshitz, E. M.},
  title = {Mechanics},
}

@comment{not_an_entry, this is a comment}

@Article{ Dirac1928 ,
  title = {The quantum theory of the electron},
}
"""


def lean(*refs):
    items = "\n".join(f"* A source. {ref}" for ref in refs)
    return f"/-!\n# A file\n\n## iv. References\n\n{items}\n-/\n"


class ReferenceKeys(unittest.TestCase):

    def run_script(self, files, changed=None):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            for path, content in files.items():
                target = source / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
            changed = list(files) if changed is None else changed
            (root / "changed-files.txt").write_text("".join(f"{path}\n" for path in changed))
            env = {**os.environ, "CI_SOURCE": str(source), "CI_CHANGED_FILES": str(root / "changed-files.txt")}
            return subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env)

    def test_it_is_a_ci_script_that_runs_after_the_build(self):
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        self.assertFalse(SCRIPT.name.startswith("0"))

    def test_keys_with_entries_pass(self):
        result = self.run_script({"docs/references.bib": BIB,
                                  "PhyslibFrontier/A.lean": lean("[ref: landau_mechanics]", "[ref:Dirac1928]",
                                                                 "[ref: landau_mechanics, Dirac1928]")})
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_key_with_no_entry_fails_naming_it_and_its_line(self):
        result = self.run_script({"docs/references.bib": BIB,
                                  "PhyslibFrontier/A.lean": lean("[ref: landau_mechanics]", "[ref: jackson]")},
                                 changed=["PhyslibFrontier/A.lean"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("PhyslibFrontier/A.lean:7:", result.stdout)
        self.assertIn("`jackson`", result.stdout)
        self.assertNotIn("landau_mechanics`", result.stdout)

    def test_each_of_several_keys_is_checked(self):
        result = self.run_script({"docs/references.bib": BIB,
                                  "PhyslibFrontier/A.lean": lean("[ref: landau_mechanics, jackson]")})
        self.assertEqual(result.returncode, 1)
        self.assertIn("`jackson`", result.stdout)

    def test_a_comment_in_the_bibliography_is_not_an_entry(self):
        result = self.run_script({"docs/references.bib": BIB, "PhyslibFrontier/A.lean": lean("[ref: not_an_entry]")})
        self.assertEqual(result.returncode, 1)

    def test_an_empty_tag_fails(self):
        result = self.run_script({"docs/references.bib": BIB, "PhyslibFrontier/A.lean": lean("[ref: ]")})
        self.assertEqual(result.returncode, 1)
        self.assertIn("names no key", result.stdout)

    def test_no_bibliography_fails_any_citation(self):
        result = self.run_script({"PhyslibFrontier/A.lean": lean("[ref: landau_mechanics]")})
        self.assertEqual(result.returncode, 1)
        self.assertIn("there is no `docs/references.bib`", result.stdout)

    def test_only_changed_files_are_checked(self):
        result = self.run_script({"docs/references.bib": BIB,
                                  "PhyslibFrontier/Old.lean": lean("[ref: jackson]"),
                                  "PhyslibFrontier/New.lean": lean("[ref: landau_mechanics]")},
                                 changed=["PhyslibFrontier/New.lean"])
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_changing_the_bibliography_checks_every_file(self):
        bib_without_dirac = BIB.split("@Article")[0]
        result = self.run_script({"docs/references.bib": bib_without_dirac,
                                  "PhyslibFrontier/Old.lean": lean("[ref: Dirac1928]")},
                                 changed=["docs/references.bib"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("PhyslibFrontier/Old.lean", result.stdout)


if __name__ == "__main__":
    unittest.main()
