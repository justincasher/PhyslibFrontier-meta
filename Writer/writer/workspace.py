"""The writer's copy of PhyslibFrontier, and getting a change to the Core server.

The project folder (the workspace) is mounted into the sandbox, so anything in
it may have been written by code the agent ran. So the writer:

- keeps git's own folder outside the workspace and always names it, so a
  `.git` planted in the workspace is never used;
- removes every `.git` from the workspace before a git command reads it, so
  git never takes a folder for a repository of its own (whose settings, such
  as a filter, it would run), and never looks into submodules;
- turns off git hooks and fsmonitor for every git command, and runs git
  without this computer's or your own git settings (such as git-lfs's filters);
- refuses to read or write any path that leads outside the workspace, for
  example through a symlink.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

GIT_SAFETY = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
              "-c", "core.symlinks=true", "-c", "protocol.allow=never",
              "-c", "protocol.https.allow=always", "-c", "protocol.http.allow=always",
              # Don't let a system credential helper (keychain, store) keep the
              # Gerrit password outside Writer/secrets.
              "-c", "credential.helper=",
              # Never look into a repository inside the workspace (it would run with that one's settings).
              "-c", "diff.ignoreSubmodules=all", "-c", "submodule.recurse=false",
              "-c", "status.submoduleSummary=false",
              # Over HTTP/2, a push bigger than git's upload buffer (1 MB) reaches the Core's Gerrit with git's
              # chunked framing still in it, and Gerrit fails it ("RPC failed; HTTP 500"; "Invalid packet line
              # header" in Gerrit's log). Over HTTP/1.1 chunked uploads work, at any size.
              "-c", "http.version=HTTP/1.1"]
# The git commands that read the work tree: before each, any `.git` planted in the workspace is removed.
WORK_TREE_COMMANDS = {"add", "checkout", "cherry-pick", "clean", "commit", "diff", "ls-files", "reset", "status"}
GITLINK = "160000"   # the mode git gives a repository inside the work tree (a submodule)


def git_env(extra: dict | None = None) -> dict:
    """The environment for every git command: no prompts, and none of the system's or your own git settings
    (only the -c settings above and those of the writer's own git folder apply)."""
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            **(extra or {})}


def _subcommand(args: tuple[str, ...]) -> str:
    """The git command in `args`, after any `-c name=value` options."""
    index = 0
    while index < len(args) and args[index] == "-c":
        index += 2
    return args[index] if index < len(args) else ""


def _remove(path: Path) -> None:
    """Remove a file, link or folder, without following links, also from folders made unwritable."""
    if path.is_symlink() or not path.is_dir():
        path.unlink()
        return
    os.chmod(path, 0o700)
    for folder, dirs, _ in os.walk(path):   # top down: each folder is made readable before it is read
        for name in dirs:
            if not os.path.islink(os.path.join(folder, name)):
                os.chmod(os.path.join(folder, name), 0o700)
    shutil.rmtree(path)


ROOT_FILE = "PhyslibFrontier.lean"   # imports every library file, sorted (Reviewer/CI-scripts/40-root-imports)
IDENTITY = ["-c", "user.name=PhyslibFrontier writer", "-c", "user.email=writer@localhost"]
MARKERS = ("<<<<<<< ", ">>>>>>> ")


class PathError(Exception):
    """A path the agent may not read or write."""


def _imports(text: str) -> tuple[dict[str, str], list[str]]:
    """A root file's imports ({module: its line}) and its other lines."""
    imports, rest = {}, []
    for line in text.splitlines():
        words = line.split()
        if words[:1] == ["import"] and len(words) == 2:
            imports[words[1]] = line
        elif words[:2] == ["public", "import"] and len(words) == 3:
            imports[words[2]] = line
        else:
            rest.append(line)
    return imports, rest


def merge_root_imports(base: str, ours: str, theirs: str) -> str | None:
    """The root file with both sides' imports, when the change (`theirs`, made on `base`) only added or
    removed imports in it and `ours` is the latest `main`: main's file, with the imports the change
    added and without those it removed, sorted as CI wants ("Init" first). None if the change also
    edited something else in it, which then needs resolving by hand."""
    base_imports, base_rest = _imports(base)
    our_imports, our_rest = _imports(ours)
    their_imports, their_rest = _imports(theirs)
    if their_rest != base_rest:
        return None
    modules = (set(our_imports) | (set(their_imports) - set(base_imports))) - (set(base_imports) - set(their_imports))
    lines = {**their_imports, **our_imports}
    ordered = [m for m in ("Init",) if m in modules] + sorted(m for m in modules if m != "Init")
    out, placed = [], False
    for line in ours.splitlines():
        words = line.split()
        if (words[:1] == ["import"] and len(words) == 2) or (words[:2] == ["public", "import"] and len(words) == 3):
            if not placed:
                out.extend(lines[m] for m in ordered)
                placed = True
            continue
        out.append(line)
    if not placed:
        out = [lines[m] for m in ordered] + out
    return "\n".join(out) + "\n"


