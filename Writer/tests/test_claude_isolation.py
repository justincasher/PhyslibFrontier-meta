"""Claude Code runs the agent and the self-review with nothing of the person's (writer/agents/claude_code.py):
no CLAUDE.md or AGENTS.md, no memory, settings or history. Run from Writer/: python3 -m unittest discover -s tests
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
from agents import claude_code as cc  # noqa: E402


def answering(text):
    """A stand-in for subprocess.run that records each call and answers `text`."""
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        out = {"is_error": False, "structured_output": {"answer": text}}
        return subprocess.CompletedProcess(command, 0, json.dumps(out), "")
    return run, calls


class IsolationTest(unittest.TestCase):
    def test_every_call_switches_off_claude_md_memory_and_history(self):
        env = cc._subscription_env()
        for name in ("CLAUDE_CODE_DISABLE_CLAUDE_MDS", "CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_SKIP_PROMPT_HISTORY"):
            self.assertEqual(env[name], "1")
        self.assertNotIn("ANTHROPIC_API_KEY", env)

    def test_a_long_tool_call_isnt_given_up_on(self):
        # Claude Code gives up on a tool call that says nothing for 5 minutes unless told otherwise; a full
        # `CI-check` can take longer.
        env = cc._subscription_env()
        self.assertEqual(env["CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT"], str(cc.TOOL_TIMEOUT_MS))
        self.assertEqual(env["MCP_TOOL_TIMEOUT"], str(cc.TOOL_TIMEOUT_MS))
        self.assertGreaterEqual(cc.TOOL_TIMEOUT_MS, 3600 * 1000)

    def test_the_self_review_runs_isolated_in_safe_mode_with_no_tools(self):
        run, calls = answering("x")
        with mock.patch.object(cc.shutil, "which", return_value="/bin/claude"), mock.patch.object(cc.subprocess, "run", run):
            cc.ask_json({}, {"ai": {"model": "m"}}, "system", "the change", {"type": "object"}, "high")
        command, kwargs = calls[0]
        for flag in ("--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--setting-sources") + 1], "")
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertEqual(command[command.index("--disallowedTools") + 1], "mcp__*")
        self.assertEqual(kwargs["env"]["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")

    def test_the_agent_keeps_its_mcp_server_so_no_safe_mode(self):
        self.assertNotIn("--safe-mode", cc.ISOLATION_FLAGS)
        self.assertIn("--safe-mode", cc.REVIEW_FLAGS)

    def test_doctor_reports_planted_instructions_that_get_through(self):
        run, calls = answering(cc.CANARY)
        with mock.patch.object(cc.shutil, "which", return_value="/bin/claude"), mock.patch.object(cc.subprocess, "run", run):
            problem = cc.isolation_problem()
        self.assertIn("reached the agent and the self-review", problem)
        self.assertEqual(len(calls), 2)

    def test_doctor_is_satisfied_when_they_dont(self):
        run, _ = answering("4")
        with mock.patch.object(cc.shutil, "which", return_value="/bin/claude"), mock.patch.object(cc.subprocess, "run", run):
            self.assertIsNone(cc.isolation_problem())


if __name__ == "__main__":
    unittest.main()
