"""Fetch a change, check its dependencies, and run its CI in the sandbox.

The change's code only ever runs in sandbox containers: gVisor, no
secrets, no access to Docker, and no network apart from the dependency
download, which never sees the change's Lean code. Where the server has it,
gVisor runs on KVM (the runtime runsc-kvm, which server/setup registers): the
same sandbox, with system calls and memory faults handled by the processor's
virtualization hardware, which makes Lean's loading of Mathlib several times
faster.

This process holds the secrets and the Docker socket, so it treats the
change as hostile data. It reads files only through git, never from the
unpacked checkout (the change could make any file a symlink to a secret),
and unpacks the checkout with tarfile's "data" filter, which refuses
links that point outside it.
"""

from __future__ import annotations

import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

REPO = Path("/data/repo")
CHECKOUT = Path("/checkout")        # volume <prefix>_checkout, mounted at /work in the sandbox
PREP = Path("/prep")                # volume <prefix>_prep, the dependency download's working folder
CI_INPUT = Path("/ci-input")        # volume <prefix>_ci-input, read-only input for the CI scripts
CI_SCRIPTS = Path("/reviewer/CI-scripts")
RUNNER = 1000                       # uid and gid of the sandbox user
LAKE_CACHE = "/tmp/lake-cache"      # Lake's cache in every step's sandbox (see _step)
DEPS_LABEL = "physlib-reviewer.dependencies"
NAME_CHARS = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
ANSI_CODES = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class DependencyError(Exception):
    """The change's toolchain or dependencies come from a source that isn't allowed."""


class InfraError(RuntimeError):
    """A problem on the reviewer's side (Docker, the server's disk, the dependency download, Gerrit, the
    AI provider), not the change's: the review is tried again later, and the change is never voted on
    for it. Its message is the reviewer's own words, fit to post."""


# Below this much free disk, "No space left on device" in a step's output is the server's problem.
LOW_DISK_BYTES = 10 * 2**30


_STATIC_CHECKS = None


