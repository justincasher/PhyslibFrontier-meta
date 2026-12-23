"""Updating the writer while it runs.

`work --loop`, `review` and `write-review` can run for days, while `main` moves on several times a day. At a
safe point (no agent at work, no review under way), if `main` has moved on, they start again on the latest
version and carry on where they were:

- `work --loop` and `review` start again through the physlib-frontier command, which updates the clone first
  (and refreshes the packages and sandbox when an update needs it). The focused loop (--question, --direction,
  --paper) then finds its change on the Core server and carries on with it; nothing else needs keeping.
- Under `write-review`, the writer and the reviewer half are separate processes, and only write-review
  updates the clone: one of them that wants to start again exits with UPDATE_EXIT, and write-review updates
  the clone, then starts it again (never two updates at once).

Without the physlib-frontier command (running ./Writer/write from a clone of your own) nothing restarts:
update that clone yourself.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

UPDATE_EXIT = 76                               # "start me again on the latest version" (to write-review)
SUPERVISED = "PHYSLIB_FRONTIER_SUPERVISED"     # set for write-review's writer and reviewer half
CHECK_EVERY = 10 * 60                          # how often a safe point looks for a newer version
BRANCH = os.environ.get("PHYSLIB_FRONTIER_BRANCH", "main")


class Restart(BaseException):
    """Raised at a safe point when a newer version is out: everything unwinds (claims are given back, locks
    released), then `restart` starts again. A BaseException, so no `except Exception` catches it on the way."""


def launcher() -> str | None:
    """The physlib-frontier command this was started through, if any."""
    path = os.environ.get("PHYSLIB_FRONTIER_LAUNCHER")
    return path if path and os.path.isfile(path) and os.access(path, os.X_OK) else None


def supervised() -> bool:
    return os.environ.get(SUPERVISED) == "1"


def can_update() -> bool:
    return launcher() is not None


def _git(meta: Path, *args: str) -> subprocess.CompletedProcess:
    # No optional locks: `git status` here must never hold the index lock while write-review updates the clone.
    return subprocess.run(["git", "--no-optional-locks", "-c", "credential.helper=", "-C", str(meta), *args],
                          capture_output=True,
                          text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=120)


def behind(meta: Path) -> bool:
    """Whether `main` has moved on from this clone, and the clone can simply be brought up to it (nothing
    edited, nothing rewritten). False if that can't be checked (offline, say): carry on with what's here."""
    try:
        if _git(meta, "fetch", "--quiet", "origin", BRANCH).returncode != 0:
            return False
        head = _git(meta, "rev-parse", "HEAD").stdout.strip()
        latest = _git(meta, "rev-parse", "FETCH_HEAD").stdout.strip()
        if not head or not latest or head == latest:
            return False
        if _git(meta, "status", "--porcelain", "--untracked-files=no").stdout.strip():
            return False
        return _git(meta, "merge-base", "--is-ancestor", head, latest).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


_checked = [0.0]


def check(meta: Path, log, now: bool = False) -> None:
    """A safe point: if a newer version is out (looked for at most every CHECK_EVERY, or `now`), raise Restart."""
    if not can_update() or (not now and time.monotonic() - _checked[0] < CHECK_EVERY):
        return
    _checked[0] = time.monotonic()
    if behind(meta):
        log("\nA newer version of the writer is out: starting again on it, carrying on where this left off.")
        raise Restart()


def restart(argv: list[str]) -> int:
    """Start again on the latest version, once everything has unwound: under write-review, by asking it to
    (UPDATE_EXIT); otherwise through the physlib-frontier command, which updates first. Returns only the exit
    code for write-review."""
    if supervised():
        return UPDATE_EXIT
    path = launcher()
    os.execv(path, [path, *argv])
    return 0  # not reached
