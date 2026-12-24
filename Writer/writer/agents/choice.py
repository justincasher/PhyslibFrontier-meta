"""Which agent runs when none is named (`auto`), and what to tell someone who has none ready.

Standard library only: the physlib-frontier launcher loads this file from its clone before the writer is set
up, so that someone with no agent hears so before the setup, not after it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

# Tried in this order when no agent is named: your Claude subscription, then your ChatGPT subscription, then an
# Anthropic API key you stored. Reviewing for the servers tries the same, and only these: each runs the model the
# reviewer servers use (Claude, or OpenAI's through Codex), not one of your choosing.
WRITING = ("claude", "codex", "api")
REVIEWING = WRITING

WHAT = {"claude": "Claude Code, on your Claude subscription", "codex": "Codex, on your ChatGPT subscription",
        "api": "your Anthropic API key"}


def launched() -> bool:
    """Whether the writer was started by the physlib-frontier command (not ./Writer/write in a clone)."""
    return bool(os.environ.get("PHYSLIB_FRONTIER_LAUNCHER"))


def command(rest: str, launcher: bool | None = None) -> str:
    """The command to type for the writer: `physlib-frontier work`, or `./Writer/write work` in a clone."""
    return ("physlib-frontier " if (launched() if launcher is None else launcher) else "./Writer/write ") + rest


def setup_command(rest: str = "", launcher: bool | None = None) -> str:
    return ("physlib-frontier setup" if (launched() if launcher is None else launcher) else "./Writer/setup") \
        + (f" {rest}" if rest else "")


# ------------------------------------------------------------ quick checks, for the launcher before setup

def claude_problem() -> str | None:
    """What stops Claude Code running the agent, or None."""
    claude = shutil.which("claude")
    if not claude:
        return "it isn't installed"
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    try:
        result = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=60, env=env)
        signed_in = json.loads(result.stdout).get("loggedIn")
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        signed_in = False
    return None if signed_in else "it's installed but not signed in"


def codex_problem() -> str | None:
    """What stops Codex running the agent (only a ChatGPT sign-in will do), or None. The writer itself checks
    more before using it (agents/codex.py)."""
    codex = shutil.which("codex")
    if not codex:
        return "it isn't installed"
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([codex, "login", "status"], cwd=folder, capture_output=True, text=True,
                                    timeout=30, env={k: v for k, v in os.environ.items()
                                                     if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")})
    except (OSError, subprocess.SubprocessError):
        return "it didn't answer `codex login status`"
    if result.returncode or "Logged in using ChatGPT" not in (result.stdout + result.stderr).splitlines():
        return "it's installed but not signed in with ChatGPT"
    return None


def problems(secrets: Path, order=WRITING) -> dict[str, str | None]:
    """Each agent in `order` and what stops it (None: ready)."""
    checks = {"claude": claude_problem, "codex": codex_problem,
              "api": lambda: None if (secrets / "anthropic-api-key").is_file() else "none is stored"}
    found = {}
    for name in order:
        found[name] = checks[name]()
        if found[name] is None:
            break
    return found


# ------------------------------------------------------------ the message

def none_ready(found: dict[str, str], reviewing: str | None = None, launcher: bool | None = None) -> str:
    """What to say when no agent is ready: what was tried, and how to run each. `found`: each agent tried and
    what stops it. `reviewing`: the command (review or write-review) when it's for reviewing."""
    c = lambda rest: command(rest, launcher)   # noqa: E731
    on_launcher = launched() if launcher is None else launcher
    tried = "\n".join(f"  - {WHAT[name]}: {problem}." for name, problem in found.items())
    if reviewing:
        api = (f"{c(reviewing + ' --agent api')}   (it asks for the key the first time)" if on_launcher else
               f"{setup_command('--api', launcher)}, then: {c(reviewing + ' --agent api')}")
        return (f"Nothing to review with. Reviewing for the servers runs the reviewer servers' own models, Claude or "
                f"OpenAI's, and none of the ways of running them is ready:\n{tried}\n\n"
                "Set one up, then run it again:\n"
                "  Claude subscription:   install Claude Code (https://claude.com/claude-code) and run\n"
                f"                         `claude auth login`, then: {c(reviewing)}\n"
                "  ChatGPT subscription:  install Codex (`npm install -g @openai/codex`) and run `codex login`,\n"
                f"                         signing in with ChatGPT, then: {c(reviewing)}\n"
                f"  Anthropic API key:     {api}\n\n"
                f"To write without reviewing, on another agent (Ollama, an OpenAI-style API, opencode), use "
                f"{c('work')} instead.")
    api = (f"{c('work --agent api')}   (it asks for the key the first time)" if on_launcher else
           f"{setup_command('--api', launcher)}, then: {c('work --agent api')}")
    return (f"No agent to write with. With no --agent, the writer tries each of these in turn, and none is "
            f"ready:\n{tried}\n\n"
            "Set one up, then run the writer with it:\n"
            "  Claude subscription:   install Claude Code (https://claude.com/claude-code) and run\n"
            f"                         `claude auth login`, then: {c('work')}\n"
            "  ChatGPT subscription:  install Codex (`npm install -g @openai/codex`) and run `codex login`,\n"
            f"                         signing in with ChatGPT, then: {c('work')}\n"
            f"  Anthropic API key:     {api}\n"
            "  A model in Ollama:     `ollama pull qwen3.5:9b` (or another model that can call tools), then:\n"
            f"                         {c('work --agent ollama --model qwen3.5:9b')}\n"
            "  An OpenAI-style API:   put the API key in OPENAI_API_KEY, then:\n"
            f"                         {c('work --agent openai --model <model>')}\n"
            f"  opencode:              {c('work --agent opencode --model <provider>/<model>')}\n"
            "Local models are much weaker than Claude at this work: expect far fewer of their changes to pass.")
