"""The agent's `search` tool: search the project's files (not .lake) for a regular expression."""

from __future__ import annotations
import re

from anthropic import beta_tool

from tools.common import clipper
from workspace import PathError


def make(ctx):
    """The `search` tool, for the agent working in `ctx` (agent.Context)."""
    ws = ctx.workspace
    clip = clipper(ctx)

    @beta_tool
    def search(pattern: str, folder: str = ".") -> str:
        """Search the project's files (not .lake) for a regular expression.

        Args:
            pattern: A Python regular expression.
            folder: The folder to search, relative to the project root.
        """
        try:
            regex = re.compile(pattern)
            root = ws.path(folder)
        except (re.error, PathError) as error:
            return f"Error: {error}"
        prefix = "" if root == ws.root.resolve() else ws.relative(root) + "/"
        hits = []
        for relative in ws.git("ls-files", "--cached", "--others", "--exclude-standard").splitlines():
            if not relative.startswith(prefix):
                continue
            try:
                lines = ws.path(relative).read_text().splitlines()
            except (PathError, OSError, UnicodeDecodeError):
                continue
            hits += [f"{relative}:{n}: {line}" for n, line in enumerate(lines, 1) if regex.search(line)]
        return clip("\n".join(hits[:500])) or "No matches."

    return search
