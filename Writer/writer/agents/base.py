"""What every agent backend shares: the interface, the writer's tools as plain specs, and errors.

A backend runs the agent's loop with the writer's tools (agent.make_tools) and nothing else, and
answers the self-review's questions (local_review.py). The tools do the real work, here on your
computer: commands go to the sandbox with no network, and edits are refused for files the task
may not change. So every backend gets the same tools, checks and limits, whichever model it uses.

A backend module defines:

    NAME, LABEL         its --agent name, and how the writer describes it
    READS_PDF           whether run() can be given a PDF (otherwise it gets the PDF's text)
    problem(cfg)        why it can't run on this computer, or None
    run(cfg, system, note, ctx, tools, document) -> the submission, or None
    ask_json(cfg, reviewer_cfg, system, text, schema, effort) -> dict   (for the self-review)
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable


class UsageLimit(Exception):
    """The subscription's or account's usage limit is reached."""

    def __init__(self, message: str, resets_at: float | None = None):
        super().__init__(message)
        self.resets_at = resets_at


class AgentError(Exception):
    """The backend can't run, for a reason the person running the writer can fix."""


class ReviewUnavailable(Exception):
    """A self-review question got no usable answer (local_review reports the page as unscored)."""


# ------------------------------------------------------------ the tools, as plain specs

@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict
    call: Callable[[dict], object]


def tool_specs(tools: list) -> list[ToolSpec]:
    """The writer's tools (agent.make_tools, or ToolSpecs) as name, description, JSON schema and call."""
    specs = []
    for tool in tools:
        if isinstance(tool, ToolSpec):
            specs.append(tool)
        else:
            spec = tool.to_dict()
            specs.append(ToolSpec(spec["name"], spec["description"], spec["input_schema"], tool.call))
    return specs


