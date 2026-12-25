"""The agent's `update_dependencies` tool: run `lake update`, with network access, and update lake-manifest.json."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import clipper


def make(ctx):
    """The `update_dependencies` tool, for the agent working in `ctx` (agent.Context)."""
    clip = clipper(ctx)

    @beta_tool
    def update_dependencies(package: str = "") -> str:
        """Run `lake update`, with network access, and update lake-manifest.json.

        Only lean-toolchain, lakefile.toml and lake-manifest.json are present while
        it runs. The result lists the toolchain each package asks for; set
        lean-toolchain to match Physlib's. The next command downloads the new
        dependencies, which can take a long time.

        Args:
            package: The package to update, or empty for all.
        """
        try:
            result = ctx.sandbox.update_dependencies(package)
        except Exception as error:  # noqa: BLE001 - reported to the agent
            return f"Error: {error}"
        return clip(f"Exit code {result.code}.\n{result.output}")

    return update_dependencies
