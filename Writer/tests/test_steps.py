"""The agent's steps as the writer shows them (agents/base.py Steps): its tool calls and what it says between
them, numbered, with the time since the attempt began, the same for every backend.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
from agents.base import Steps, Timeline, ToolBox, ToolSpec, hang  # noqa: E402


class Lines(unittest.TestCase):
    def setUp(self):
        self.now, self.lines = [0.0], []
        self.steps = Steps(self.lines.append, clock=lambda: self.now[0], width=lambda: 0)   # not a terminal

    def test_each_step_is_numbered_with_the_time_so_far(self):
        self.steps.show("read_file", {"path": "PhyslibFrontier/Optics/Mirror.lean"})
        self.now[0] = 185
        self.steps.show("CI-check", {})
        self.now[0] = 3725
        self.steps.show("review", {"title": "t", "description": "d"})
        self.assertEqual(self.lines, ["  [1 · 0:00] tool(read_file): PhyslibFrontier/Optics/Mirror.lean",
                                      "  [2 · 3:05] tool(CI-check): the reviewers' CI checks",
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


class Wrapping(unittest.TestCase):
    """A step too wide for the terminal is wrapped by the writer, its later lines under the step's text."""

    def test_a_long_step_wraps_under_its_text(self):
        lines = []
        steps = Steps(lines.append, clock=lambda: 0.0, width=lambda: 40)
        steps.say("The image distance equals the object distance, so the lemma follows.\n\nNext: the curved mirror.")
        lead = "  [1 · 0:00] agent: "
        shown = lines[0].split("\n")
        self.assertTrue(shown[0].startswith(lead))
        self.assertTrue(all(len(line) <= 40 for line in shown))
        self.assertTrue(all(line == "" or line.startswith(" " * len(lead)) for line in shown[1:]))
        self.assertEqual(" ".join(line.strip() for line in shown if line.strip())[len(lead.strip()) + 1:],
                         "The image distance equals the object distance, so the lemma follows. Next: the curved mirror.")
        self.assertIn("", shown)   # the blank line between paragraphs is kept

    def test_a_long_command_wraps_under_the_tool(self):
        lines = []
        Steps(lines.append, clock=lambda: 0.0, width=lambda: 50).show(
            "run", {"command": "lake build PhyslibFrontier.Optics.Mirror PhyslibFrontier.Optics.Lens"})
        lead = "  [1 · 0:00] "
        shown = lines[0].split("\n")
        self.assertGreater(len(shown), 1)
        self.assertTrue(shown[0].startswith(lead + "tool(run): lake build"))
        self.assertTrue(all(len(line) <= 50 and line.startswith(" " * len(lead)) for line in shown[1:]))

    def test_a_long_word_is_cut_rather_than_run_past_the_edge(self):
        shown = hang("  [1 · 0:00] ", ["tool(read_file): " + "A/" * 40 + "B.lean"], 40).split("\n")
        self.assertTrue(all(len(line) <= 40 for line in shown))
        self.assertEqual("".join(line.strip() for line in shown).replace(" ", ""),
                         "[1·0:00]tool(read_file):" + "A/" * 40 + "B.lean")

    def test_no_wrapping_outside_a_terminal_or_when_it_is_very_narrow(self):
        text = ["word " * 30]
        self.assertEqual(hang("  [1 · 0:00] ", text, 0), "  [1 · 0:00] " + text[0])
        self.assertEqual(hang("  [1 · 0:00] ", text, 25), "  [1 · 0:00] " + text[0])
        self.assertEqual(hang("  [1 · 0:00] agent: ", [""], 80), "  [1 · 0:00] agent:")


class OneTimeline(unittest.TestCase):
    """The writer's own messages and its agent's steps are one numbered sequence, on one clock; the reviewer's
    are numbered apart, in brackets of their own."""

    def setUp(self):
        self.now, self.lines = [0.0], []
        self.timeline = Timeline("writer", write=self.lines.append, clock=lambda: self.now[0], width=lambda: 0)

    def test_the_writer_and_its_agent_share_the_numbers(self):
        self.timeline.show("\nClaimed question `mirror`: change 12.")
        steps = Steps(self.timeline)
        self.now[0] = 65
        steps.show("read_file", {"path": "A.lean"})
        self.timeline.show("Asked for more time on question `mirror`, on change 12: 1 of 3.")
        steps.say("Done.")
        self.assertEqual(self.lines, ["  [1 · 0:00] writer: Claimed question `mirror`: change 12.",
                                      "  [2 · 1:05] tool(read_file): A.lean",
                                      "  [3 · 1:05] writer: Asked for more time on question `mirror`, on change 12: 1 of 3.",
                                      "  [4 · 1:05] agent: Done."])
        self.assertEqual(steps.summary(), "2 steps in 1:05, 1 of them tool call")   # the agent's own

    def test_a_message_starting_with_spaces_is_a_detail_of_the_step_before(self):
        Steps(self.timeline).show("CI-check", {})
        self.timeline.show("    CI 1/2 (0:01): build")
        self.timeline.show("Running the reviewers' CI checks on the change.")
        self.timeline.show("    CI 1/2 (0:00): build\n      more")
        self.assertEqual(self.lines, ["  [1 · 0:00] tool(CI-check): the reviewers' CI checks",
                                      " " * len("  [1 · 0:00] ") + "CI 1/2 (0:01): build",
                                      "  [2 · 0:00] writer: Running the reviewers' CI checks on the change.",
                                      "                     CI 1/2 (0:00): build\n                       more"])

    def test_blank_messages_are_left_out_and_a_round_numbers_from_1_again(self):
        self.timeline.show("One.")
        self.timeline.show("")
        self.timeline.show("\n")
        self.now[0] = 30
        self.timeline.restart()
        self.timeline.show("Two.")
        self.assertEqual(self.lines, ["  [1 · 0:00] writer: One.", "  [1 · 0:00] writer: Two."])

    def test_the_reviewer_has_brackets_of_its_own(self):
        lines = []
        Timeline("reviewer", "⟨⟩", write=lines.append, clock=lambda: 0.0, width=lambda: 0).show("Reviewing change 219.")
        self.assertEqual(lines, ["  ⟨1 · 0:00⟩ reviewer: Reviewing change 219."])


