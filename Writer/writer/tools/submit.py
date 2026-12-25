"""The agent's `submit` tool: finish, giving the commit's title and description."""

from __future__ import annotations

from anthropic import beta_tool


def make(ctx):
    """The `submit` tool, for the agent working in `ctx` (agent.Context)."""

    @beta_tool
    def submit(title: str, description: str) -> str:
        """Finish: give the commit's title and description. Call this once, at the end.

        Args:
            title: One line, at most 72 characters, saying what the change does.
            description: What changed and why, for the reviewers. If you made no change, why not.
        """
        ctx.submission = {"title": title.strip(), "description": description.strip()}
        return "Submitted. Stop now."

    return submit
