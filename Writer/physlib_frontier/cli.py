"""physlib-frontier: run the PhyslibFrontier writer, kept up to date automatically.

Install it once, then put your Claude subscription to work:

    uv tool install git+https://github.com/physlib-community/PhyslibFrontier-meta#subdirectory=Writer
    physlib-frontier work --loop

This command is only a launcher. It keeps a clone of the PhyslibFrontier-meta
repository in ~/.physlib-frontier (PHYSLIB_FRONTIER_HOME), brings it up to date
from `main` every time it runs, the same way the Core, Arena and reviewer
servers update themselves, then runs the writer from that clone
(Writer/write). So the writer, its tasks and the reviewers' rules it works to
are always the latest, without reinstalling anything.

Updates are fast-forward only: if `main` was rewritten, or you edited files in
the clone, it says so and keeps what it has, changing nothing.

Commands it handles itself:
    physlib-frontier setup [...]   set up or change your account (Writer/setup)
    physlib-frontier update        update now and say what changed
Everything else goes to the writer, for example:
    physlib-frontier work          choose a useful task, do it, check it, upload it
    physlib-frontier work --loop   keep going until Ctrl-C
    physlib-frontier doctor        check that everything is in place
    physlib-frontier --help        the writer's full help
"""

from __future__ import annotations

import datetime
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_URL = os.environ.get("PHYSLIB_FRONTIER_REPO_URL",
                          "https://github.com/physlib-community/PhyslibFrontier-meta.git")
BRANCH = os.environ.get("PHYSLIB_FRONTIER_BRANCH", "main")
HOME = Path(os.environ.get("PHYSLIB_FRONTIER_HOME", Path.home() / ".physlib-frontier")).expanduser()
CLONE = HOME / "PhyslibFrontier-meta"
STATE = HOME / "update.json"
# An update that touches these needs the Python packages or the sandbox image refreshed.
REFRESH_PATHS = ("Writer/requirements.txt", "Reviewer/sandbox/")