class EveryBackend(unittest.TestCase):
    def test_the_tool_box_shows_each_call_as_a_step(self):
        lines = []
        steps = Steps(lines.append, clock=lambda: 0.0, width=lambda: 0)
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
        starts = [call for call in told if len(call) == 3]
        ends = [call for call in told if len(call) == 4]
        self.assertEqual([name for name, _, _ in starts], names)        # every one, in the order they ran
        self.assertIn("build", names)
        self.assertEqual([number for _, number, _ in starts], list(range(1, len(names) + 1)))
        self.assertEqual({total for _, _, total in starts}, {len(names)})
        # and as each ends, with its result, right after its start
        self.assertEqual([(name, number) for name, number, _, _ in ends], [(name, number) for name, number, _ in starts])
        self.assertEqual(told[1][:3], told[0])
        self.assertTrue(all(result.passed for *_, result in ends))


class ReviewBeforeCI(unittest.TestCase):
    """The agent reviews first, once the change builds, and runs the full CI after (agent.py, main.doesnt_build)."""

    def test_the_instructions_say_review_then_ci(self):
        source = (Path(__file__).resolve().parents[1] / "prompts" / "agent.md").read_text()
        self.assertLess(source.index("Once it builds, call `review`"), source.index("Only then run `CI-check`"))
        for prompt in (Path(__file__).resolve().parents[1] / "prompts" / "tasks").glob("*.md"):
            text = prompt.read_text()
            if "`CI-check`" in text and "`review`" in text:
                self.assertLess(text.index("`review`"), text.index("`CI-check`"), prompt)

    def test_review_is_refused_while_it_doesnt_build_without_using_one_up(self):
        try:
            import main
            import sandbox
        except ImportError:
            self.skipTest("needs the writer's packages")
        from unittest import mock
        box = mock.Mock()
        box.run.return_value = sandbox.Result(1, "✔ [10/12] Built A\nerror: B.lean:3:4: unknown identifier 'x'\n"
                                                 "  in the proof of b\n✖ [11/12] Building B\n")
        with mock.patch.object(main, "log"):
            said = main.doesnt_build(box)
        box.run.assert_called_once_with("lake build")
        self.assertTrue(said.startswith("Not reviewed, since the change doesn't build (this didn't count"))
        self.assertIn("error: B.lean:3:4: unknown identifier 'x'\n  in the proof of b", said)
        self.assertNotIn("Built A", said)
        box.run.return_value = sandbox.Result(0, "Build completed successfully.")
        self.assertIsNone(main.doesnt_build(box))

    def test_a_long_build_log_is_cut_to_its_errors(self):
        try:
            import main
        except ImportError:
            self.skipTest("needs the writer's packages")
        log = "\n".join([f"✔ built {n}" for n in range(500)] + [f"error: E{n}" for n in range(100)])
        shown = main.build_errors(log)
        self.assertNotIn("built", shown)
        self.assertIn("error: E0", shown)
        self.assertIn("more lines", shown)


