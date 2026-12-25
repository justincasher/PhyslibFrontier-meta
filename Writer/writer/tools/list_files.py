"""The agent's `list_files` tool: list the project's files under a folder, excluding .lake."""

from __future__ import annotations

from anthropic import beta_tool

from workspace import PathError


def make(ctx):
    """The `list_files` tool, for the agent working in `ctx` (agent.Context)."""
    ws = ctx.workspace

    @beta_tool
    def list_files(folder: str = ".") -> str:
        """List the project's files under a folder, excluding .lake.

        Args:
            folder: The folder, relative to the project root.
        """
        try:
            root = ws.path(folder)
        except PathError as error:
            return f"Error: {error}"
        prefix = "" if root == ws.root.resolve() else ws.relative(root) + "/"
        files = ws.git("ls-files", "--cached", "--others", "--exclude-standard").splitlines()
        return "\n".join(f for f in files if f.startswith(prefix)) or "No files."

    return list_files
