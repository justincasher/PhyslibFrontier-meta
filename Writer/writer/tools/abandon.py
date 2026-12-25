"""The agent's `abandon` tool: abandon the change instead of bringing it up to date."""

from __future__ import annotations

from anthropic import beta_tool


def make(ctx):
    """The `abandon` tool, for the agent working in `ctx` (agent.Context)."""

    @beta_tool
    def abandon(reason: str) -> str:
        """Abandon this change instead of bringing it up to date. Only when the conflicts show that the
        latest main already does much of what the change did, or makes it pointless, so resolving them
        would leave little worth reviewing. Call it instead of submit, once, at the end.

        Args:
            reason: Why, for the change's log: what on main covers the change, or makes it pointless.
        """
        ctx.submission = {"abandon": reason.strip(), "title": "", "description": reason.strip()}
        return "The change will be abandoned. Stop now."

    return abandon