# The tools whose calls aren't worth a line of their own in the log (their output is reported elsewhere).
class Steps:
    """The agent's steps in one attempt, each shown as it happens, numbered, with the time since the attempt
    began: its tool calls (`tool(read_file): …`) and what it says between them (`agent: …`). So the output
    says how far the agent has got and how fast, whichever backend runs it. (The most tool calls it may make,
    max_tool_calls, isn't shown: the agent rarely comes near it.)"""

    COMMAND = 140   # how much of a shell command a line shows

    def __init__(self, log, clock=time.monotonic):
        self.log, self.clock = log, clock
        self.count, self.tools, self.started = 0, 0, clock()

    def elapsed(self) -> str:
        minutes, seconds = divmod(int(self.clock() - self.started), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"

    def describe(self, name: str, arguments: dict) -> str:
        """What the step does, in a line: `tool(name): what it works on`."""
        if name == "run":
            command = " ⏎ ".join(line.strip() for line in str(arguments.get("command", "")).strip().splitlines())
            detail = command if len(command) <= self.COMMAND else command[:self.COMMAND - 1] + "…"
        elif name == "check":
            detail = "the reviewers' CI checks"
        elif name == "review":
            detail = "the reviewers' AI checks, on the change so far"
        elif name == "update_dependencies":
            detail = arguments.get("package", "")
        elif name == "submit":
            detail = arguments.get("title", "")
        else:
            detail = arguments.get("path") or arguments.get("folder") or arguments.get("pattern") \
                or arguments.get("url") or ""
        return f"tool({name}): {detail}" if detail else f"tool({name})"

    def show(self, name: str, arguments: dict) -> None:
        self.count += 1
        self.tools += 1
        self.log(f"  [{self.count} · {self.elapsed()}] {self.describe(name, arguments or {})}")

    def say(self, text: str) -> None:
        """What the agent says between tool calls: a numbered step too, its later lines lined up under the first."""
        lines = [line.rstrip() for line in text.strip().splitlines()] or [""]
        self.count += 1
        lead = f"  [{self.count} · {self.elapsed()}] agent: "
        self.log(lead + lines[0] + "".join("\n" + (" " * len(lead) + line if line else "") for line in lines[1:]))

    def summary(self) -> str:
        return (f"{self.count} step{'' if self.count == 1 else 's'} in {self.elapsed()}, "
                f"{self.tools} of them tool call{'' if self.tools == 1 else 's'}")


def say(ctx, text: str) -> None:
    """Show what the agent says, as a step of the attempt under way (or plainly, outside one)."""
    steps = getattr(ctx, "steps", None)
    if steps is not None:
        steps.say(text)
    else:
        ctx.log(text)


class ToolBox:
    """Calls the tools for an agent: one at a time, logged, and at most max_calls of them.

    Every backend goes through this, so they count and report tool calls the same way.
    Returns (text, is_error).
    """

    def __init__(self, tools: list, log, max_calls: int, steps: Steps | None = None):
        self.tools = {spec.name: spec for spec in tool_specs(tools)}
        self.log = log
        self.max_calls = max_calls
        self.steps = steps or Steps(log)
        self.calls = 0
        self.lock = threading.Lock()

    def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        tool = self.tools.get(name)
        if tool is None:
            return f"No tool called {name}.", True
        with self.lock:  # one tool at a time: they share the project folder and the sandbox
            self.calls += 1
            if self.calls > self.max_calls and name not in ("submit", "abandon"):
                return ("You have used all your tool calls for this change. "
                        "Call submit now, describing what you did and what is left."), True
            self.steps.show(name, arguments)
            try:
                return str(tool.call(arguments)), False
            except Exception as error:  # noqa: BLE001 - reported to the agent
                return f"Error: {error}", True


# ------------------------------------------------------------ reading web pages and PDFs

FETCH_LIMIT = 3_000_000
FETCH_TEXT_LIMIT = 60_000


def _public_host(host: str) -> bool:
    """Whether every address the host has is on the public internet (not this computer or a local network)."""
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(addresses)


def _check_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Only http and https addresses can be read.")
    if not _public_host(parts.hostname):
        raise ValueError(f"{parts.hostname} isn't a public address on the internet, so it can't be read.")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__()
        self.parts, self.skipping = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "pre", "section"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def fetch_text(url: str) -> str:
    """A web page's text (or a PDF's), for an agent whose backend has no web tool of its own.

    Only public addresses: this computer, its local network and other private addresses are
    refused, also when a page redirects there.
    """
    opener = urllib.request.build_opener(_CheckedRedirects)
    request = urllib.request.Request(_check_url(url), headers={"User-Agent": "PhyslibFrontier-Writer"})
    with opener.open(request, timeout=60) as response:
        kind = response.headers.get_content_type()
        data = response.read(FETCH_LIMIT + 1)
    if len(data) > FETCH_LIMIT:
        data = data[:FETCH_LIMIT]
    if kind == "application/pdf" or data.startswith(b"%PDF"):
        text = pdf_text(data) or "This is a PDF, and it couldn't be turned into text here."
    elif kind in ("text/html", "application/xhtml+xml"):
        parser = _Text()
        parser.feed(data.decode("utf-8", "replace"))
        text = re.sub(r"\n\s*\n+", "\n\n", html.unescape("".join(parser.parts)))
    else:
        text = data.decode("utf-8", "replace")
    text = text.strip()
    return text[:FETCH_TEXT_LIMIT] + ("\n\n[The page is longer; only its start is shown.]"
                                      if len(text) > FETCH_TEXT_LIMIT else "")


def fetch_tool() -> ToolSpec:
    return ToolSpec(
        "fetch_url",
        "Read a web page, or a PDF, as text: the references a question, direction or paper gives, and the "
        "Lean, Mathlib and Physlib documentation. Only public addresses on the internet.",
        {"type": "object", "properties": {"url": {"type": "string", "description": "The http or https address."}},
         "required": ["url"], "additionalProperties": False},
        lambda arguments: fetch_text(str(arguments.get("url", ""))))


def pdf_text(data: bytes) -> str | None:
    """A PDF's text, with pdftotext (from poppler) if it is installed; otherwise None."""
    tool = shutil.which("pdftotext")
    if not tool:
        return None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "paper.pdf"
        path.write_bytes(data)
        result = subprocess.run([tool, "-layout", str(path), "-"], capture_output=True, timeout=120)
    return result.stdout.decode("utf-8", "replace") if result.returncode == 0 else None


def parse_json(text: str) -> dict:
    """The JSON object in a model's answer, allowing for a ```json fence around it."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced[1]
    start, end = text.find("{"), text.rfind("}")
    answer = json.loads(text[start:end + 1] if start >= 0 and end > start else text)
    if not isinstance(answer, dict):
        raise ValueError("not a JSON object")
    return answer
