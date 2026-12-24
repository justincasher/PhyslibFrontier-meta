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
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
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


def terminal_width() -> int:
    """How many columns the terminal the writer prints to has, or 0 when its output goes to a file or a pipe
    (then lines aren't wrapped: whatever shows them later wraps them)."""
    try:
        return os.get_terminal_size(sys.stdout.fileno()).columns if sys.stdout.isatty() else 0
    except (OSError, ValueError, AttributeError):
        return 0


def hang(lead: str, lines: list[str], width: int) -> str:
    """`lead` and then the lines, each line after the first, and each wrapped piece, starting under the first
    line's text (a hanging indent). Wrapped to `width` columns; not wrapped if it is 0, or so narrow that
    the text would have fewer than 20 columns."""
    indent = " " * len(lead)
    if width - len(indent) < 20:
        return lead + lines[0] + "".join("\n" + (indent + line if line else "") for line in lines[1:])
    out = []
    for number, line in enumerate(lines):
        if not line and number:
            out.append("")
            continue
        out.extend(textwrap.wrap(line, width, initial_indent=lead if number == 0 else indent,
                                 subsequent_indent=indent, break_on_hyphens=False)
                   or [(lead if number == 0 else indent).rstrip()])
    return "\n".join(out)


def clock_text(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class Timeline:
    """A process's output as one numbered sequence of steps, each with the time since the sequence began:
    `[12 · 3:45] writer: …` for the writer and its agent (`agent: …`, `tool(run): …`), `⟨3 · 1:02:10⟩
    reviewer: …` for the reviewer, in brackets of its own, so the two read apart in write-review's output.
    A message that starts with spaces is a detail of the step before it, shown under that step's text, unnumbered.
    Every line too wide for the terminal is wrapped here, rather than by the terminal, so its later lines start
    under the text, not at the left edge."""

    def __init__(self, who: str, brackets: str = "[]", write=None, clock=time.monotonic, width=None):
        self.who, self.brackets = who, brackets
        self.write = write or (lambda text: print(text, flush=True))
        self.clock, self.width = clock, width or terminal_width
        self.lock = threading.RLock()
        self.restart()

    def restart(self) -> None:
        """Number from 1 again, the time from 0:00 (at the start of each round of work)."""
        with self.lock:
            self.count, self.started, self.indent = 0, self.clock(), "  "

    def elapsed(self) -> str:
        return clock_text(self.clock() - self.started)

    def step(self, text: str, label: str | None = None) -> None:
        """A numbered step: `label: text`, the label the timeline's own name unless given ("" for none)."""
        label = self.who if label is None else label
        with self.lock:
            self.count += 1
            lead = f"  {self.brackets[0]}{self.count} · {self.elapsed()}{self.brackets[1]} " \
                + (f"{label}: " if label else "")
            self.indent = " " * len(lead)
            self.write(hang(lead, _lines(text), self.width()))

    def detail(self, text: str) -> None:
        """More about the step before: under its text, unnumbered."""
        with self.lock:
            self.write(hang(self.indent, _lines(textwrap.dedent(text)), self.width()))

    def show(self, message: str) -> None:
        """A message from the program: a step of its own, or (if it starts with spaces) a detail of the last."""
        message = "\n".join(line.rstrip() for line in message.strip("\n").splitlines())
        if not message.strip():
            return   # the blank lines that spaced out the output before steps were numbered
        if message[0] in " \t":
            self.detail(message)
        else:
            self.step(message)


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.strip().splitlines()] or [""]


class Steps:
    """The agent's steps, each shown as it happens as a step of the round's Timeline: its tool calls
    (`tool(read_file): …`) and what it says between them (`agent: …`). So the output says how far the agent has
    got and how fast, whichever backend runs it. (The most tool calls it may make, max_tool_calls, isn't shown:
    the agent rarely comes near it.) `log` is the Timeline, or for a timeline of the agent's own, where its lines
    go."""

    COMMAND = 140   # how much of a shell command a line shows

    def __init__(self, log, clock=time.monotonic, width=None):
        self.timeline = log if isinstance(log, Timeline) else Timeline("writer", write=log, clock=clock, width=width)
        self.clock = self.timeline.clock
        self.count, self.tools, self.started = 0, 0, self.clock()

    def elapsed(self) -> str:
        return clock_text(self.clock() - self.started)

    def describe(self, name: str, arguments: dict) -> str:
        """What the step does, in a line: `tool(name): what it works on`."""
        if name == "run":
            command = " ⏎ ".join(line.strip() for line in str(arguments.get("command", "")).strip().splitlines())
            detail = command if len(command) <= self.COMMAND else command[:self.COMMAND - 1] + "…"
        elif name == "CI-check":
            detail = "the reviewers' CI checks" + (", all of them" if arguments.get("full") else "")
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
        self.timeline.step(self.describe(name, arguments or {}), label="")

    def say(self, text: str) -> None:
        """What the agent says between tool calls: a step too, its later lines lined up under the first."""
        self.count += 1
        self.timeline.step(text, label="agent")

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
