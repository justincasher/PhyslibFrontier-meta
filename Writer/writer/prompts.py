"""The writer's prompts: the text the agent is given, kept as files in Writer/prompts/, so that whoever works on
what the agent is told finds it all in one place (see Writer/prompts/README.md).

`text(name)` gives a prompt file's text exactly as the code used it, without the one final newline a file ends with.
The task prompts (Writer/prompts/tasks/) are read by main.py through tasks.toml's `prompt`.
"""

from __future__ import annotations

from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "prompts"


def text(name: str) -> str:
    """The text of Writer/prompts/<name>, without its final newline."""
    return (FOLDER / name).read_text(encoding="utf-8").removesuffix("\n")
