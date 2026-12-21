"""The question evidence check (CI-scripts/80-question-evidence): which questions it checks, what their files may
print when compiled, and how the Lean checker's (lib/axioms.lean) results reach the author. `lake` is stubbed here;
the checker itself needs a built project. Run from Reviewer/: python3 -m unittest discover -s tests
"""

import importlib.machinery
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CI_SCRIPTS = Path(__file__).resolve().parent.parent / "CI-scripts"
sys.path.insert(0, str(CI_SCRIPTS / "lib"))
_loader = importlib.machinery.SourceFileLoader("question_evidence", str(CI_SCRIPTS / "80-question-evidence"))
_spec = importlib.util.spec_from_loader("question_evidence", _loader)
qe = importlib.util.module_from_spec(_spec)
_loader.exec_module(qe)

CHALLENGE = "import PhyslibFrontier\n\nlemma foo : True := sorry\n"
SOLUTION = "import PhyslibFrontier\n\nlemma helper : True := trivial\n\nlemma foo : True := helper\n"


class Evidence(unittest.TestCase):
    def setUp(self):
        self.source = Path(tempfile.mkdtemp())
        self.compiled = []          # (question, file) for every file compiled
        self.output = {}            # file name ("Challenge.lean") or question -> (returncode, output) when compiled
        self.checker = None         # what the Lean checker prints, or None to answer COMPARATOR-OK for each question
        self.listing = ""

    def write(self, path, text):
        (self.source / path).parent.mkdir(parents=True, exist_ok=True)
        (self.source / path).write_text(text)

    def question(self, name, challenge=CHALLENGE, solution=SOLUTION):
        self.write(f"Questions/{name}/Question.md", "# A question\n")
        if challenge is not None:
            self.write(f"Questions/{name}/Evidence/Challenge.lean", challenge)
        if solution is not None:
            self.write(f"Questions/{name}/Evidence/Solution.lean", solution)

    def run_check(self, changed):
        def run(args, **kwargs):
            if "--run" in args:
                self.listing = Path(args[-1]).read_text()
                questions = [line.split("\t")[0] for line in self.listing.splitlines()]
                text = self.checker if self.checker is not None else "AXIOMS-OK 10 0\n" + "".join(
                    f"COMPARATOR-OK\t{q}\n" for q in questions)
                return mock.Mock(returncode=0 if "COMPARE\t" not in text and "KERNEL" not in text else 1,
                                 stdout=text, stderr="")
            copy = Path(args[-1])
            question = copy.parent.name
            self.compiled.append((question, copy.stem))
            code, text = self.output.get((question, copy.name), self.output.get(copy.name, (0, "")))
            return mock.Mock(returncode=code, stdout=text.replace("FILE", str(copy)), stderr="")
        listed = self.source / "changed.txt"
        listed.write_text("\n".join(changed) + "\n")
        with mock.patch.object(qe, "SOURCE", self.source), mock.patch("common.SOURCE", self.source), \
                mock.patch("common.CHANGED_FILES", listed), mock.patch.object(qe.subprocess, "run", run), \
                mock.patch("builtins.print") as printed:
            code = qe.main()
        return code, "\n".join(" ".join(map(str, c.args)) for c in printed.call_args_list)

    # Which questions are checked

    def test_a_changed_file_checks_its_question_reading_both_files(self):
        self.question("q1")
        self.question("q2")
        code, _ = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.compiled), [("q1", "Challenge"), ("q1", "Solution")])
        self.assertTrue(self.listing.startswith("q1\t"))
        self.assertIn("Solution.olean", self.listing)

    def test_a_library_change_checks_every_question_with_evidence_in_lean(self):
        self.question("q1")
        self.question("q2", solution=None)
        self.question("q3", challenge=None, solution=None)   # only its Question.md
        self.write("PhyslibFrontier/Optics/Mirror.lean", "")
        for changed in ("PhyslibFrontier/Optics/Mirror.lean", "PhyslibFrontier.lean", "lakefile.toml",
                        "lake-manifest.json", "lean-toolchain"):
            with self.subTest(changed=changed):
                self.compiled = []
                code, _ = self.run_check([changed])
                self.assertEqual(code, 0)
                self.assertEqual(sorted(self.compiled), [("q1", "Challenge"), ("q1", "Solution"), ("q2", "Challenge")])

    def test_markdown_alone_checks_no_question_and_runs_no_lean(self):
        self.question("q1")
        code, _ = self.run_check(["Questions/q1/Evidence/Basic.md", "Questions/q1/Scratchpad.md"])
        self.assertEqual((code, self.compiled, self.listing), (0, [], ""))

    def test_a_solution_without_a_challenge_fails(self):
        self.question("q1", challenge=None)
        code, out = self.run_check(["Questions/q1/Evidence/Solution.lean"])
        self.assertEqual(code, 1)
        self.assertIn("Questions/q1/Evidence/Solution.lean:1: has no `Challenge.lean` beside it", out)
        self.assertEqual(self.compiled, [])

    def test_other_lean_files_in_a_question_fail(self):
        self.question("q1")
        self.write("Questions/q1/Evidence/Extra.lean", "import PhyslibFrontier\n")
        code, out = self.run_check(["Questions/q1/Evidence/Extra.lean"])
        self.assertEqual(code, 1)
        self.assertIn("Extra.lean:1: isn't part of a question's evidence", out)

    # What the files may print

    def test_the_challenge_may_print_only_sorry_warnings_in_either_quote_style(self):
        self.question("q1")
        self.output["Challenge.lean"] = (0, "FILE:3:6: warning: declaration uses 'sorry'\n"
                                            "FILE:5:6: warning: declaration uses `sorry`\n")
        code, out = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
        self.assertEqual(code, 0, out)

    def test_anything_else_the_challenge_prints_fails(self):
        for printed in ("FILE:3:0: warning: unused variable `x`", "foo : True", "FILE:1:0: error: unknown constant"):
            with self.subTest(printed=printed):
                self.question("q1")
                self.output["Challenge.lean"] = (0, "FILE:3:6: warning: declaration uses 'sorry'\n" + printed)
                code, out = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
                self.assertEqual(code, 1)
                self.assertIn("Questions/q1/Evidence/Challenge.lean:1: does not compile cleanly", out)
                self.assertIn(printed.replace("FILE", "Questions/q1/Evidence/Challenge.lean"), out)
                self.assertNotIn("3:6: warning", out)   # only what is wrong is shown
                self.assertEqual(self.listing, "")   # not compared: its Challenge didn't compile

    def test_the_challenge_fails_on_a_non_zero_exit_even_with_no_output(self):
        self.question("q1")
        self.output["Challenge.lean"] = (1, "")
        code, _ = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
        self.assertEqual(code, 1)

    def test_the_solution_must_print_nothing_not_even_sorry(self):
        self.question("q1")
        self.output["Solution.lean"] = (0, "FILE:5:6: warning: declaration uses 'sorry'\n")
        code, out = self.run_check(["Questions/q1/Evidence/Solution.lean"])
        self.assertEqual(code, 1)
        self.assertIn("Questions/q1/Evidence/Solution.lean:1: does not compile cleanly", out)
        # Its Challenge is still compared, without the Solution.
        self.assertEqual(self.listing.split("\t")[0], "q1")
        self.assertTrue(self.listing.endswith("\t\n"))

    # The Lean checker's results

    def test_a_comparison_problem_points_at_the_declaration(self):
        self.question("q1")
        self.checker = ("AXIOMS-OK 10 0\nCOMPARE\tq1\tSolution\tfoo\tdoesn't prove the same statement as in "
                        "Challenge.lean: its statement is different\n")
        code, out = self.run_check(["Questions/q1/Evidence/Solution.lean"])
        self.assertEqual(code, 1)
        self.assertIn("Questions/q1/Evidence/Solution.lean:5: `foo` doesn't prove the same statement", out)

    def test_a_problem_with_a_whole_file(self):
        self.question("q1")
        self.checker = "AXIOMS-OK 10 0\nCOMPARE\tq1\tChallenge\t-\tstates nothing to prove\n"
        code, out = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
        self.assertEqual(code, 1)
        self.assertIn("Questions/q1/Evidence/Challenge.lean:1: This file states nothing to prove.", out)

    def test_a_question_the_checker_says_nothing_about_fails(self):
        self.question("q1")
        self.question("q2")
        self.checker = "AXIOMS-OK 10 0\nCOMPARATOR-OK\tq1\n"
        code, out = self.run_check(["Questions/q1/Evidence/Challenge.lean", "Questions/q2/Evidence/Challenge.lean"])
        self.assertEqual(code, 1)
        self.assertIn("didn't finish", out)

    def test_the_library_failing_the_kernel_fails_everything(self):
        self.question("q1")
        self.checker = "KERNEL (kernel) declaration type mismatch\n"
        code, out = self.run_check(["Questions/q1/Evidence/Challenge.lean"])
        self.assertEqual(code, 1)
        self.assertIn("doesn't pass the kernel's check", out)

    def test_library_axioms_are_still_reported(self):
        self.write("PhyslibFrontier/Optics/Mirror.lean", "")
        self.checker = "AXIOM PhyslibFrontier/Optics/Mirror.lean Mirror.bad depends on sorryAx\n"
        code, out = self.run_check(["PhyslibFrontier/Optics/Mirror.lean"])
        self.assertEqual(code, 1)
        self.assertIn("PhyslibFrontier/Optics/Mirror.lean:1: `Mirror.bad depends on sorryAx`", out)


if __name__ == "__main__":
    unittest.main()