class CIProgress(unittest.TestCase):
    """What the writer prints as CI runs (main.CIProgress): each script's result and time as it ends, and a line a
    minute while one runs long."""

    def setUp(self):
        try:
            import main
            import sandbox
        except ImportError:
            self.skipTest("needs the writer's packages")
        self.now, self.lines = [0.0], []
        self.progress = main.CIProgress(self.lines.append, clock=lambda: self.now[0], tick=0)
        self.Result = sandbox.Result

    def test_each_says_whether_it_passed_and_how_long_it_took(self):
        self.progress("05-static-security", 1, 3)
        self.now[0] = 1
        self.progress("05-static-security", 1, 3, self.Result(0, ""))
        self.progress("build", 2, 3)
        self.now[0] = 66
        self.progress("build", 2, 3, self.Result(0, ""))
        self.progress("20-style", 3, 3)
        self.now[0] = 68
        self.progress("20-style", 3, 3, self.Result(1, "bad"))
        self.assertEqual(self.lines, ["    CI 1/3 05-static-security: passed in 0:01",
                                      "    CI 2/3 build: passed in 1:05",
                                      "    CI 3/3 20-style: FAILED (exit code 1) in 0:02"])

    def test_a_long_one_says_it_is_still_running_once_a_minute(self):
        self.progress("80-question-evidence", 12, 13)
        for second in (30, 59, 60, 61, 119, 120, 150):
            self.now[0] = second
            self.progress.tick()
        self.now[0] = 151
        self.progress("80-question-evidence", 12, 13, self.Result(0, ""))
        self.progress.tick()   # nothing running: nothing to say
        self.assertEqual(self.lines, ["    CI 12/13 80-question-evidence: still running (1:00)",
                                      "    CI 12/13 80-question-evidence: still running (2:00)",
                                      "    CI 12/13 80-question-evidence: passed in 2:31"])


class OnlyWhatFailed(unittest.TestCase):
    """While the agent fixes things, `CI-check` runs again only the CI scripts that failed in the last full run, with
    the static security checks and the build; `CI-check(full=true)`, and the writer's own last run, run everything."""

    def test_the_sandbox_runs_the_security_checks_the_build_and_just_those(self):
        from unittest import mock
        import sandbox
        box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        box.cfg = {"command_timeout_minutes": 1}
        with mock.patch.object(box, "_ensure_dependencies", return_value=None), \
                mock.patch.object(box, "fill_ci_input"), mock.patch.object(box, "_work_mounts", return_value=[]), \
                mock.patch.object(box, "_run", return_value=sandbox.Result(0, "")):
            every = [name for name, _ in box.run_ci(["lake", "build"], Path("."))]
            some = [name for name, _ in box.run_ci(["lake", "build"], Path("."), only={"20-style"})]
        security = [name for name in every if name.startswith("0")]
        self.assertTrue(security and "60-lean-linters" in every)
        self.assertEqual(some, [*security, "build", "20-style"])

    def test_which_scripts_a_check_runs(self):
        try:
            import main
            import sandbox
        except ImportError:
            self.skipTest("needs the writer's packages")
        ok, bad = sandbox.Result(0, ""), sandbox.Result(1, "no")
        full_run = [("05-static-security", ok), ("build", ok), ("20-style", bad), ("60-lean-linters", ok),
                    ("80-question-evidence", bad)]
        failing = main.failing_after_build(full_run)
        self.assertEqual(failing, {"20-style", "80-question-evidence"})
        # When the build or a security check fails, nothing after it ran: the next run is a full one.
        self.assertEqual(main.failing_after_build([("05-static-security", ok), ("build", bad)]), set())
        self.assertEqual(main.failing_after_build([("05-static-security", bad)]), set())


class InOrder(unittest.TestCase):
    """main.ci_in_order: what one `CI-check` runs, in order. After a full run that found failures, those first;
    even with full=true, the rest only once they pass, so nothing slow runs while what failed still fails."""

    SCRIPTS = {"10-copyright", "20-style", "60-lean-linters", "80-question-evidence"}

    def setUp(self):
        try:
            import main
            import sandbox
        except ImportError:
            self.skipTest("needs the writer's packages")
        self.main, self.ok, self.bad = main, sandbox.Result(0, ""), sandbox.Result(1, "no")
        self.runs, self.still_failing = [], set()

    def ci(self, only):
        self.runs.append(only)
        names = sorted(self.SCRIPTS if only is None else only)
        return [("05-static-security", self.ok), ("build", self.ok),
                *((name, self.bad if name in self.still_failing else self.ok) for name in names)]

    def test_with_nothing_failing_it_runs_everything(self):
        results, how = self.main.ci_in_order(self.ci, set(), True, self.SCRIPTS)
        self.assertEqual((self.runs, how), ([None], "all"))
        self.assertEqual(len(results), 2 + len(self.SCRIPTS))

    def test_while_fixing_only_what_failed(self):
        _, how = self.main.ci_in_order(self.ci, {"20-style"}, False, self.SCRIPTS)
        self.assertEqual((self.runs, how), ([{"20-style"}], "failing"))

    def test_a_full_run_stops_if_what_failed_still_fails(self):
        self.still_failing = {"20-style"}
        results, how = self.main.ci_in_order(self.ci, {"20-style"}, True, self.SCRIPTS)
        self.assertEqual((self.runs, how), ([{"20-style"}], "failing"))   # the slow scripts never ran
        self.assertFalse(dict(results)["20-style"].passed)

    def test_once_what_failed_passes_a_full_run_runs_the_rest_but_not_it_again(self):
        results, how = self.main.ci_in_order(self.ci, {"20-style"}, True, self.SCRIPTS)
        self.assertEqual(self.runs, [{"20-style"}, self.SCRIPTS - {"20-style"}])
        self.assertEqual(how, "all")
        self.assertEqual(sorted(name for name, _ in results if name in self.SCRIPTS), sorted(self.SCRIPTS))
        self.assertTrue(all(result.passed for _, result in results))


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
