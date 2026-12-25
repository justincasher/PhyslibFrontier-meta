"""The agent's `CI-check` tool: the reviewers' CI on the project, the build and every CI script."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import clipper, size_note


def make(ctx):
    """The `CI-check` tool, for the agent working in `ctx` (agent.Context)."""
    clip = clipper(ctx)

    @beta_tool(name="CI-check")
    def check(full: bool = False) -> str:
        """Run the reviewers' CI on the project: the static security checks, the build (no warnings allowed),
        then the other CI scripts. After a full run that found failures, it runs again only the scripts that
        failed, with the security checks and the build, so fixing them is quicker. When you think the change is
        ready, run it with full=true: that runs everything, as the reviewers do, and only a full run that passes
        counts. With full=true it still runs what failed first, and the rest only once that passes.

        Args:
            full: Run every CI script, not only those that failed in the last full run.
        """
        report = ctx.check(full=full)
        if ctx.size:
            report = f"{size_note(*ctx.size())}\n\n{report}"
        return clip(report)

    return check
