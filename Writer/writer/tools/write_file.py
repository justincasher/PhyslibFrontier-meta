"""The agent's `write_file` tool: create or replace a whole file. Prefer edit_file for changes to an existing file."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import writer
from workspace import PathError


def make(ctx):
    """The `write_file` tool, for the agent working in `ctx` (agent.Context)."""
    writable = writer(ctx)

    @beta_tool
    def write_file(path: str, content: str) -> str:
        """Create or replace a whole file. Prefer edit_file for changes to an existing file.

        Args:
            path: The file, relative to the project root.
            content: The file's new content.
        """
        try:
            target = writable(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        except (PathError, OSError) as error:
            return f"Error: {error}"
        return f"Wrote {path}."

    return write_file
