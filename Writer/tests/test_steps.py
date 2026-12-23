"""The agent's steps as the writer shows them (agents/base.py Steps): its tool calls and what it says between
them, numbered, with the time since the attempt began, the same for every backend.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
from agents.base import Steps, ToolBox, ToolSpec  # noqa: E402


class Lines(unittest.TestCase):
    def setUp(self):
        self.now, self.lines = [0.0], []
        self.steps = Steps(self.lines.append, clock=lambda: self.now[0])

    def test_each_step_is_numbered_with_the_time_so_far(self):
        self.steps.show("read_file", {"path": "PhyslibFrontier/Optics/Mirror.lean"})
        self.now[0] = 185
        self.steps.show("check", {})
        self.now[0] = 3725
        self.steps.show("review", {"title": "t", "description": "d"})
        self.assertEqual(self.lines, ["  [1 · 0:00] tool(read_file): PhyslibFrontier/Optics/Mirror.lean",
                                      "  [2 · 3:05] tool(check): the reviewers' CI checks",
                                      "  [3 · 1:02:05] tool(review): the reviewers' AI checks, on the change so far"])
        self.assertEqual(self.steps.summary(), "3 steps in 1:02:05, 3 of them tool calls")

    def test_what_the_agent_says_is_a_numbered_step_too(self):
        self.steps.show("read_file", {"path": "A.lean"})
        self.now[0] = 47
        self.steps.say("I'm going to prove Poynting's theorem.\n\nFirst, the derivative API.\n")
        self.steps.show("run", {"command": "lake build"})
        lead = "  [2 · 0:47] agent: "
        self.assertEqual(self.lines, ["  [1 · 0:00] tool(read_file): A.lean",
                                      lead + "I'm going to prove Poynting's theorem.\n\n"
                                      + " " * len(lead) + "First, the derivative API.",
                                      "  [3 · 0:47] tool(run): lake build"])
        self.assertEqual(self.steps.summary(), "3 steps in 0:47, 2 of them tool calls")

    def test_a_command_is_one_line_and_not_too_long(self):
        self.steps.show("run", {"command": "cd /work &&\n  lake build"})
        self.steps.show("run", {"command": "x" * 500})
        self.assertEqual(self.lines[0], "  [1 · 0:00] tool(run): cd /work && ⏎ lake build")
        self.assertLessEqual(len(self.lines[1].split("tool(run): ", 1)[1]), Steps.COMMAND)
        self.assertTrue(self.lines[1].endswith("…"))

    def test_submitting_shows_the_title(self):
        self.steps.show("submit", {"title": "Plane mirrors: the image distance"})
        self.assertEqual(self.lines, ["  [1 · 0:00] tool(submit): Plane mirrors: the image distance"])
        self.steps.show("list_files", {})
        self.assertEqual(self.lines[-1], "  [2 · 0:00] tool(list_files)")   # nothing it works on: just the tool


class EveryBackend(unittest.TestCase):
    def test_the_tool_box_shows_each_call_as_a_step(self):
        lines = []
        steps = Steps(lines.append, clock=lambda: 0.0)
        box = ToolBox([ToolSpec("run", "Run.", {"type": "object"}, lambda arguments: "Exit code 0."),
                       ToolSpec("read_file", "Read.", {"type": "object"}, lambda arguments: "text")],
                      lines.append, 50, steps)
        box.call("read_file", {"path": "A.lean"})
        box.call("run", {"command": "lake build"})
        self.assertEqual(lines, ["  [1 · 0:00] tool(read_file): A.lean", "  [2 · 0:00] tool(run): lake build"])
        self.assertEqual(steps.count, 2)


class CI(unittest.TestCase):
    def test_each_ci_script_says_when_it_starts(self):
        # Some take minutes and print nothing until they end: the writer says which is running.
        from unittest import mock
        import sandbox
        box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        box.cfg = {"command_timeout_minutes": 1}
        told = []
        with mock.patch.object(box, "_ensure_dependencies", return_value=None), \
                mock.patch.object(box, "fill_ci_input"), mock.patch.object(box, "_work_mounts", return_value=[]), \
                mock.patch.object(box, "_run", return_value=sandbox.Result(0, "")):
            results = box.run_ci(["lake", "build"], Path("."), lambda *call: told.append(call))
        names = [name for name, _ in results]
        self.assertEqual([name for name, _, _ in told], names)        # every one, in the order they ran
        self.assertIn("build", names)
        self.assertEqual([number for _, number, _ in told], list(range(1, len(names) + 1)))
        self.assertEqual({total for _, _, total in told}, {len(names)})


class Fingerprint(unittest.TestCase):
    """A CI run is repeated only when something it checks changed (main.ci_fingerprint)."""

    def test_the_same_files_scripts_and_settings_give_the_same_fingerprint(self):
        import tempfile
        try:
            import main
        except ImportError:
            self.skipTest("needs the writer's packages")
        ci_input, scripts = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (ci_input / "source" / "PhyslibFrontier").mkdir(parents=True)
        (ci_input / "source" / "PhyslibFrontier" / "A.lean").write_text("lemma a : True := trivial\n")
        (ci_input / "changed-files.txt").write_text("PhyslibFrontier/A.lean\n")
        (scripts / "10-copyright").write_text("#!/bin/sh\n")
        first = main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"])
        self.assertEqual(first, main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"]))
        (scripts / "__pycache__").mkdir()
        (scripts / "__pycache__" / "x.pyc").write_bytes(b"compiled")      # Python's own cache isn't a CI script
        self.assertEqual(first, main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"]))
        for change in (lambda: (ci_input / "source" / "PhyslibFrontier" / "A.lean").write_text("lemma a : True := by trivial\n"),
                       lambda: (ci_input / "source" / "PhyslibFrontier" / "B.lean").write_text(""),
                       lambda: (ci_input / "changed-files.txt").write_text("PhyslibFrontier/A.lean\nPhyslibFrontier/B.lean\n"),
                       lambda: (scripts / "10-copyright").write_text("#!/bin/sh\nexit 1\n")):
            before = main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"])
            change()
            self.assertNotEqual(before, main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"]))
        now = main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build"])
        self.assertNotEqual(now, main.ci_fingerprint(ci_input, scripts, "deps-2", ["lake", "build"]))   # other versions
        self.assertNotEqual(now, main.ci_fingerprint(ci_input, scripts, "deps-1", ["lake", "build", "--iofail"]))


if __name__ == "__main__":
    unittest.main()
