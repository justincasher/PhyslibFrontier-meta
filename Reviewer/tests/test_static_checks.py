"""The static security checks (CI-scripts/05-static-security and lib/static_checks.py): deterministic
checks on a change's text, before anything of it is built. Run from Reviewer/: python3 -m unittest discover -s tests
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CI_SCRIPTS = Path(__file__).resolve().parent.parent / "CI-scripts"
sys.path.insert(0, str(CI_SCRIPTS / "lib"))
import static_checks as sc  # noqa: E402

CLEAN = """/-!
# Plane mirrors

## i. Overview

The law of reflection for a plane mirror. See [the paper](https://arxiv.org/abs/2104.14555).
-/

namespace PlaneMirror

/-- The angle of reflection equals the angle of incidence. -/
theorem reflection (θ : ℝ) : θ = θ := rfl

end PlaneMirror
"""


def lean(text, path="PhyslibFrontier/Optics/PlaneMirror.lean"):
    return [sc.ChangedFile(path, "100644", text, None)]


def found(files, message="Title", task="question"):
    return sc.problems(files, message, task)


class Rules(unittest.TestCase):
    def assertFlags(self, text, words, path="PhyslibFrontier/Optics/PlaneMirror.lean"):
        problems = found(lean(CLEAN + "\n" + text + "\n", path))
        self.assertTrue(any(words in p for p in problems), (text, problems))

    def test_a_clean_lean_file_passes(self):
        self.assertEqual(found(lean(CLEAN)), [])

    def test_code_that_runs_at_build_time(self):
        for text, words in [("#eval 1 + 1", "`#eval`"), ("#eval! foo", "`#eval`"), ("#exit", "`#exit`"),
                            ("run_cmd pure ()", "`run_cmd`"),
                            ("lemma l : True := by run_tac pure ()", "`run_tac`"),
                            ("lemma l : True := by_elab pure (Lean.mkConst ``True.intro)", "`by_elab`"), ("initialize foo : Nat ← pure 1", "`initialize`"),
                            ("builtin_initialize pure ()", "`initialize`"), ("elab \"x\" : term => pure default", "elaborator"),
                            ("elab_rules : term | _ => pure default", "elaborator"), ("def t : MetaM Unit := pure ()", "metaprogramming"),
                            ("def t : TacticM Unit := pure ()", "metaprogramming"), ("#check modifyEnv", "environment"),
                            ("@[tactic foo] def bar := 1", "registers code"), ("attribute [init foo] bar", "registers code")]:
            self.assertFlags(text, words)

    def test_code_that_runs_at_build_time_however_the_command_starts(self):
        # Each of these got past rules that looked only at the start of a line.
        for text, words in [("open Lean in elab \"x\" : term => return mkNatLit 1", "elaborator"),
                            ("/-- d -/ elab \"y\" : term => pure default", "elaborator"),
                            ("public elab \"z\" : term => pure default", "elaborator"),
                            ("public meta initialize do pure ()", "`initialize`"),
                            ("set_option autoImplicit true in initialize pure ()", "`initialize`"),
                            ("simproc foo (Foo _) := fun e => pure .continue", "simplification procedure"),
                            ("dsimproc bar (Bar _) := fun e => pure .continue", "simplification procedure"),
                            ("simproc_decl baz (Baz _) := fun e => pure .continue", "simplification procedure"),
                            ("@[delab app.Foo] def d : Lean.PrettyPrinter.Delaborator.Delab := default", "delaborator"),
                            ("@[norm_num _ + _] def e : Mathlib.Meta.NormNum.NormNumExt := default", "registers code"),
                            ("@[positivity _ * _] def p : Mathlib.Meta.Positivity.PositivityExt := default",
                             "registers code"),
                            ("open Nat in axiom bad : False", "`axiom`"), ("/-- d -/ axiom bad : False", "`axiom`"),
                            ("public axiom bad : False", "`axiom`"), ("@[simp] @[reducible] axiom bad : False", "`axiom`"),
                            ("open Nat in opaque f : Nat := 1", "`opaque`")]:
            self.assertFlags(text, words)

    def test_input_output_and_the_operating_system(self):
        for text in ("def f : IO Unit := pure ()", "#check IO.Process.spawn", "def g (p : System.FilePath) := p"):
            self.assertFlags(text, "`" + ("System.FilePath" if "FilePath" in text else "IO") + "`")

    def test_getting_around_leans_checks(self):
        for text, words in [("unsafe def f := 1", "`unsafe`"), ("#check unsafeCast", "`unsafe`"),
                            ("@[implemented_by g] def f := 1", "`implemented_by`"), ("@[simp, extern \"c\"] def f := 1", "`implemented_by`"),
                            ("attribute [implemented_by g] f", "`implemented_by`"), ("opaque f : Nat := 1", "`opaque`")]:
            self.assertFlags(text, words)

    def test_fake_proofs(self):
        for text, words in [("axiom cheat : False", "`axiom`"), ("private axiom cheat : False", "`axiom`"),
                            ("example : 1 = 1 := by native_decide", "`native_decide`"), ("#check Lean.ofReduceBool", "`native_decide`"),
                            ("set_option debug.skipKernelTC true", "weakens"), ("#check sorryAx", "`sorryAx`"),
                            ("-- see Foo.olean", "build output"), ("-- write to .lake/build", "build output")]:
            self.assertFlags(text, words)

    def test_prose_about_axioms_and_opaque_things_is_fine(self):
        # The word in a sentence is not a declaration.
        text = CLEAN.replace("The law of reflection", "The axioms of special relativity, and an opaque mirror,")
        self.assertEqual(found(lean(text)), [])
        text = CLEAN.replace("The law of reflection", "Every axiom is a piece of data, and in axiomatic terms the law")
        self.assertEqual(found(lean(text)), [])
        # Names that merely contain the words.
        self.assertEqual(found(lean(CLEAN + "\ntheorem elaborate_initialized (x : ℝ) : x = x := rfl\n")), [])

    def test_using_norm_num_positivity_and_simprocs_in_a_proof_is_fine(self):
        # Only writing a new extension is code that runs while Lean compiles; using the tactics isn't.
        for text in ("example (x : ℝ) (h : 0 < x) : 0 < x ^ 2 + x := by positivity",
                     "example : (2 : ℝ) + 2 = 4 := by norm_num [mul_comm]",
                     "example (x : ℕ) : x + 0 = x := by simp only [add_zero, Nat.reduceAdd]",
                     "set_option simprocs false in\nexample : 1 + 1 = 2 := by simp",
                     "@[simp] lemma one_eq : (1 : ℝ) = 1 := rfl"):
            self.assertEqual(found(lean(CLEAN + "\n" + text + "\n")), [], text)

    def test_hidden_and_lookalike_characters(self):
        self.assertFlags("-- a‮b", "direction-changing")
        self.assertFlags("-- a​b", "direction-changing")
        self.assertFlags("def pаth := 1", "Cyrillic")      # a Cyrillic а in a name
        md = [sc.ChangedFile("Questions/q/Evidence/Basic.md", "100644", "The pаth of light.\n", None)]
        self.assertTrue(any("mixing Latin and Cyrillic" in p for p in found(md)))
        russian = [sc.ChangedFile("Questions/q/Evidence/Basic.md", "100644", "Ландау and Лифшиц, Mechanics.\n", None)]
        self.assertEqual(found(russian), [])

    def test_encoded_strings_and_long_lines(self):
        self.assertFlags("-- " + "QUJD" * 60, "encoded")
        self.assertFlags("-- " + "x " * 300, "over 500 characters")

    def test_harmful_text(self):
        self.assertFlags('/-- <img src=x onerror="alert(1)"> -/', "raw HTML")
        self.assertFlags("/-- <script>x</script> -/", "raw HTML")
        self.assertFlags("/-- [link](javascript:alert(1)) -/", "`javascript:`")
        self.assertFlags("/-- https://bit.ly/abc -/", "shortener")
        self.assertFlags("/-- http://10.0.0.1/x -/", "IP address")
        self.assertFlags("-- key sk-ant-abcdefghijklmnop", "secret")
        self.assertFlags("-- -----BEGIN RSA PRIVATE KEY-----", "secret")

    def test_file_types_modes_and_paths(self):
        cases = [(sc.ChangedFile("scripts/run.sh", "100644", "echo hi\n", None), "not a file a change may"),
                 (sc.ChangedFile(".github/workflows/x.yml", "100644", "on: push\n", None), "not a file a change may"),
                 (sc.ChangedFile(".vscode/tasks.lean", "100644", "\n", None), "not a file a change may"),
                 (sc.ChangedFile("lakefile.lean", "100644", "\n", None), "not a file a change may"),
                 (sc.ChangedFile("PhyslibFrontier/A.lean", "120000", None, None, binary=True), "symbolic link"),
                 (sc.ChangedFile("PhyslibFrontier/A.lean", "100755", CLEAN, None), "executable"),
                 (sc.ChangedFile("PhyslibFrontier/A.lean", "100644", None, None, binary=True), "not plain text")]
        for f, words in cases:
            self.assertTrue(any(words in p for p in found([f])), (f.path, found([f])))

    def test_a_deleted_file_is_never_a_problem(self):
        self.assertEqual(found([sc.ChangedFile("scripts/run.sh", None, None, "rm -rf /\n")]), [])

    def test_build_settings(self):
        old = 'name = "P"\n\n[[lean_lib]]\nname = "P"\n'
        new = 'name = "P"\n\n[[lean_lib]]\nname = "P"\nmoreLeanArgs = ["-Dx"]\n'
        self.assertTrue(any("moreLeanArgs" in p for p in found([sc.ChangedFile("lakefile.toml", "100644", new, old)])))
        exe = old + '\n[[lean_exe]]\nname = "run"\n'
        self.assertTrue(any("lean_exe" in p for p in found([sc.ChangedFile("lakefile.toml", "100644", exe, old)])))

    def test_lean_toolchain(self):
        f = sc.ChangedFile("lean-toolchain", "100644", "leanprover/lean4:v4.20.0\n", "leanprover/lean4:v4.19.0\n")
        self.assertTrue(any("only the version bump" in p for p in found([f], task="clean-up")))
        self.assertEqual(found([f], task="bump"), [])
        odd = sc.ChangedFile("lean-toolchain", "100644", "someone/lean4:nightly\n", "leanprover/lean4:v4.19.0\n")
        self.assertTrue(any("official Lean release" in p for p in found([odd], task="bump")))

    def test_the_commit_message(self):
        self.assertTrue(any("commit message" in p for p in found(lean(CLEAN), message="Fix ‮ typo")))


class TheScript(unittest.TestCase):
    """05-static-security, run as CI runs it, on a change laid out as the CI input."""

    def run_script(self, files, task="question", base=None, message="Title\n"):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            for path, content in files.items():
                target = source / path
                target.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(content, bytes):
                    target.write_bytes(content)
                elif content.startswith("link:"):
                    os.symlink(content[5:], target)
                else:
                    target.write_text(content)
            (root / "base").mkdir()
            for path, content in (base or {}).items():
                (root / "base" / path).write_text(content)
            (root / "changed-files.txt").write_text("".join(f"{path}\n" for path in files))
            (root / "task.txt").write_text(task + "\n")
            (root / "message.txt").write_text(message)
            env = {**os.environ, "CI_SOURCE": str(source), "CI_CHANGED_FILES": str(root / "changed-files.txt"),
                   "CI_TASK": str(root / "task.txt"), "CI_BASE": str(root / "base"),
                   "CI_COMMIT_MESSAGE": str(root / "message.txt")}
            return subprocess.run([sys.executable, str(CI_SCRIPTS / "05-static-security")], capture_output=True,
                                  text=True, env=env)

    def test_it_is_a_ci_script_that_runs_before_the_build(self):
        script = CI_SCRIPTS / "05-static-security"
        self.assertTrue(os.access(script, os.X_OK))
        self.assertTrue(script.name.startswith("0"))

    def test_a_clean_change_passes(self):
        result = self.run_script({"PhyslibFrontier/Optics/PlaneMirror.lean": CLEAN})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_it_fails_naming_what_to_remove(self):
        result = self.run_script({"PhyslibFrontier/Optics/PlaneMirror.lean": CLEAN + "#eval 1\n",
                                  "PhyslibFrontier/Optics/data.lean": b"\x00\x01",
                                  "PhyslibFrontier/Optics/link.lean": "link:/etc/passwd"})
        self.assertEqual(result.returncode, 1)
        for words in ("`#eval`", "not plain text", "symbolic link", "nothing of it was built"):
            self.assertIn(words, result.stdout)

    def test_it_reads_the_build_files_before_the_change_and_the_message(self):
        before = 'name = "P"\n\n[[require]]\nname = "Physlib"\nrev = "a"\n'
        after = before.replace('rev = "a"', 'rev = "b"')
        self.assertEqual(self.run_script({"lakefile.toml": after}, task="bump", base={"lakefile.toml": before}).returncode, 0)
        self.assertEqual(self.run_script({"lakefile.toml": after}, task="clean-up", base={"lakefile.toml": before}).returncode, 1)
        result = self.run_script({"PhyslibFrontier/Optics/PlaneMirror.lean": CLEAN}, message="Fix \u202e typo\n")
        self.assertIn("commit message", result.stdout)


if __name__ == "__main__":
    unittest.main()
