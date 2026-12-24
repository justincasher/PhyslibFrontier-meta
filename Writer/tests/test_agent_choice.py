"""Which agent the writer runs on when none is named (agents/choice.py, main.choose_agent): Claude Code, then
Codex, then a stored Anthropic API key; with none ready, a message saying what was tried and how to run each.
The physlib-frontier launcher says the same before the first setup.

Run from Writer/: python3 -m unittest discover -s tests
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
sys.path.insert(0, str(WRITER))

from agents import choice, claude_code  # noqa: E402
from agents import codex as codex_cli  # noqa: E402

with mock.patch.dict(sys.modules, {"fcntl": mock.Mock()} if os.name == "nt" else {}):
    import main  # noqa: E402

CFG = {"agent": {"backend": "auto"}}


class Auto(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.secrets = Path(folder.name)
        self.said = []
        for patcher in (mock.patch.object(main, "SECRETS", self.secrets),
                        mock.patch.object(main, "log", self.said.append)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def agents(self, claude=None, codex=None, key=False):
        """Claude Code's sign-in status (None: not installed), Codex's problem ("missing": not installed)."""
        if key:
            (self.secrets / "anthropic-api-key").write_text("k")
        which = lambda name: None if name == "codex" and codex == "missing" else f"/bin/{name}"  # noqa: E731
        return (mock.patch.object(claude_code, "login_status", return_value=claude),
                mock.patch.object(main.shutil, "which", side_effect=which),
                mock.patch.object(codex_cli, "problem", return_value=None if codex == "missing" else codex))

    def choose(self, *patches, reviewing=None):
        with patches[0], patches[1], patches[2]:
            return main.choose_agent(None, CFG, reviewing=reviewing)

    def test_claude_code_first(self):
        self.assertEqual(self.choose(*self.agents(claude={"loggedIn": True}, key=True)), "claude")
        self.assertEqual(self.said, [])   # the usual choice goes without saying

    def test_without_claude_code_codex_and_it_says_so(self):
        self.assertEqual(self.choose(*self.agents(claude=None, key=True)), "codex")
        self.assertEqual(self.said, ["Claude Code isn't ready (it isn't installed), so this uses Codex, on your "
                                     "ChatGPT subscription."])

    def test_then_the_api_key(self):
        self.assertEqual(self.choose(*self.agents(claude={"loggedIn": False}, codex="missing", key=True)), "api")
        self.assertEqual(self.said, ["Claude Code isn't ready (it's installed but not signed in) and Codex isn't "
                                     "ready (it isn't installed), so this uses your Anthropic API key."])

    def test_with_none_it_says_what_it_tried_and_how_to_run_each(self):
        with self.assertRaises(SystemExit) as stop:
            self.choose(*self.agents(claude=None, codex="Run `codex login` and sign in with ChatGPT."))
        message = str(stop.exception)
        for line in ("Claude Code, on your Claude subscription: it isn't installed.",
                     "Codex, on your ChatGPT subscription: Run `codex login` and sign in with ChatGPT.",
                     "your Anthropic API key: none is stored.", "claude auth login", "codex login",
                     "work --agent api", "work --agent ollama --model qwen3.5:9b", "work --agent openai --model",
                     "work --agent opencode --model"):
            self.assertIn(line, message)

    def test_reviewing_tries_the_same_three(self):
        self.assertEqual(self.choose(*self.agents(claude=None), reviewing="review"), "codex")
        with self.assertRaises(SystemExit) as stop:
            self.choose(*self.agents(claude=None, codex="missing"), reviewing="write-review")
        self.assertIn("the reviewer servers' own models", str(stop.exception))
        self.assertIn("write-review --agent api", str(stop.exception))
        self.assertEqual(self.choose(*self.agents(claude=None, codex="missing", key=True), reviewing="review"), "api")

    def test_a_named_agent_is_used_as_named(self):
        with mock.patch.object(codex_cli, "problem", return_value=None), \
                mock.patch.object(claude_code, "login_status") as login:
            self.assertEqual(main.choose_agent("codex", CFG), "codex")
            login.assert_not_called()


class Commands(unittest.TestCase):
    def test_the_commands_suit_how_the_writer_was_started(self):
        found = {"claude": "it isn't installed", "codex": "it isn't installed", "api": "none is stored"}
        launched = choice.none_ready(found, launcher=True)
        self.assertIn("physlib-frontier work --agent api   (it asks for the key the first time)", launched)
        self.assertNotIn("./Writer/", launched)
        clone = choice.none_ready(found, launcher=False)
        self.assertIn("./Writer/setup --api, then: ./Writer/write work --agent api", clone)
        self.assertNotIn("physlib-frontier", clone)

    def test_the_quick_checks_stop_at_the_first_ready(self):
        with mock.patch.object(choice, "claude_problem", return_value="it isn't installed"), \
                mock.patch.object(choice, "codex_problem", return_value=None):
            self.assertEqual(choice.problems(Path("/nonexistent")), {"claude": "it isn't installed", "codex": None})
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(choice.problems(Path("/nonexistent")),
                             {"claude": "it isn't installed", "codex": "it isn't installed", "api": "none is stored"})


class Launcher(unittest.TestCase):
    """Before the first setup, physlib-frontier says there's no agent instead of setting up first."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clone = Path(folder.name)
        (clone / "Writer" / "writer" / "agents").mkdir(parents=True)
        shutil.copy(WRITER / "writer.toml", clone / "Writer" / "writer.toml")
        shutil.copy(WRITER / "writer" / "agents" / "choice.py", clone / "Writer" / "writer" / "agents" / "choice.py")
        spec = importlib.util.spec_from_file_location("launcher_under_test", WRITER / "physlib_frontier" / "cli.py")
        self.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.cli)
        self.cli.CLONE = clone

    def test_no_agent_ready_is_said_before_setup(self):
        with mock.patch("shutil.which", return_value=None):
            message = self.cli.no_agent_ready("work", ["work", "--loop"])
            self.assertIn("No agent to write with", message)
            self.assertIn("physlib-frontier work --agent api", message)
            self.assertIn("Nothing to review with", self.cli.no_agent_ready("write-review", ["write-review"]))
            # Nothing to check: a named agent (the writer checks it), or a command that runs none.
            self.assertIsNone(self.cli.no_agent_ready("work", ["work", "--agent", "ollama"]))
            self.assertIsNone(self.cli.no_agent_ready("work", ["work", "--agent=api"]))
            self.assertIsNone(self.cli.no_agent_ready("questions", ["questions"]))

    def test_nothing_is_said_when_one_is_ready(self):
        with mock.patch("shutil.which", return_value=None):
            (self.cli.CLONE / "Writer" / "secrets").mkdir()
            (self.cli.CLONE / "Writer" / "secrets" / "anthropic-api-key").write_text("k")
            self.assertIsNone(self.cli.no_agent_ready("work", ["work"]))


if __name__ == "__main__":
    unittest.main()
