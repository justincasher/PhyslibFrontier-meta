"""The codex backend: the writing agent run by Codex (OpenAI's coding agent) on your ChatGPT subscription.

Contributed in #57 (Sudo-RR). Codex runs the agent's loop, as Claude Code does for the claude
backend: it gets the writer's tools over MCP (agents/mcp_server.py) and none of its own, and the
same model answers the self-review's questions. `codex exec` runs in an empty folder, with an
environment that keeps the ChatGPT login but no API keys, the user's Codex config and rules
ignored, approvals off, its own read-only sandbox, its local tools (shell, patching, code mode,
plugins, hooks, sub-agents, browser and computer use) switched off, and the tool presets of its
bundled models removed. Web search is Codex's own, run by OpenAI.

Instead of pinning one Codex version, the writer checks the tools each new version offers before
using it: it starts Codex against a stand-in model on this computer, reads the tools Codex sends
it, and refuses to run if anything but the writer's tools and web search is there. The result is
kept per version in Writer/.data/state, so the check runs once after each Codex update.

Set up: `npm install -g @openai/codex`, then `codex login` with ChatGPT (API-key login isn't
supported, so the work never goes to API billing). Settings: [agents.codex] in writer.toml, and
--model.
"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tempfile
import threading
from functools import cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from agents.base import AgentError, ReviewUnavailable, ToolSpec, UsageLimit
from agents.claude_code import _usage_limit
from agents.mcp_server import ToolServer

NAME = "codex"
READS_PDF = True        # it reads the paper with a read_paper tool (pypdf)
STATE = Path(__file__).resolve().parents[2] / ".data" / "state"     # Writer/.data/state

# The only tools Codex may offer: the writer's (over MCP) and web search when writing, and
# nothing that acts when answering the self-review. (Codex's MCP resource helpers and its
# question tool act on nothing here: the writer's server has no resources, and there is no one
# to answer a question.) Newer versions put the question tool in a `message_user` namespace: a
# namespace's tools are listed as "namespace/tool", so it passes only with nothing else in it
# (not, say, a tool that messages the user).
QUESTION_TOOLS = {"request_user_input", "message_user/request_user_input"}
ALLOWED_WRITING = {"mcp__writer", "web_search", "list_mcp_resources", "list_mcp_resource_templates",
                   "read_mcp_resource", *QUESTION_TOOLS}
ALLOWED_REVIEW = set(QUESTION_TOOLS)
OPENED_NAMESPACES = {"message_user"}   # namespaces checked tool by tool


class CodexError(AgentError):
    pass


def settings(cfg: dict) -> dict:
    return dict(cfg.get("agents", {}).get("codex", {}))


def label(cfg: dict) -> str:
    model = settings(cfg).get("model")
    return "Codex, on your ChatGPT subscription" + (f" ({model})" if model else "")


def _env() -> dict:
    # Keep CLI login and keyring access, never inherit API keys or endpoint overrides.
    return {k: os.environ[k] for k in (
        "HOME", "PATH", "USER", "LANG", "LC_ALL", "CODEX_HOME", "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS", "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    ) if k in os.environ}


def _version() -> str:
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(["codex", "--version"], cwd=folder, env=_env(),
                                    capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise CodexError("Install Codex (`npm install -g @openai/codex`) and run `codex login` with ChatGPT.") from None
    if result.returncode or not result.stdout.strip():
        raise CodexError("Install Codex (`npm install -g @openai/codex`) and run `codex login` with ChatGPT.")
    return result.stdout.strip()


def check_login() -> None:
    _version()
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(["codex", "login", "status"], cwd=folder, env=_env(),
                                    capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise CodexError("Install Codex and run `codex login` with ChatGPT.") from None
    if result.returncode or "Logged in using ChatGPT" not in (result.stdout + result.stderr).splitlines():
        raise CodexError("Run `codex login` and sign in with ChatGPT. API-key login isn't supported.")
    _catalog()


@cache
def _catalog() -> str:
    # Model presets can re-enable patching, code mode and delegation even with
    # shell_tool disabled. Keep model capabilities but remove those tool presets.
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(["codex", "debug", "models", "--bundled"], cwd=folder, env=_env(),
                                    capture_output=True, encoding="utf-8", timeout=30, check=True)
        catalog = json.loads(result.stdout)
        if not catalog["models"]:
            raise CodexError("Empty Codex model catalog.")
        for model in catalog["models"]:
            model.update(apply_patch_tool_type=None, tool_mode=None, multi_agent_version=None,
                         supports_search_tool=False, use_responses_lite=False,
                         experimental_supported_tools=[], node_repl_disabled=True)
        return json.dumps(catalog)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        raise CodexError("Cannot configure restricted Codex tools. Check the Codex CLI version.") from None


def _exec(settings: dict, system: str, text: str, *, server=None, schema: dict | None = None,
          extra: list[str] | None = None, codex_home: str | None = None, timeout: int | None = None) -> str:
    env = _env()
    if codex_home:
        env["CODEX_HOME"] = codex_home
    with tempfile.TemporaryDirectory(prefix="physlib-frontier-codex-") as tmp:
        folder = Path(tmp)
        instructions = folder / "instructions.md"
        instructions.write_text(system, encoding="utf-8")
        catalog = folder / "models.json"
        catalog.write_text(_catalog(), encoding="utf-8")
        command = ["codex", "exec", "--strict-config", "--ignore-user-config", "--ignore-rules",
                   "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "--json",
                   "-c", "approval_policy='never'", "-c", "forced_login_method='chatgpt'",
                   "-c", "project_doc_max_bytes=0", "-c", "features.skip_host_skill_discovery=true",
                   "-c", f"model_catalog_json={json.dumps(str(catalog))}",
                   "-c", f"model_instructions_file={json.dumps(str(instructions))}",
                   "-c", "web_search='live'" if server else "web_search='disabled'"]
        for feature in ("shell_tool", "unified_exec", "view_image", "apps", "plugins", "hooks",
                        "multi_agent", "browser_use", "computer_use", "image_generation",
                        "shell_snapshot", "memories", "code_mode", "goals",
                        "default_mode_request_user_input"):
            command.extend(["--disable", feature])
        if settings.get("model"):
            command.extend(["--model", settings["model"]])
        if server:
            env["WRITER_MCP_TOKEN"] = server.token
            command.extend(["-c", 'mcp_servers.writer={url="' + server.url + '",required=true,'
                            'bearer_token_env_var="WRITER_MCP_TOKEN",default_tools_approval_mode="approve",'
                            'tool_timeout_sec=14400}'])
        if schema:
            (folder / "schema.json").write_text(json.dumps(schema))
            command.extend(["--output-schema", "schema.json"])
        timeout = timeout or (settings.get("timeout_minutes", 240) * 60 if server else 1800)
        try:
            result = subprocess.run([*command, *(extra or []), "-"], cwd=folder, env=env, input=text,
                                    capture_output=True, encoding="utf-8", timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CodexError(f"Could not finish Codex session ({type(error).__name__}).") from None
        answer = ""
        completed = False
        for line in result.stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "turn.completed":
                completed = True
            if event.get("type") == "turn.failed":
                message = str(event.get("error", {}))
                if _usage_limit(message) or "usage_limit_reached" in message:
                    raise UsageLimit("ChatGPT subscription limit reached")
                raise CodexError("Codex turn failed. Check your login, model and connection.")
            item = event.get("item", {})
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                answer = item["text"]
        if result.returncode or not completed:
            if _usage_limit(result.stderr):
                raise UsageLimit("ChatGPT subscription limit reached")
            raise CodexError(f"Codex did not finish (status {result.returncode}). Check CLI version and login.")
        return answer


# ------------------------------------------------------------ checking the tools Codex offers

_checked: set[str] = set()
_check_lock = threading.Lock()


def _inventory(request: dict) -> set[str]:
    """The tools in a request Codex sent the model: each by name, and those in OPENED_NAMESPACES as
    "namespace/tool"."""
    found = set()
    for item in [request, *request.get("input", [])]:
        if not isinstance(item, dict):
            continue
        for tool in item.get("tools", []):
            if not isinstance(tool, dict):
                continue
            name = tool.get("name", tool.get("type"))
            if tool.get("type") == "namespace" and name in OPENED_NAMESPACES:
                inner = [t for t in tool.get("tools", []) if isinstance(t, dict)]
                found |= {f"{name}/{t.get('name', t.get('type'))}" for t in inner} or {name}
            else:
                found.add(name)
    return found


def _inspect_tools() -> str | None:
    """Start Codex against a stand-in model on 127.0.0.1, once to write and once to review, and say
    what is wrong with the tools it offers (None if nothing). The stand-in refuses to answer, so no
    model is ever called."""
    requests: list[dict] = []

    class Capture(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            except (ValueError, TypeError):
                pass
            self.send_error(400)

        def log_message(self, *args):
            pass

    endpoint = HTTPServer(("127.0.0.1", 0), Capture)
    threading.Thread(target=endpoint.serve_forever, daemon=True).start()
    tool = ToolSpec("submit", "Submit the change.", {"type": "object", "properties": {}}, lambda arguments: "ok")
    server = ToolServer([tool], lambda message: None, 5)
    url = f"http://127.0.0.1:{endpoint.server_port}"
    extra = ["-c", "model_provider='mock'", "-c", f'model_providers.mock={{name="mock",base_url="{url}",wire_api="responses"}}']
    try:
        for target in (server, None):
            with tempfile.TemporaryDirectory() as home:
                try:
                    _exec({}, "test", "test", server=target, extra=extra, codex_home=home, timeout=60)
                except CodexError:
                    pass    # expected: the stand-in model refuses
    finally:
        server.close()
        endpoint.shutdown()
        endpoint.server_close()
    if len(requests) != 2:
        return "Couldn't check which tools this Codex version offers: it didn't start as expected."
    writing, review = map(_inventory, requests)
    extra_writing, extra_review = writing - ALLOWED_WRITING, review - ALLOWED_REVIEW
    if extra_writing or extra_review or "mcp__writer" not in writing:
        found = ", ".join(sorted(extra_writing | extra_review)) or "no writer tools"
        return (f"This Codex version offers the agent tools the writer doesn't allow ({found}), so it isn't used. "
                "Report it at https://github.com/physlib-community/PhyslibFrontier-meta/issues.")
    return None


def verify_tools() -> None:
    """Check the tools of the installed Codex version, once per version."""
    version = _version()
    with _check_lock:
        if version in _checked:
            return
        marker = STATE / f"codex-tools-{re.sub(r'[^A-Za-z0-9.]+', '-', version)}.ok"
        if not marker.is_file():
            problem = _inspect_tools()
            if problem:
                raise CodexError(problem)
            STATE.mkdir(parents=True, exist_ok=True)
            marker.write_text("Codex offered only the writer's tools and web search.\n")
        _checked.add(version)


# ------------------------------------------------------------ the backend

def problem(cfg: dict) -> str | None:
    try:
        check_login()
        verify_tools()
    except CodexError as error:
        return str(error)
    return None


def _paper_tool(document):
    from anthropic import beta_tool
    from pypdf import PdfReader

    pdf = PdfReader(io.BytesIO(document[1]))

    @beta_tool
    def read_paper(page: int) -> str:
        """Read a page of the task's paper as text.

        Args:
            page: Page number, starting at 1.
        """
        if not 1 <= page <= len(pdf.pages):
            return f"Choose a page from 1 to {len(pdf.pages)}."
        return f"Page {page} of {len(pdf.pages)}\n" + pdf.pages[page - 1].extract_text()

    return read_paper


def run(cfg: dict, system: str, note: str, ctx, tools: list, document=None) -> dict | None:
    s = settings(cfg)
    check_login()
    verify_tools()
    if document:
        tools = [*tools, _paper_tool(document)]
        system += "\nUse read_paper for the PDF. Page numbers start at 1."
    system += "\nUse Writer MCP tools for all project operations. Call submit when finished."
    server = ToolServer(tools, ctx.log, s.get("max_tool_calls", 300), getattr(ctx, "steps", None))
    try:
        _exec(s, system, note or "Start on the task.", server=server)
    finally:
        server.close()
    return ctx.submission


def offers(model: str) -> bool:
    """Whether this Codex's model catalog has `model`."""
    try:
        models = json.loads(_catalog())["models"]
    except (CodexError, ValueError, KeyError):
        return False
    return any(model in (entry.get("slug"), entry.get("model"), entry.get("id"), entry.get("name"))
               for entry in models if isinstance(entry, dict))


def ask_json(cfg: dict, reviewer_cfg: dict, system: str, text: str, schema: dict, effort: str) -> dict:
    """One review question, answered by Codex in a session with no tools, as JSON for `schema`, with the
    reviewers' reasoning effort for it (as the reviewer servers ask OpenAI's API: Reviewer/app/ai.py)."""
    import jsonschema

    try:
        verify_tools()
        answer = _exec(settings(cfg), system, text, schema=schema,
                       extra=["-c", f"model_reasoning_effort={json.dumps(effort)}"])
    except CodexError as error:
        raise ReviewUnavailable(str(error)) from None
    try:
        value = json.loads(answer)
        jsonschema.validate(value, schema)
    except (ValueError, jsonschema.ValidationError):
        raise ReviewUnavailable("Codex returned an invalid local review.") from None
    return value
