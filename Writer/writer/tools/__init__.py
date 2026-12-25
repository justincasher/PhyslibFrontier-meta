"""The agent's tools: one module each, so whoever works on a tool finds it on its own. Every backend gets these and
none of its own (agents/base.py). Each module's `make(ctx)` gives its tool, for the agent working in `ctx`
(agent.Context); `make_tools` gives them all, in the order the model sees them. What a tool's description says
is what the model reads about it: its docstring and arguments.

| Module | Tool | What it does |
| --- | --- | --- |
| `list_files` | `list_files` | List the project's files under a folder, excluding .lake. |
| `read_file` | `read_file` | Read a file of the project, with line numbers. |
| `write_file` | `write_file` | Create or replace a whole file. Prefer edit_file for changes to an existing file. |
| `edit_file` | `edit_file` | Replace one exact piece of text in a file. |
| `search` | `search` | Search the project's files (not .lake) for a regular expression. |
| `run` | `run` | Run a shell command in /work, the project, in a sandbox with no network. |
| `ci_check` | `CI-check` | Run the reviewers' CI: the static security checks, the build, then the other CI scripts. |
| `update_dependencies` | `update_dependencies` | Run `lake update`, with network access, and update lake-manifest.json. |
| `submit` | `submit` | Finish: give the commit's title and description. Call this once, at the end. |
| `review` | `review` | Run the reviewers' AI checks (the security check and every handbook page) on the change. |
| `abandon` | `abandon` | Abandon the change instead of bringing it up to date, when `main` already covers it. |
"""

from __future__ import annotations

from tools import (abandon, ci_check, edit_file, list_files, read_file, review, run, search, submit,
                   update_dependencies, write_file)


def make_tools(ctx) -> list:
    """The tools for the agent working in `ctx`: always the file tools, `run`, `CI-check` and `submit`; `review` when
    the writer reviews (ctx.review); `abandon` when it may abandon the change; `update_dependencies` when the task
    may change lake-manifest.json."""
    tools = [list_files.make(ctx), read_file.make(ctx), write_file.make(ctx), edit_file.make(ctx), search.make(ctx),
             run.make(ctx), ci_check.make(ctx), submit.make(ctx)]
    if ctx.review:
        tools.insert(-1, review.make(ctx))
    if ctx.can_abandon:
        tools.append(abandon.make(ctx))
    if ctx.can_update_dependencies:
        tools.append(update_dependencies.make(ctx))
    return tools
