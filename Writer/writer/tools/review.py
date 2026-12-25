"""The agent's `review` tool: the reviewers' AI checks, the security check and every handbook page."""

from __future__ import annotations

from anthropic import beta_tool

from tools.common import clipper, size_note


def make(ctx):
    """The `review` tool, for the agent working in `ctx` (agent.Context)."""
    clip = clipper(ctx)

    @beta_tool
    def review(title: str, description: str) -> str:
        """Run the reviewers' AI checks on your change as it stands. The first time, every page of the
        review handbooks is scored out of 5, with the security check. After that, it checks that every
        point that review raised is now properly fixed; pages that scored 5 keep their 5. It passes
        only when every page scores 5. The first takes a few minutes; later ones under a minute. It builds
        the change first (`lake build`): a change that doesn't build isn't reviewed, and that doesn't count
        as one of your reviews. Run it before `CI-check`.

        Args:
            title: The commit title you plan to submit.
            description: The commit description you plan to submit.
        """
        report = ctx.review(title.strip(), description.strip())
        if ctx.size:
            report = f"{size_note(*ctx.size())}\n\n{report}"
        return clip(report)

    return review