class Workspace:
    def __init__(self, data: Path):
        self.git_dir = data / "git"
        self.root = data / "workspace"
        self.data = data

    def git(self, *args: str, stdin: str | None = None, env: dict | None = None) -> str:
        result = self._run_git(*args, stdin=stdin, env=env)
        if result.returncode != 0:
            raise RuntimeError(f"git {_subcommand(args)} failed: {result.stderr.strip()}")
        return result.stdout

    def _run_git(self, *args: str, stdin: str | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
        if _subcommand(args) in WORK_TREE_COMMANDS:
            self.remove_planted_git()
        return subprocess.run(["git", *GIT_SAFETY, f"--git-dir={self.git_dir}", f"--work-tree={self.root}", *args],
                              input=stdin, capture_output=True, text=True, env=git_env(env))

    def remove_planted_git(self) -> None:
        """Remove every entry named `.git` (a folder, file or link, in any case) from the workspace. Code run
        in the sandbox can write one anywhere, and git would take its folder for a repository of its own and
        run git there, with that repository's settings. The build's `.lake`, which git ignores, is left as
        it is."""
        for folder, dirs, files in os.walk(self.root):
            if Path(folder) == self.root and ".lake" in dirs:
                dirs.remove(".lake")
            for name in [*dirs, *files]:
                if name.lower() == ".git":
                    _remove(Path(folder) / name)
            dirs[:] = [name for name in dirs if name.lower() != ".git"]

    # ------------------------------------------------------------ starting a run

    def reset(self, url: str, branch: str) -> str:
        """Make the workspace exactly the Core server's latest code. Returns its commit."""
        self.root.mkdir(parents=True, exist_ok=True)
        if not (self.git_dir / "HEAD").exists():
            self.git("init", "-q")
        self.git("fetch", "-q", "--no-tags", url, f"+refs/heads/{branch}:refs/remotes/core/{branch}")
        self.git("checkout", "-q", "-f", "--detach", f"core/{branch}")   # removes any `.git` planted first
        # Remove everything git doesn't track, except ignored files such as .lake, the build.
        self.git("clean", "-q", "-ffd")
        return self.git("rev-parse", "HEAD").strip()

    def reset_to_change(self, url: str, branch: str, ref: str) -> tuple[str, str]:
        """Make the workspace exactly a change's latest patch set (ref, e.g. refs/changes/21/21/2).

        Also fetches the branch, for reading questions and directions from it.
        Returns (the patch set's commit, its parent).
        """
        if not re.fullmatch(r"refs/changes/\d{2}/\d+/\d+", ref):
            raise ValueError(f"Not a change ref: {ref}")
        self.reset(url, branch)
        self.git("fetch", "-q", "--no-tags", url, f"+{ref}:refs/remotes/core/change")
        self.git("checkout", "-q", "-f", "--detach", "core/change")
        self.git("clean", "-q", "-ffd")
        head = self.git("rev-parse", "HEAD").strip()
        return head, self.git("rev-parse", "HEAD~1").strip()

    def committed_file(self, rev: str, path: str) -> str | None:
        """A regular file's text as committed at rev, or None. Read through git, so no link is followed."""
        entry = self.git("ls-tree", rev, "--", path).split()
        if len(entry) < 2 or entry[1] != "blob" or entry[0] not in ("100644", "100755"):
            return None
        return self.git("show", f"{rev}:{path}")

    def committed_names(self, rev: str, folder: str) -> list[str]:
        """The names directly inside a committed folder, sorted."""
        listing = self.git("ls-tree", "--name-only", rev, "--", folder.rstrip("/") + "/")
        return sorted(line.rsplit("/", 1)[-1] for line in listing.splitlines() if line)

    def onto(self, head: str, new_base: str) -> tuple[list[str], bool]:
        """Bring a patch set (`head`) up to date: the workspace becomes `new_base` (the latest main) with the
        patch set's own changes applied, uncommitted, as a three-way merge from its parent. Returns the
        files left with conflicts (marked in them for the agent to resolve), and whether a conflict in
        the root file's imports was resolved here."""
        old_base = self.git("rev-parse", f"{head}~1").strip()
        self.git("checkout", "-q", "-f", "--detach", new_base)
        self.git("clean", "-q", "-ffd")
        self._run_git(*IDENTITY, "cherry-pick", "--no-commit", "--allow-empty", head)   # conflicts are expected
        conflicts = sorted(filter(None, self.git("diff", "--name-only", "--diff-filter=U").splitlines()))
        resolved = False
        if ROOT_FILE in conflicts:
            texts = [self.committed_file(rev, ROOT_FILE) for rev in (old_base, new_base, head)]
            merged = merge_root_imports(*texts) if None not in texts else None
            if merged is not None:
                (self.root / ROOT_FILE).write_text(merged)
                conflicts.remove(ROOT_FILE)
                resolved = True
        for leftover in ("CHERRY_PICK_HEAD", "MERGE_MSG"):
            (self.git_dir / leftover).unlink(missing_ok=True)
        self.git("reset", "-q")   # nothing staged: the changes are in the files, as after an agent's work
        return conflicts, resolved

    def marked(self, files: list[str]) -> list[str]:
        """Those of `files` that still hold conflict markers."""
        found = []
        for relative in files:
            path = self.root / relative
            if path.is_file() and not path.is_symlink():
                text = path.read_text(errors="replace")
                if any(line.startswith(MARKERS) for line in text.splitlines()):
                    found.append(relative)
        return found

    def snapshot(self) -> str:
        """The workspace's files as a git tree id (ignored files left out), to tell whether anything changed."""
        index = self.data / "snapshot-index"
        env = {"GIT_INDEX_FILE": str(index)}
        try:
            self.git("read-tree", "HEAD", env=env)
            self.git("add", "-A", ".", env=env)
            return self.git("write-tree", env=env).strip()
        finally:
            index.unlink(missing_ok=True)

    # ------------------------------------------------------------ paths

    def path(self, relative: str) -> Path:
        """The workspace path for `relative`, refusing anything that leads outside it."""
        root = self.root.resolve()
        path = (root / relative.removeprefix("./")).resolve()
        if path != root and root not in path.parents:
            raise PathError(f"`{relative}` is outside the project.")
        if ".git" in path.relative_to(root).parts:
            raise PathError("The writer doesn't let the agent touch `.git`.")
        return path

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root.resolve()).as_posix()

    # ------------------------------------------------------------ what changed

    def changes(self, base: str) -> tuple[list[str], list[str]]:
        """The files changed since `base`: (added or modified, deleted). Refuses a repository inside the
        project (a submodule), which the writer never uploads."""
        self.git("add", "-A", "--intent-to-add", ".")
        try:
            # Submodules listed, to refuse them, but never looked into ("dirty": only the commit each names).
            raw = self.git("diff", "--raw", "--no-renames", "--no-abbrev", "--ignore-submodules=dirty", base)
        finally:
            self.git("reset", "-q")
        changed, deleted = [], []
        for line in raw.splitlines():
            meta, path = line.split("\t", 1)
            old_mode, new_mode, *_, status = meta.lstrip(":").split()
            if GITLINK in (old_mode, new_mode):
                raise PathError(f"`{path}` is a git repository inside the project (a submodule), which the writer "
                                "doesn't upload.")
            (deleted if status == "D" else changed).append(path)
        return sorted(changed), sorted(deleted)

    def line_counts(self, base: str, files: list[str]) -> tuple[int, int]:
        """Lines added and deleted since `base` in these files (new files included)."""
        if not files:
            return 0, 0
        self.git("add", "-A", "--intent-to-add", ".")
        try:
            numstat = self.git("diff", "--numstat", "--no-renames", "--no-ext-diff", "--no-textconv", base, "--", *files)
        finally:
            self.git("reset", "-q")
        added = deleted = 0
        for line in numstat.splitlines():
            a, d, _ = line.split("\t", 2)
            if a != "-":    # "-" for a binary file
                added, deleted = added + int(a), deleted + int(d)
        return added, deleted

    def diff(self, base: str, context: int, files: list[str]) -> str:
        """The change since `base`, in these files, as the reviewers' AI checks read it (new files included)."""
        if not files:
            return ""
        self.git("add", "-A", "--intent-to-add", ".")
        try:
            return self.git("diff", f"-U{context}", "--no-color", "--no-ext-diff", "--no-textconv",
                            "--no-renames", base, "--", *files)
        finally:
            self.git("reset", "-q")

    def prepare_ci_input(self, base: str, dest: Path, task_id: str) -> None:
        """What the reviewer gives the CI scripts: the changed files, the task, and a copy of the code."""
        if dest.exists():
            shutil.rmtree(dest)
        source = dest / "source"
        source.mkdir(parents=True)
        files = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        for relative in filter(None, files):
            src = self.root / relative
            if not (src.exists() or src.is_symlink()):
                continue
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target, follow_symlinks=False)
        changed, _ = self.changes(base)
        (dest / "changed-files.txt").write_text("".join(f"{path}\n" for path in changed))
        (dest / "task.txt").write_text(f"{task_id}\n")
        # For the static security checks (05-static-security): the build files as they were before the change.
        (dest / "base").mkdir()
        for name in ("lakefile.toml", "lean-toolchain"):
            text = self.committed_file(base, name)
            if text is not None:
                (dest / "base" / name).write_text(text)

    # ------------------------------------------------------------ uploading

    def commit(self, files: list[str], message: str, name: str, email: str) -> str:
        """Commit the files on top of HEAD, with a new Change-Id unless the message already has one (a claim's,
        or the change's own, for a new patch set of a change brought up to date with `onto`)."""
        if not files:   # `git add -A --` with no paths would stage everything
            raise ValueError("Nothing to commit: no files were given.")
        if not re.search(r"^Change-Id: I[0-9a-f]{40}$", message, re.MULTILINE):
            message = f"{message.rstrip()}\n\nChange-Id: I{hashlib.sha1(uuid.uuid4().bytes).hexdigest()}"
        self.git("read-tree", "HEAD")   # only `files` change, whatever else was staged
        self.git("add", "-A", "--", *files)
        self.git("-c", f"user.name={name}", "-c", f"user.email={email}",
                 "commit", "-q", "--no-verify", "-F", "-", stdin=f"{message.rstrip()}\n")
        return self.git("rev-parse", "HEAD").strip()

    def amend(self, base: str, files: list[str], message: str, name: str, email: str) -> str:
        """Replace the checked-out patch set with a new one: same parent (`base`), same Change-Id (in message).

        The new patch set is exactly the parent plus `files` as they are now (changed, added or
        deleted), as `changes(base)` lists them. So the staging area starts from the parent, not the
        previous patch set: otherwise what an earlier patch set added and this one deletes, or edited
        and this one puts back as it was, matches the parent, isn't listed, and would be carried over."""
        if not files:   # `git add -A --` with no paths would stage everything
            raise ValueError("Nothing to commit: no files were given.")
        self.git("read-tree", base)
        self.git("add", "-A", "--", *files)
        self.git("-c", f"user.name={name}", "-c", f"user.email={email}",
                 "commit", "-q", "--amend", "--no-verify", "-F", "-", stdin=message.rstrip() + "\n")
        return self.git("rev-parse", "HEAD").strip()

    def push(self, url: str, user: str, password_file: Path, branch: str, ready: bool = False) -> str:
        """Upload HEAD for review (`ready`: also mark a work-in-progress change ready for review).
        The password reaches git through a helper, never a command line."""
        # The branch as it is now, first: git leaves out of the upload only what it knows the Core has, from the
        # branch's latest commit. If that commit merged while the agent worked and git doesn't have it, the upload
        # would carry the project's whole history (over 1 MB by now) instead of just the change. Best effort.
        try:
            self.git("fetch", "-q", "--no-tags", url, f"+refs/heads/{branch}:refs/remotes/core/{branch}")
        except (RuntimeError, subprocess.SubprocessError, OSError):
            pass
        askpass = self.data / "askpass.sh"
        askpass.write_text(f'#!/bin/sh\ncat "{password_file}"\n')
        askpass.chmod(0o700)
        scheme, rest = url.split("://", 1)
        authenticated = f"{scheme}://{user}@{rest}"
        # Not following a redirect, which would take the password to wherever it points.
        result = subprocess.run(
            ["git", *GIT_SAFETY, "-c", "http.followRedirects=false", f"--git-dir={self.git_dir}", "push",
             authenticated, f"HEAD:refs/for/{branch}" + ("%ready" if ready else "")],
            capture_output=True, text=True, env=git_env({"GIT_ASKPASS": str(askpass)}))
        if result.returncode != 0:
            raise RuntimeError(f"Upload failed:\n{result.stderr.strip()}")
        return result.stderr


def allowed(path: str, permissions: list[str], question: str | None = None, direction: str | None = None,
            paper: str | None = None) -> bool:
    """Whether the task's permissions let it change `path`. Same rule as the reviewers' task_allows."""
    for pattern in permissions:
        pattern = pattern.removeprefix("./")
        for placeholder, value in (("<specific-question>", question), ("<specific-direction>", direction),
                                   ("<specific-paper>", paper)):
            if placeholder in pattern:
                if not value:
                    break
                pattern = pattern.replace(placeholder, value)
        else:
            if fnmatch.fnmatchcase(path, pattern):
                return True
    return False