def static_checks():
    """CI-scripts/lib/static_checks.py, the static security checks `05-static-security` runs, loaded from
    the reviewer's own CI-scripts (mounted at /reviewer/CI-scripts, or beside this folder in a checkout).
    The reviewer also runs them itself, before the AI security check and before any download."""
    global _STATIC_CHECKS
    if _STATIC_CHECKS is None:
        for path in (CI_SCRIPTS / "lib" / "static_checks.py",
                     Path(__file__).resolve().parent.parent / "CI-scripts" / "lib" / "static_checks.py"):
            if path.is_file():
                spec = importlib.util.spec_from_file_location("static_checks", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                _STATIC_CHECKS = module
                break
        else:
            raise RuntimeError("CI-scripts/lib/static_checks.py is missing")
    return _STATIC_CHECKS


@dataclass
class Step:
    name: str
    passed: bool
    timed_out: bool
    log_tail: str


def run(*cmd: str) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def clear(folder: Path) -> None:
    """Delete everything in a folder, without following symlinks."""
    for child in folder.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def give_to_runner(folder: Path) -> None:
    os.lchown(folder, RUNNER, RUNNER)
    for root, dirs, files in os.walk(folder):
        for name in dirs + files:
            os.lchown(os.path.join(root, name), RUNNER, RUNNER)


# ---------------------------------------------------------------- git

class Repo:
    """A bare clone of the project, holding each fetched patch set."""

    def __init__(self, fetch_url: str, branch: str = "main"):
        self.fetch_url = fetch_url
        self.branch = branch
        if not (REPO / "HEAD").exists():
            REPO.mkdir(parents=True, exist_ok=True)
            run("git", "init", "--bare", "-q", str(REPO))

    def git(self, *args: str) -> bytes:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run(["git", "-C", str(REPO), *args], check=True,
                              capture_output=True, env=env).stdout

    def fetch_branch(self) -> str:
        """Fetch the target branch alone; returns its latest commit."""
        self.git("fetch", "-q", "--no-tags", self.fetch_url, f"+refs/heads/{self.branch}:refs/review-base/{self.branch}")
        return self.git("rev-parse", f"refs/review-base/{self.branch}").decode().strip()

    def fetch(self, ref: str, number: int) -> None:
        self.git("fetch", "-q", "--no-tags", self.fetch_url, f"+{ref}:refs/review/{number}",
                 f"+refs/heads/{self.branch}:refs/review-base/{self.branch}")

    def tip(self) -> str:
        """The target branch's latest commit, as last fetched."""
        return self.git("rev-parse", f"refs/review-base/{self.branch}").decode().strip()

    def base(self, rev: str) -> str:
        """Where the change leaves the target branch.

        Everything after this commit is unreviewed, including any changes the
        patch set is stacked on, so diffs and lists of changed files start here
        rather than at the parent commit.
        """
        return self.git("merge-base", f"refs/review-base/{self.branch}", rev).decode().strip()

    def entry(self, rev: str, path: str) -> tuple[str, bytes | None] | None:
        """A path's mode at rev and, for a file or symbolic link, its bytes; None if it doesn't exist."""
        entry = self.git("ls-tree", rev, "--", path).decode().split()
        if not entry:
            return None
        mode, kind, oid = entry[0], entry[1], entry[2]
        return mode, (self.git("cat-file", "blob", oid) if kind == "blob" else None)

    def file(self, rev: str, path: str) -> str | None:
        """A file's contents at rev, or None if it doesn't exist. Only regular files are read."""
        entry = self.git("ls-tree", rev, "--", path).decode().split()
        if not entry:
            return None
        mode, kind = entry[0], entry[1]
        if kind != "blob" or mode not in ("100644", "100755"):
            raise DependencyError(f"`{path}` must be a regular file.")
        return self.git("show", f"{rev}:{path}").decode()

    def conflicts(self, rev: str) -> list[str]:
        """The files in which `rev` conflicts with the target branch as last fetched, if any."""
        result = subprocess.run(["git", "-C", str(REPO), "merge-tree", "--write-tree", "--name-only", "--no-messages",
                                 f"refs/review-base/{self.branch}", rev], capture_output=True, text=True,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if result.returncode not in (0, 1):
            raise subprocess.CalledProcessError(result.returncode, "git merge-tree")
        return [line for line in result.stdout.splitlines()[1:] if line.strip()]

    def merged(self, rev: str, message: str) -> str | None:
        """A merge commit of `rev` into the target branch as last fetched, as Gerrit makes one when it
        submits a change made on an older branch, or None if they conflict. It stays in this clone, for
        building the two together before submitting (main.py's _builds_on_main)."""
        result = subprocess.run(["git", "-C", str(REPO), "merge-tree", "--write-tree", "--no-messages",
                                 f"refs/review-base/{self.branch}", rev], capture_output=True, text=True,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if result.returncode == 1:
            return None
        if result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, "git merge-tree")
        tree = result.stdout.split()[0]
        return self.git("-c", "user.name=PhyslibFrontier reviewer", "-c", "user.email=reviewer@localhost",
                        "commit-tree", tree, "-p", self.tip(), "-p", rev, "-m", message or "merge").decode().strip()

    def diff(self, rev: str, context: int) -> str:
        return self.git("diff", "--no-renames", f"-U{context}", "--no-color", "--no-ext-diff", "--no-textconv",
                        self.base(rev), rev).decode(errors="replace")

    def changed_files(self, rev: str, include_deleted: bool = True) -> list[str]:
        # --no-renames: a renamed file is its old path deleted and its new path added, and both
        # must be allowed by the change's task. Otherwise git reports only the new path, and a
        # change could move a file it may not touch (a question, say) into a folder it may.
        only = [] if include_deleted else ["--diff-filter=d"]
        return self.git("diff", "--name-only", "--no-renames", *only, self.base(rev), rev
                        ).decode(errors="replace").splitlines()

    def write_ci_input(self, rev: str, task_id: str | None = None) -> None:
        """Give the CI scripts the files the change adds or modifies, its task, and a copy of its code.

        The copy is mounted read-only, so the scripts lint the code as committed
        even if the build modified /work.
        """
        source = CI_INPUT / "source"
        source.mkdir(exist_ok=True)
        self.export(rev, source)
        (CI_INPUT / "changed-files.txt").write_text(
            "".join(f"{path}\n" for path in self.changed_files(rev, include_deleted=False)))
        (CI_INPUT / "task.txt").write_text(f"{task_id or ''}\n")
        # For the static security checks: the build files as they were before the change, and its message.
        base = CI_INPUT / "base"
        if base.exists():
            clear(base)
        else:
            base.mkdir()
        for name in ("lakefile.toml", "lean-toolchain"):
            try:
                text = self.file(self.base(rev), name)
            except DependencyError:
                text = None
            if text is not None:
                (base / name).write_text(text)
        (CI_INPUT / "commit-message.txt").write_text(self.git("log", "-1", "--format=%B", rev).decode(errors="replace"))

    def export(self, rev: str, dest: Path) -> None:
        """Unpack the code at rev into dest, replacing what was there."""
        archive = self.git("archive", "--format=tar", rev)
        clear(dest)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(dest, filter="data")
        (dest / ".lake").mkdir(exist_ok=True)
        give_to_runner(dest)


# ---------------------------------------------------------------- dependency check

def _allowed(value: str, prefixes: list[str]) -> bool:
    for prefix in prefixes:
        rest = value.removeprefix(prefix)
        if rest != value and NAME_CHARS.fullmatch(rest) and ".." not in rest:
            return True
    return False


DEPENDENCY_FILES = ("lean-toolchain", "lakefile.toml", "lake-manifest.json")
RELEASED_TOOLCHAIN = re.compile(r"v\d+\.\d+\.\d+(-rc\d+)?")


def dependency_files(repo: Repo, rev: str, deps: dict) -> dict[str, str]:
    """Check the change's toolchain and dependencies, and return the three files that pin them.

    Also refuses build settings in `lakefile.toml` that differ from the target branch where the change
    starts (the same rule as `05-static-security`), so nothing it couldn't pass there reaches the
    download, which has network access."""
    if repo.file(rev, "lakefile.lean") is not None:
        raise DependencyError("`lakefile.lean` isn't allowed: use `lakefile.toml`, which can't run code.")
    files = {}
    for name in DEPENDENCY_FILES:
        content = repo.file(rev, name)
        if content is None:
            raise DependencyError(f"`{name}` is missing.")
        files[name] = content
    check_dependency_files(files, deps)
    found = static_checks().build_settings(repo.file(repo.base(rev), "lakefile.toml"), files["lakefile.toml"])
    if found:
        raise DependencyError(found[0])
    return files


def _same_repository(a: str, b: str) -> bool:
    """Whether two git URLs name the same repository ("…/physlib.git" and "…/physlib/" do)."""
    clean = lambda url: url.strip().rstrip("/").removesuffix(".git").lower()  # noqa: E731
    return clean(a) == clean(b)


GITHUB_REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?")
COMMIT = re.compile(r"[0-9a-f]{40}")


def _github_json(url: str) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "physlib-frontier-reviewer"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise RuntimeError(f"GitHub answered {error.code}; trying again later.") from None
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
        raise RuntimeError(f"Couldn't read from GitHub ({type(error).__name__}); trying again later.") from None


def check_revisions_upstream(manifest_text: str, fetch=_github_json) -> None:
    """Every package must be pinned to a commit already on its repository's default branch.

    The allowed sources are whole GitHub organisations, whose branches and pull
    requests (including commits from forks, which GitHub also serves through
    the upstream repository) hold code nobody has reviewed. The download step
    runs that code with network access, so only code that upstream has
    already merged is accepted. Runs in the reviewer, never in the sandbox.
    """
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as error:
        raise DependencyError(f"`lake-manifest.json` doesn't parse: {error}") from None
    for package in manifest.get("packages", []):
        name, url, rev = package.get("name", "?"), package.get("url", ""), package.get("rev", "")
        match = GITHUB_REPO.fullmatch(url)
        if not match or not COMMIT.fullmatch(rev):
            raise DependencyError(f"Package `{name}` must pin a full commit hash of a GitHub repository.")
        owner, repo = match.groups()
        branch = fetch(f"https://api.github.com/repos/{owner}/{repo}").get("default_branch")
        if not branch:
            raise DependencyError(f"Package `{name}`: the repository {owner}/{repo} wasn't found on GitHub.")
        compare = fetch(f"https://api.github.com/repos/{owner}/{repo}/compare/{rev}..."
                        f"{urllib.parse.quote(branch, safe='')}?per_page=1")
        # "ahead" or "identical": the default branch contains the pinned commit.
        if compare.get("status") not in ("ahead", "identical"):
            raise DependencyError(f"Package `{name}` is pinned to {rev[:12]}, which isn't on the `{branch}` branch "
                                  f"of {owner}/{repo}. Only commits upstream has merged are allowed.")


def check_dependency_files(files: dict[str, str], deps: dict) -> None:
    """Check that the three files name only allowed sources. Also used by the Writer."""
    toolchain = files["lean-toolchain"].strip()
    if not _allowed(toolchain, deps["toolchains"]):
        raise DependencyError(f"The toolchain `{toolchain[:100]}` isn't from an allowed source.")
    # Released versions only: no pr-release or nightly builds, which anyone
    # can cause to exist.
    if not RELEASED_TOOLCHAIN.fullmatch(toolchain.split(":", 1)[-1]):
        raise DependencyError(f"The toolchain `{toolchain[:100]}` isn't a released Lean version (like v4.36.0).")

    try:
        lakefile = tomllib.loads(files["lakefile.toml"])
    except tomllib.TOMLDecodeError as error:
        raise DependencyError(f"`lakefile.toml` doesn't parse: {error}") from None
    for require in lakefile.get("require", []):
        name = require.get("name", "?")
        if "path" in require:
            raise DependencyError(f"Dependency `{name}` is a local path, which isn't allowed.")
        if "git" in require:
            if not isinstance(require["git"], str) or not _allowed(require["git"], deps["package_urls"]):
                raise DependencyError(f"Dependency `{name}` isn't from an allowed source.")
        elif require.get("scope") not in deps["scopes"]:
            raise DependencyError(f"Dependency `{name}` isn't from an allowed Reservoir scope.")

    try:
        manifest = json.loads(files["lake-manifest.json"])
    except json.JSONDecodeError as error:
        raise DependencyError(f"`lake-manifest.json` doesn't parse: {error}") from None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("packages", []), list):
        raise DependencyError("`lake-manifest.json` must be one JSON object with a list of `packages`.")
    # Lake keeps the packages where these say: they must be its defaults, inside the checkout.
    for key, default in (("packagesDir", ".lake/packages"), ("lakeDir", ".lake")):
        if manifest.get(key) not in (None, default):
            raise DependencyError(f"`lake-manifest.json` sets `{key}`, which must be `{default}` if given.")
    for key in ("packagesDir", "lakeDir"):
        if key in lakefile:
            raise DependencyError(f"`lakefile.toml` sets `{key}`, which a change may not set.")
    packages = {}
    for package in manifest.get("packages", []):
        name = package.get("name", "?") if isinstance(package, dict) else "?"
        if not isinstance(package, dict) or package.get("type") != "git" \
                or not _allowed(package.get("url", ""), deps["package_urls"]):
            raise DependencyError(f"Package `{name}` in `lake-manifest.json` isn't from an allowed source.")
        packages[name] = package
    # Each package the lakefile requires is pinned by the manifest entry of the same name, from the same
    # place, and the manifest pins nothing directly that the lakefile doesn't require.
    required = set()
    for require in lakefile.get("require", []):
        name = require.get("name", "?")
        required.add(name)
        package = packages.get(name)
        if package is None or package.get("inherited"):
            raise DependencyError(f"Dependency `{name}` in `lakefile.toml` has no entry of its own in `lake-manifest.json`.")
        if "git" in require and not _same_repository(require["git"], package.get("url", "")):
            raise DependencyError(f"Dependency `{name}`: `lakefile.toml` and `lake-manifest.json` name different "
                                  "repositories.")
        if "scope" in require and package.get("scope") != require["scope"]:
            raise DependencyError(f"Dependency `{name}`: `lakefile.toml` and `lake-manifest.json` name different scopes.")
        if "rev" in require and require["rev"] not in (package.get("inputRev"), package.get("rev")):
            raise DependencyError(f"Dependency `{name}`: the `rev` in `lakefile.toml` isn't the one `lake-manifest.json` "
                                  "was made from. Run `lake update` and commit both.")
    for name, package in packages.items():
        if package.get("inherited") is False and name not in required:
            raise DependencyError(f"Package `{name}` is in `lake-manifest.json` but `lakefile.toml` doesn't require it.")


def dependency_key(files: dict[str, str], command: list[str]) -> str:
    """Names one set of downloaded dependencies: the three dependency files, and the command that
    downloads them, so a new command (fetching another library, say) downloads afresh."""
    digest = hashlib.sha256(json.dumps(command).encode() + b"\0")
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + files[name].encode() + b"\0")
    return digest.hexdigest()[:16]


