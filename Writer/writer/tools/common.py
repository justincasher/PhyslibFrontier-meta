"""What the agent's tools share: trimming long output, refusing edits the task doesn't allow, and the change's size."""

from __future__ import annotations

from workspace import PathError


def clipper(ctx):
    """`clip(text)` for the agent in `ctx`: at most ctx.output_characters, the end kept."""
    def clip(text: str) -> str:
        limit = ctx.output_characters
        return text if len(text) <= limit else f"[first {len(text) - limit} characters cut]\n" + text[-limit:]
    return clip


def writer(ctx):
    """`writable(path)` for the agent in `ctx`: the path in the project, if the task may change it, or PathError."""
    ws = ctx.workspace
    def writable(path: str):
        target = ws.path(path)
        relative = ws.relative(target)
        if not ctx.may_change(relative):
            raise PathError(f"Your task may not change `{relative}`.")
        return target
    return writable


# A change's size: about 500 lines added at most, as a rough limit. Not enforced: `CI-check` reports it, and
# past this asks the agent to leave the rest for the next change (a clean-up may need to go over).
SIZE_AIM = 500


def size_note(added: int, deleted: int) -> str:
    """What `CI-check` says about the change's size."""
    note = f"Size: {added} lines added, {deleted} deleted (the scratchpad not counted)."
    if added > SIZE_AIM:
        note += (f" That is more than about {SIZE_AIM}, the rough upper limit for a change. Finish the part that "
                 f"is complete, leave the rest out, and put it in the scratchpad's next steps (or, without a "
                 f"scratchpad, in your description). Go over only if the change can't sensibly be split, for "
                 f"example a clean-up that moves code, and then say why in your description.")
    return note
