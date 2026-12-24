"""Offline tests. Set WRITER_TEST_CODEX=1 for the real CLI against a loopback mock."""

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))

import local_review
from agents import claude_code
from agents import codex as codex_cli
from agent import Context, make_tools
from workspace import Workspace

# main's POSIX workspace lock is never called by the selection tests.
with patch.dict(sys.modules, {"fcntl": Mock()} if os.name == "nt" else {}):
    import main


class CodexTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ctx = Context(Workspace(self.root), Mock(), lambda p: p == "ok.lean",
                           lambda full=False: "checks", False, 2000, log=lambda _: None)
        self.ctx.workspace.root.mkdir()
        self.ctx.sandbox.run.return_value = Mock(code=0, output="built")

    def test_selection_and_secrets(self):
        cfg = {"agent": {"backend": "auto"}}
        with patch.object(main, "SECRETS", self.root), patch.object(claude_code, "login_status") as login, \
                patch.object(codex_cli, "problem", return_value=None):
            (self.root / "gerrit-http-password").touch()
            self.assertEqual(main.choose_agent("codex", cfg), "codex")
            self.assertEqual(main.choose_agent(None, {"agent": {"backend": "codex"}}), "codex")
            login.assert_not_called()
            with patch.object(main, "read_settings", return_value=dict(GERRIT_USER="u", GIT_NAME="n", GIT_EMAIL="e")):
                main.load_env("codex")
                with self.assertRaises(SystemExit):
                    main.load_env("api")
            (self.root / "anthropic-api-key").touch()
            login.return_value = {"loggedIn": True}
            self.assertEqual(main.choose_agent(None, cfg), "claude")
            login.return_value = None   # no Claude Code: Codex next, then the API key
            with patch.object(main.shutil, "which", return_value="/bin/codex"):
                self.assertEqual(main.choose_agent(None, cfg), "codex")
            with patch.object(main.shutil, "which", return_value=None):
                self.assertEqual(main.choose_agent(None, cfg), "api")

    @patch.object(codex_cli, "_catalog")
    @patch("subprocess.run")
    def test_subscription_only(self, run, catalog):
        # Any Codex version is accepted (its tools are checked instead); only a ChatGPT login is.
        version = Mock(returncode=0, stdout="codex-cli 9.9.9")
        run.side_effect = [version, Mock(returncode=0, stdout="", stderr="Logged in using ChatGPT\n"),
                           version, Mock(returncode=0, stdout="Logged in using an API key", stderr=""),
                           OSError("codex not found")]
        with patch.dict(os.environ, {"OPENAI_API_KEY": "x", "CODEX_API_KEY": "x", "ANTHROPIC_API_KEY": "x"}):
            codex_cli.check_login()
            self.assertFalse({"OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY"} & run.call_args.kwargs["env"].keys())
            for _ in range(2):
                with self.assertRaises(codex_cli.CodexError):
                    codex_cli.check_login()

    def test_real_mcp_permissions_and_submission(self):
        def session(settings, system, note, *, server):
            def call(name, args):
                body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": name, "arguments": args}}).encode()
                req = urllib.request.Request(server.url, body, {"Authorization": "Bearer " + server.token})
                with urllib.request.urlopen(req, timeout=5) as response:
                    return json.load(response)["result"]["content"][0]["text"]

            with self.assertRaises(urllib.error.HTTPError) as exc:
                # Empty POST avoids a Windows TCP reset when the server rejects before reading.
                urllib.request.urlopen(urllib.request.Request(server.url, b"", {"Authorization": "Bearer wrong"}),
                                       timeout=5)
            self.assertEqual(exc.exception.code, 401)
            for path in ("forbidden.lean", "../outside", ".git/config"):
                self.assertIn("Error", call("write_file", {"path": path, "content": "bad"}))
            self.assertNotIn("update_dependencies", server.tools)
            self.assertIn("Wrote", call("write_file", {"path": "ok.lean", "content": "ok"}))
            self.assertIn("built", call("run", {"command": "lake build"}))
            self.assertEqual(call("CI-check", {}), "checks")
            call("submit", {"title": "Test", "description": "done"})

        with patch.object(codex_cli, "_exec", session), patch.object(codex_cli, "check_login"), \
                patch.object(codex_cli, "verify_tools"):
            result = codex_cli.run({}, "system", "note", self.ctx, make_tools(self.ctx))
        self.assertEqual(result["title"], "Test")
        self.ctx.sandbox.run.assert_called_once_with("lake build")
        self.assertEqual([p.name for p in self.ctx.workspace.root.iterdir()], ["ok.lean"])

    def test_text_cannot_submit(self):
        with patch.object(codex_cli, "_exec", return_value='{"title":"fake"}'), \
                patch.object(codex_cli, "check_login"), patch.object(codex_cli, "verify_tools"):
            self.assertIsNone(codex_cli.run({}, "system", "", self.ctx, make_tools(self.ctx)))

    def test_no_upload_round_without_anthropic_credentials(self):
        cfg = main.load_toml(WRITER / "writer.toml")
        reviewer = main.load_toml(WRITER.parent / "Reviewer/reviewer.toml")
        workspace = Mock(root=self.ctx.workspace.root)
        workspace.changes.return_value = (["ok.lean"], [])
        workspace.diff.return_value = "+ok"
        sandbox = Mock()
        sandbox.run_ci.return_value = [("build", Mock(passed=True))]
        calls = []

        def session(settings, system, text, *, server=None, schema=None, extra=None):
            if server:
                self.assertEqual(text, "test note")
                server.call("write_file", {"path": "ok.lean", "content": "ok"})
                submission = {"title": "Test", "description": "done"}
                server.call("review", submission)
                server.call("submit", submission)
                return ""
            calls.append(schema)
            if schema == local_review.ai.SECURITY_SCHEMA:
                return '{"decision":"pass","reason":"ok"}'
            return '{"applies":true,"score":5,"points":[]}'

        workspace.path.side_effect = self.ctx.workspace.path
        workspace.relative.side_effect = self.ctx.workspace.relative
        with (patch.object(main, "Workspace", return_value=workspace),
              patch.object(main, "Sandbox", return_value=sandbox),
              patch.object(main, "SECRETS", self.root),
              patch.object(main, "directions_in", return_value={}),
              patch.object(main.handbook, "for_task", return_value={"Code": {"page": "rules"}}),
              patch.object(main, "log"), patch.object(codex_cli, "_exec", session),
              patch.object(codex_cli, "check_login"), patch.object(codex_cli, "verify_tools")):
            status = main._round(Mock(no_upload=True, note="test note"), "test", True, cfg, reviewer, {},
                                 "test", cfg["core"], "codex", {}, {"permissions": ["ok.lean"]}, None)
        self.assertEqual(status, 0)
        self.assertEqual((workspace.root / "ok.lean").read_text(), "ok")
        self.assertCountEqual(calls, [local_review.ai.SECURITY_SCHEMA, local_review.ai.PAGE_SCHEMA])
        sandbox.run_ci.assert_called_once()
        workspace.push.assert_not_called()

    def test_paper(self):
        from pypdf import PdfWriter
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        data = io.BytesIO()
        pdf.write(data)
        tool = codex_cli._paper_tool(("paper", data.getvalue()))
        self.assertIn("Page 1 of 1", tool.call({"page": 1}))
        self.assertIn("Choose", tool.call({"page": 0}))

    def test_local_review(self):
        cfg = tomllib.loads((WRITER.parent / "Reviewer/reviewer.toml").read_text(encoding="utf-8"))
        reviewer = local_review.LocalReview(cfg, "codex", {"Code": {"page": "rules"}}, None, parallel=1)
        verify = patch.object(codex_cli, "verify_tools")
        verify.start()
        self.addCleanup(verify.stop)
        efforts = []

        def answer(settings, system, text, *, schema, extra):
            efforts.append(extra)
            if schema == local_review.ai.SECURITY_SCHEMA:
                return '{"decision":"pass","reason":"ok"}'
            if schema == local_review.ai.PAGE_SCHEMA:
                return '{"applies":true,"score":4,"points":[{"path":"a","line":1,"point":"fix"}]}'
            return '{"points":[{"number":1,"fixed":true,"note":"fixed"}]}'
        with patch.object(codex_cli, "_exec", answer):
            full = reviewer.run("diff")
            self.assertFalse(full["passed"])
            self.assertTrue(reviewer.check("fixed", full)["passed"])
        # Each question at the reviewers' reasoning effort for it, as their OpenAI calls (Reviewer/app/ai.py).
        self.assertIn(["-c", f'model_reasoning_effort="{cfg["security_review"]["effort"]}"'], efforts)
        self.assertIn(["-c", f'model_reasoning_effort="{cfg["code_review"]["effort"]}"'], efforts)
        with patch.object(codex_cli, "_exec", return_value='{"decision":"pass"}'):
            with self.assertRaises(local_review.ai.ReviewUnavailable):
                reviewer.security("diff")

    @patch.object(codex_cli, "_catalog", return_value="{}")
    @patch("subprocess.run")
    def test_failure_and_limit(self, run, catalog):
        run.return_value = Mock(returncode=1, stdout='{"type":"turn.failed","error":{"message":"usage_limit_reached"}}')
        with self.assertRaises(codex_cli.UsageLimit):
            codex_cli._exec({}, "system", "note")
        run.side_effect = subprocess.TimeoutExpired("codex", 1)
        with self.assertRaises(codex_cli.CodexError):
            codex_cli._exec({}, "system", "note")

    def fake_codex(self, writing_tools, review_tools=None):
        """A stand-in for `codex exec` that sends the stand-in model the tools it would offer (names,
        or tool objects as Codex sends them)."""
        def session(settings, system, text, *, server=None, schema=None, extra=None, codex_home=None, timeout=None):
            url = next(part for part in extra if "base_url" in part).split('base_url="')[1].split('"')[0]
            listed = writing_tools if server else (review_tools or ["request_user_input"])
            tools = [tool if isinstance(tool, dict) else {"name": tool} for tool in listed]
            request = urllib.request.Request(url + "/responses", json.dumps({"tools": tools, "input": []}).encode(),
                                             {"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(request, timeout=5)
            raise codex_cli.CodexError("the stand-in model refused")
        return session

    def test_tool_check_accepts_only_writer_tools(self):
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer", "web_search", "list_mcp_resources"])):
            self.assertIsNone(codex_cli._inspect_tools())
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer", "web_search", "shell"])):
            self.assertIn("shell", codex_cli._inspect_tools())
        with patch.object(codex_cli, "_exec", self.fake_codex(["web_search"])):
            self.assertIn("no writer tools", codex_cli._inspect_tools())

    @staticmethod
    def message_user(*names):
        """A `message_user` namespace as newer Codex versions send it."""
        return {"type": "namespace", "name": "message_user", "description": "Ask the user questions.",
                "tools": [{"type": "function", "name": name} for name in names]}

    def test_tool_check_accepts_the_question_tool_in_message_user_only(self):
        question = self.message_user("request_user_input")
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer", "web_search", question], [question])):
            self.assertIsNone(codex_cli._inspect_tools())
        sender = self.message_user("request_user_input", "send_message_to_user_async")
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer", "web_search", sender])):
            self.assertIn("message_user/send_message_to_user_async", codex_cli._inspect_tools())
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer"], [sender])):   # the review too
            self.assertIn("message_user/send_message_to_user_async", codex_cli._inspect_tools())
        with patch.object(codex_cli, "_exec", self.fake_codex(["mcp__writer", {"type": "namespace", "name": "other",
                                                                               "tools": []}])):
            self.assertIn("other", codex_cli._inspect_tools())   # other namespaces are still refused whole

    def test_tool_check_runs_once_per_version(self):
        inspected = []
        with patch.object(codex_cli, "STATE", self.root / "state"), \
                patch.object(codex_cli, "_checked", set()), \
                patch.object(codex_cli, "_inspect_tools", side_effect=lambda: inspected.append(1)), \
                patch.object(codex_cli, "_version", return_value="codex-cli 1.2.3"):
            codex_cli.verify_tools()
            codex_cli.verify_tools()
            codex_cli._checked.clear()          # a new writer process: the marker is kept on disk
            codex_cli.verify_tools()
            self.assertEqual(len(inspected), 1)
            with patch.object(codex_cli, "_version", return_value="codex-cli 1.2.4"):
                codex_cli.verify_tools()        # a new version is checked again
            self.assertEqual(len(inspected), 2)
        with patch.object(codex_cli, "STATE", self.root / "state2"), patch.object(codex_cli, "_checked", set()), \
                patch.object(codex_cli, "_inspect_tools", return_value="This Codex version offers shell"), \
                patch.object(codex_cli, "_version", return_value="codex-cli 2.0"):
            with self.assertRaises(codex_cli.CodexError):
                codex_cli.verify_tools()

    @unittest.skipUnless(os.getenv("WRITER_TEST_CODEX") == "1", "requires installed Codex CLI")
    def test_actual_cli_tool_surface(self):
        requests = []

        class Capture(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_error(400)  # stop before inference

            def log_message(self, *args):
                pass

        endpoint = HTTPServer(("127.0.0.1", 0), Capture)
        threading.Thread(target=endpoint.serve_forever, daemon=True).start()
        self.addCleanup(endpoint.server_close)
        self.addCleanup(endpoint.shutdown)
        server = claude_code.ToolServer(make_tools(self.ctx), print, 10)
        self.addCleanup(server.close)
        real_run = subprocess.run
        codex_cli._catalog()

        def local_run(cmd, **kwargs):
            kwargs["env"]["CODEX_HOME"] = str(kwargs["cwd"])
            kwargs["timeout"] = 30
            url = f"http://127.0.0.1:{endpoint.server_port}"
            cmd[-1:-1] = ["-c", "model_provider='mock'", "-c",
                          f'model_providers.mock={{name="mock",base_url="{url}",wire_api="responses"}}']
            return real_run(cmd, **kwargs)

        with patch("subprocess.run", local_run):
            for target in (server, None):
                with self.assertRaises(codex_cli.CodexError):
                    codex_cli._exec({}, "test", "test", server=target)
        self.assertEqual(len(requests), 2)
        def inventory(request):
            return {tool.get("name", tool["type"]) for item in [request, *request["input"]]
                    for tool in item.get("tools", [])}

        tools, review = map(inventory, requests)
        self.assertIn("mcp__writer", tools)
        self.assertIn("web_search", tools)
        self.assertLessEqual(tools, {"mcp__writer", "web_search", "list_mcp_resources",
                                    "list_mcp_resource_templates", "read_mcp_resource", "request_user_input"})
        self.assertLessEqual(review, {"request_user_input"})
        writer = next(t for item in [requests[0], *requests[0]["input"]]
                      for t in item.get("tools", []) if t.get("name") == "mcp__writer")
        self.assertEqual({t["name"] for t in writer["tools"]}, set(server.tools))