# ---------------------------------------------------------------- sandbox

class Sandbox:
    def __init__(self, cfg: dict, image: str, runtime: str, prefix: str, host_ci_scripts: str):
        self.cfg = cfg
        self.image = image
        self.runtime = runtime
        self.prefix = prefix
        self.host_ci_scripts = host_ci_scripts
        self.elan = f"{prefix}_elan"        # toolchains, shared by every build, written only by the download
        # The build output of the target branch as last built (build_main), which a change's build starts
        # from: written only from building merged code, never from a change's build.
        self.main_build = f"{prefix}-main-build"

    def ensure_ready(self) -> None:
        try:
            run("docker", "image", "inspect", self.image)
        except subprocess.CalledProcessError:
            raise SystemExit(f"The sandbox image {self.image} is missing. Run ./Reviewer/server/setup.") from None
        # A restart (such as an update) kills the docker client of a step that was running, but not its
        # container, which would carry on writing to the volumes the next review uses. Stop any such leftovers.
        leftovers = run("docker", "ps", "-aq", "--filter", f"name=^{self.prefix}-step-").split()
        if leftovers:
            subprocess.run(["docker", "rm", "-f", *leftovers], capture_output=True)
        run("docker", "volume", "create", self.elan)
        self._give_volume_to_runner(self.elan)

    def _give_volume_to_runner(self, volume: str) -> None:
        run("docker", "run", "--rm", "--user", "0", "--network", "none",
            "--mount", f"type=volume,src={volume},dst=/v", self.image, "chown", f"{RUNNER}:{RUNNER}", "/v")

    def _step(self, name: str, command: list[str], *, mounts: list[str], network: str,
              workdir: str, timeout_minutes: int, log: Path, runtime: str | None = None) -> Step:
        ci = self.cfg["ci"]
        container = f"{self.prefix}-step-{uuid.uuid4().hex[:12]}"
        args = ["docker", "run", "--rm", "--name", container, "--runtime", runtime or self.runtime,
                "--user", f"{RUNNER}:{RUNNER}", "--read-only", "--tmpfs", "/tmp:size=4g",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                "--cpus", str(ci["cpus"]), "--memory", ci["memory"], "--pids-limit", str(ci["pids"]),
                # Unpacking Mathlib's and Physlib's caches opens thousands of files at once. While they
                # download, their archives and Lake's cache use about 1 GB of /tmp (held in memory).
                "--ulimit", "nofile=65536:65536",
                "--network", network, "-e", "HOME=/tmp", "-e", "ELAN_HOME=/elan",
                # Lake's cache in /tmp, not in the toolchain under /elan (its default): Lake (from Lean
                # 4.37) saves into it with a rename gVisor only allows on /tmp, and /elan is read-only
                # in CI. Nothing needs it after a step: the download step leaves Physlib's files built.
                "-e", f"LAKE_CACHE_DIR={LAKE_CACHE}", "-w", workdir]
        for mount in mounts:
            args += ["--mount", mount]
        args += [self.image, "timeout", f"{timeout_minutes}m", *command]

        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("wb") as out:
            try:
                code = subprocess.run(args, stdout=out, stderr=subprocess.STDOUT,
                                      timeout=timeout_minutes * 60 + 300).returncode
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", container], capture_output=True)
                code = 124
        tail = _tail(log, ci["log_lines"])
        # Docker exits 125 when it couldn't run the container at all (its own message starts "docker:").
        if code == 125 and "docker:" in tail:
            raise InfraError(f"Docker couldn't run the `{name}` step")
        # A full disk is the server's problem, unless it is the step's own /tmp that filled up.
        if code != 0 and "No space left on device" in tail and shutil.disk_usage(log.parent).free < LOW_DISK_BYTES:
            raise InfraError(f"the reviewer server ran out of disk space in the `{name}` step")
        return Step(name, code == 0, code == 124, tail)

    def dependencies(self, key: str, files: dict[str, str], ready: list[str], log: Path) -> tuple[str, Step | None]:
        """The volume holding the packages for this dependency set, downloading them if needed.

        Returns the volume and, if a download ran and failed, that step.
        """
        volume = f"{self.prefix}-deps-{key}"
        if key in ready:
            return volume, None
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)
        run("docker", "volume", "create", "--label", f"{DEPS_LABEL}={self.prefix}", volume)
        self._give_volume_to_runner(volume)

        clear(PREP)
        for name, content in files.items():
            (PREP / name).write_text(content)
        (PREP / ".lake").mkdir()
        give_to_runner(PREP)

        deps = self.cfg["dependencies"]
        step = self._step("download dependencies", deps["command"], network="bridge", workdir="/prep",
                          timeout_minutes=deps["timeout_minutes"], log=log, mounts=[
                              f"type=volume,src={self.prefix}_prep,dst=/prep",
                              f"type=volume,src={volume},dst=/prep/.lake/packages",
                              f"type=volume,src={self.elan},dst=/elan",
                          ])
        if not step.passed:
            subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)
            return volume, step
        return volume, None

    def remove_dependencies(self, keys: list[str]) -> None:
        for key in keys:
            subprocess.run(["docker", "volume", "rm", "-f", f"{self.prefix}-deps-{key}"], capture_output=True)

    def _build(self, deps_volume: str, log_dir: Path, main_build: bool) -> list[Step]:
        """Copy the packages (and with `main_build`, the target branch's last build output) into the
        checkout, then build it in the sandbox."""
        ci = self.cfg["ci"]
        work = f"type=volume,src={self.prefix}_checkout,dst=/work"
        elan = f"type=volume,src={self.elan},dst=/elan,readonly"
        # Each build gets its own copy of the packages, so a change can't tamper with the copy the
        # next change builds against. The copy runs before any of the change's code, in an ordinary
        # container rather than gVisor: under gVisor copying Mathlib's 170,000 files takes about 7.5
        # minutes, and about 20 s without it. It only copies trusted files from the read-only
        # dependencies volume, into a .lake made afresh (whatever the change put at .lake is deleted
        # first, so nothing of the change's is followed or used); the build itself runs under gVisor.
        copy = "rm -rf /work/.lake && mkdir -p /work/.lake/packages && cp -a /deps/. /work/.lake/packages/"
        mounts = [work, f"type=volume,src={deps_volume},dst=/deps,readonly"]
        if main_build:
            # The target branch's build output, as a head start: Lake rebuilds every module whose source
            # or imports differ from what that output was built from, and reuses the rest.
            copy += " && mkdir -p /work/.lake/build && cp -a /main-build/. /work/.lake/build/"
            mounts.append(f"type=volume,src={self.main_build},dst=/main-build,readonly")
        steps = [self._step("packages", ["sh", "-c", copy], network="none", workdir="/work", runtime="runc",
                            timeout_minutes=ci["build_timeout_minutes"], log=log_dir / "packages.log",
                            mounts=mounts)]
        if not steps[-1].passed:
            return steps
        steps.append(self._step("build", ci["build_command"], network="none", workdir="/work",
                                timeout_minutes=ci["build_timeout_minutes"], log=log_dir / "build.log",
                                mounts=[work, elan]))
        return steps

    def build_main(self, deps_volume: str, log_dir: Path, main_build: bool) -> bool:
        """Build the target branch, already exported to the checkout by the caller, in the sandbox, as a
        change is built, and keep its build output (.lake/build) for changes to start from. Only merged
        code is built here, so the output is as trustworthy as that code; a change's build output is
        never kept. The kept output is replaced only once the new build has passed."""
        steps = self._build(deps_volume, log_dir, main_build)
        if not all(step.passed for step in steps):
            return False
        subprocess.run(["docker", "volume", "rm", "-f", self.main_build], capture_output=True)
        run("docker", "volume", "create", self.main_build)
        self._give_volume_to_runner(self.main_build)
        keep = self._step("keep the build", ["sh", "-c", "cp -a /work/.lake/build/. /main-build/"], network="none",
                          workdir="/work", runtime="runc", timeout_minutes=30, log=log_dir / "keep.log", mounts=[
                              f"type=volume,src={self.prefix}_checkout,dst=/work,readonly",
                              f"type=volume,src={self.main_build},dst=/main-build"])
        if not keep.passed:
            subprocess.run(["docker", "volume", "rm", "-f", self.main_build], capture_output=True)
        return keep.passed

    def ci(self, deps_volume: str, log_dir: Path, main_build: bool = False) -> list[Step]:
        """The CI scripts whose names start with `0` (the static security checks), then, if they all pass,
        the build (with `main_build`, starting from the target branch's build output), then every other CI
        script, even after one fails: up to `script_parallel` at once, each in its own container, since
        they only read the checkout. The steps come back in that order."""
        ci = self.cfg["ci"]
        work = f"type=volume,src={self.prefix}_checkout,dst=/work"
        elan = f"type=volume,src={self.elan},dst=/elan,readonly"
        scripts = sorted(p.name for p in CI_SCRIPTS.iterdir() if p.is_file() and os.access(p, os.X_OK))

        def script_step(script: str) -> Step:
            return self._step(script, [f"/ci-scripts/{script}"], network="none", workdir="/work",
                              timeout_minutes=ci["script_timeout_minutes"], log=log_dir / f"{script}.log", mounts=[
                                  work, elan,
                                  # The packages as downloaded, read-only, over the build's copy: the build ran
                                  # the change's code, which could have written to that copy, and the scripts
                                  # (the axiom check above all) trust the packages.
                                  f"type=volume,src={deps_volume},dst=/work/.lake/packages,readonly",
                                  f"type=bind,src={self.host_ci_scripts},dst=/ci-scripts,readonly",
                                  f"type=volume,src={self.prefix}_ci-input,dst=/ci-input,readonly",
                              ])

        # Before the build: they read the change as text, and nothing of it is built unless they pass.
        steps = [script_step(script) for script in scripts if script.startswith("0")]
        if not all(step.passed for step in steps):
            return steps
        steps += self._build(deps_volume, log_dir, main_build)
        if not all(step.passed for step in steps):
            return steps
        with ThreadPoolExecutor(max_workers=max(1, int(ci.get("script_parallel", 1)))) as pool:
            steps += list(pool.map(script_step, [script for script in scripts if not script.startswith("0")]))
        return steps


def _tail(log: Path, lines: int) -> str:
    with log.open("rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 200 * lines))
        text = f.read().decode(errors="replace")
    text = ANSI_CODES.sub("", text)   # colours don't show in Gerrit
    return "\n".join(text.splitlines()[-lines:])