def say(message: str) -> None:
    print(f"[physlib-frontier] {message}", flush=True)


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    # No credential helpers or prompts: the clone is public and only ever fetched.
    return subprocess.run(["git", "-c", "credential.helper=", "-C", str(CLONE), *args],
                          capture_output=True, text=True, check=check,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def read_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def write_state(**fields) -> None:
    state = {**read_state(), **fields, "checked": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")}
    STATE.write_text(json.dumps(state, indent=1) + "\n")


def ensure_clone() -> None:
    if (CLONE / ".git").exists():
        return
    HOME.mkdir(parents=True, exist_ok=True)
    say(f"Downloading the writer into {CLONE}")
    result = subprocess.run(["git", "-c", "credential.helper=", "clone", "--quiet", "--branch", BRANCH,
                             REPO_URL, str(CLONE)], capture_output=True, text=True,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if result.returncode != 0:
        raise SystemExit(f"Couldn't download {REPO_URL}:\n{result.stderr.strip()}")
    write_state(commit=git("rev-parse", "HEAD").stdout.strip(), result="ok", message="installed",
                needs_refresh=True)


def update(verbose: bool = False) -> None:
    """Fast-forward the clone to the latest `main`, as the servers do. Never overwrites anything."""
    current = git("rev-parse", "HEAD").stdout.strip()
    if git("fetch", "--quiet", "origin", BRANCH, check=False).returncode != 0:
        say("Couldn't check for updates (offline?); carrying on with what's here.")
        write_state(result="failed", message="could not fetch")
        return
    target = git("rev-parse", "FETCH_HEAD").stdout.strip()
    if target == current:
        write_state(commit=current, result="ok", message="up to date")
        if verbose:
            say(f"Up to date ({current[:7]}).")
        return
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        say(f"There are local edits in {CLONE}, so it wasn't updated. Undo them (git -C {CLONE} stash) to get "
            "updates again.")
        write_state(result="failed", message="local edits; not updated")
        return
    if git("merge-base", "--is-ancestor", current, target, check=False).returncode != 0:
        say(f"{BRANCH} was rewritten upstream, so it wasn't updated. A person needs to look at it.")
        write_state(result="failed", message=f"{BRANCH} was rewritten; not updated")
        return
    changed = git("diff", "--name-only", current, target).stdout.splitlines()
    git("merge", "--quiet", "--ff-only", target)
    needs_refresh = read_state().get("needs_refresh", False) or \
        any(path.startswith(prefix) for path in changed for prefix in REFRESH_PATHS)
    write_state(commit=target, result="ok", message="updated", needs_refresh=needs_refresh)
    say(f"Updated the writer: {current[:7]} -> {target[:7]}.")
    if any(path.startswith("Writer/physlib_frontier/") for path in changed):
        say("This command itself has changed too; update it when convenient with: uv tool upgrade physlib-frontier")


def is_set_up() -> bool:
    writer = CLONE / "Writer"
    env = writer / ".env"
    return ((writer / ".venv" / "bin" / "python").exists() and (writer / "secrets" / "gerrit-http-password").is_file()
            and env.is_file() and "GERRIT_USER=" in env.read_text())


def wants_api_key(args: list[str]) -> bool:
    """Whether this run uses the api backend (--agent api), which needs your Anthropic API key."""
    for i, arg in enumerate(args):
        if arg == "--agent=api" or (arg == "--agent" and args[i + 1:i + 2] == ["api"]):
            return True
    return False


# Commands that run no agent, so need none ready.
NO_AGENT = ("", "-h", "--help", "help", "doctor", "list", "questions", "directions", "papers")


def no_agent_ready(command: str, args: list[str]) -> str | None:
    """Before the first setup: if the writer would choose its agent itself and none is ready, what to say (the
    clone's Writer/writer/agents/choice.py, which the writer says too), so that's heard before the setup, not
    after it. None if an agent is ready, or named (--agent, or [agent] backend in writer.toml): the writer
    checks that one itself."""
    if command in NO_AGENT or "--public-key" in args or \
            any(arg == "--agent" or arg.startswith("--agent=") for arg in args):
        return None
    try:
        backend = tomllib.loads((CLONE / "Writer" / "writer.toml").read_text()).get("agent", {}).get("backend", "auto")
    except (OSError, ValueError):
        return None
    path = CLONE / "Writer" / "writer" / "agents" / "choice.py"
    if backend != "auto" or not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("physlib_frontier_agent_choice", path)
    choice = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(choice)
    reviewing = command if command in ("review", "write-review") else None
    found = choice.problems(CLONE / "Writer" / "secrets", choice.REVIEWING if reviewing else choice.WRITING)
    if any(problem is None for problem in found.values()):
        return None
    return choice.none_ready(found, reviewing, launcher=True)


def requirements_hash() -> str:
    path = CLONE / "Writer" / "requirements.txt"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def run_setup(*args: str) -> int:
    # This Python (uv's) is 3.11 or later, even where the system's python3 isn't.
    return subprocess.call([str(CLONE / "Writer" / "setup"), *args], cwd=CLONE,
                           env={**os.environ, "WRITER_PYTHON": sys.executable})


def main() -> int:
    args = sys.argv[1:]
    if not shutil.which("git"):
        raise SystemExit("physlib-frontier needs git. Install it, then run this again.")
    command = args[0] if args else ""
    ensure_clone()
    if os.environ.get("PHYSLIB_FRONTIER_NO_UPDATE") != "1":
        update(verbose=command == "update")
    if command == "update":
        return 0
    if command == "setup":
        return run_setup(*args[1:])
    if command in ("", "-h", "--help", "help"):
        print(__doc__.strip())
        print()
    if not is_set_up():
        if command in ("", "-h", "--help", "help"):
            return 0
        if command == "doctor":
            say("Not set up yet: run `physlib-frontier setup`, or just `physlib-frontier work`, which sets up first.")
            return 1
        missing = no_agent_ready(command, args)
        if missing:
            print(missing, flush=True)
            say("Nothing was set up. Once one of those is ready, run this again.")
            return 1
        api = wants_api_key(args)
        say("First, a one-off setup: your account on the Core server" + (", your Anthropic API key" if api else "")
            + ", then the sandbox.")
        if run_setup(*(["--api"] if api else [])) != 0:
            say("Setup didn't finish. Run `physlib-frontier setup` to carry on.")
            return 1
        write_state(needs_refresh=False, requirements=requirements_hash())
    elif wants_api_key(args) and not (CLONE / "Writer" / "secrets" / "anthropic-api-key").is_file():
        # The first run with --agent api asks for the key, as the first run asks for your account.
        say("First, your Anthropic API key, which --agent api runs on.")
        if run_setup("--api") != 0:
            say("Setup didn't finish. Run `physlib-frontier setup --api` to carry on.")
            return 1
        write_state(needs_refresh=False, requirements=requirements_hash())
    elif read_state().get("needs_refresh") or read_state().get("requirements") != requirements_hash():
        say("Refreshing the writer's packages and sandbox after the update.")
        if run_setup("--refresh") != 0:
            say("Refreshing didn't finish. Run `physlib-frontier setup` to check and repair the writer.")
            return 1
        write_state(needs_refresh=False, requirements=requirements_hash())
    launcher = shutil.which(sys.argv[0]) or os.path.abspath(sys.argv[0])
    env = {**os.environ, "PHYSLIB_FRONTIER_HOME": str(HOME), "PHYSLIB_FRONTIER_LAUNCHER": launcher}
    write = str(CLONE / "Writer" / "write")
    os.execve(write, [write, *args], env)
    return 0  # not reached


if __name__ == "__main__":
    sys.exit(main())
