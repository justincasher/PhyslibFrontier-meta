"""The agent's `run` tool: run a shell command in /work, the project, in a sandbox with no network."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import clipper


def make(ctx):
    """The `run` tool, for the agent working in `ctx` (agent.Context)."""
    clip = clipper(ctx)

    @beta_tool
    def run(command: str) -> str:
        """Run a shell command in /work, the project, in a sandbox with no network.

        Each command runs in a fresh container that stops when the command ends, taking anything left
        running in the background (`&`, `nohup`) with it: run builds in the foreground. The time a command
        may take is generous (an hour unless this writer set it otherwise), and a full `lake build` fits.

        Args:
            command: The command, for example `lake build` or `lake env lean PhyslibFrontier/Basic.lean`.
        """
        result = ctx.sandbox.run(command)
        return clip(f"Exit code {result.code}.\n{result.output}")

    return run
