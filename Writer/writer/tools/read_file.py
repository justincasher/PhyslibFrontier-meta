"""The agent's `read_file` tool: read a file of the project, with line numbers."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import clipper
from workspace import PathError


def make(ctx):
    """The `read_file` tool, for the agent working in `ctx` (agent.Context)."""
    ws = ctx.workspace
    clip = clipper(ctx)

    @beta_tool
    def read_file(path: str, first_line: int = 1, last_line: int = 0) -> str:
        """Read a file of the project, with line numbers.

        Args:
            path: The file, relative to the project root.
            first_line: The first line to show.
            last_line: The last line to show, or 0 for the end of the file.
        """
        try:
            lines = ws.path(path).read_text().splitlines()
        except (PathError, OSError, UnicodeDecodeError) as error:
            return f"Error: {error}"
        end = last_line or len(lines)
        return clip("\n".join(f"{n}\t{lines[n - 1]}" for n in range(max(first_line, 1), min(end, len(lines)) + 1)))

    return read_file
