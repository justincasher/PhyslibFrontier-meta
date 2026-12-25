"""The agent's `edit_file` tool: replace one exact piece of text in a file."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import writer
from workspace import PathError


def make(ctx):
    """The `edit_file` tool, for the agent working in `ctx` (agent.Context)."""
    writable = writer(ctx)

    @beta_tool
    def edit_file(path: str, old_text: str, new_text: str) -> str:
        """Replace one exact piece of text in a file.

        Args:
            path: The file, relative to the project root.
            old_text: Text that appears exactly once in the file.
            new_text: The text to put in its place.
        """
        try:
            target = writable(path)
            text = target.read_text()
        except (PathError, OSError) as error:
            return f"Error: {error}"
        count = text.count(old_text)
        if count != 1:
            return f"Error: old_text appears {count} times in {path}; it must appear exactly once."
        target.write_text(text.replace(old_text, new_text))
        return f"Edited {path}."

    return edit_file
