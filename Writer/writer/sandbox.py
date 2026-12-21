"""Run commands for the agent in a container on this computer.

The agent's commands, and the Lean code they build, run in Docker with no
network, no secrets, a read-only root file system, all capabilities
dropped, and only the project folder mounted (the CI scripts also get a
read-only copy of their input, in a Docker volume of this writer's own). With gVisor installed (Linux
only), they also run under it. On macOS and Windows, Docker runs every
container inside a virtual machine, which adds another wall.

Downloading the toolchain and packages needs the network. That step only
ever sees `lean-toolchain`, `lakefile.toml` and `lake-manifest.json`, after
checking they name only allowed sources, and that every commit they pin is
already on its repository's default branch (as the reviewer checks), never
the project's Lean code.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import uuid
from dataclasses import dataclass
from pathlib import Path

WRITER = Path(__file__).resolve().parent.parent

# The reviewer's dependency check, so the writer allows exactly what the reviewers allow.
_spec = importlib.util.spec_from_file_location("reviewer_sandbox", WRITER.parent / "Reviewer" / "app" / "sandbox.py")
reviewer_sandbox = importlib.util.module_from_spec(_spec)
sys.modules["reviewer_sandbox"] = reviewer_sandbox
_spec.loader.exec_module(reviewer_sandbox)
DEPENDENCY_FILES = reviewer_sandbox.DEPENDENCY_FILES
DependencyError = reviewer_sandbox.DependencyError
check_dependency_files = reviewer_sandbox.check_dependency_files
dependency_key = reviewer_sandbox.dependency_key

PREFIX = "physlib-writer"
DEPS_LABEL = "physlib-writer.dependencies"   # on every dependency volume (docker volume ls --filter label=...)
KEEP_DEPENDENCIES = 2       # dependency sets kept in Docker: the ones used last
DOWNLOAD_GB = 15            # about what a dependency download needs on Docker's disk
ANSI_CODES = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
NO_SPACE = "No space left on device"


class InfraError(Exception):
    """Something on this computer stopped the work, such as Docker failing or its disk being full: not a
    problem with the change, so it is never handed to the agent to fix. The round stops and says what."""


def lakefile_revisions(files: dict[str, str]) -> list[dict]:
    """The revision each `require` in lakefile.toml names (`rev`, or a `version` of the form "git#<rev>"),
    with its repository: the require's own `git`, or else the manifest's package of that name. Lake fetches
    such a revision for a dependency the manifest doesn't pin, and `lake update` fetches them all."""
    manifest = {package.get("name"): package.get("url", "")
                for package in json.loads(files["lake-manifest.json"]).get("packages", [])}
    found = []
    for require in tomllib.loads(files["lakefile.toml"]).get("require", []):
        name, version = require.get("name", "?"), require.get("version")
        rev = require.get("rev", version[4:] if isinstance(version, str) and version.startswith("git#") else None)
        if rev is None:
            continue   # the repository's default branch
        url = require.get("git") or manifest.get(name)
        if not url:
            raise DependencyError(f"Dependency `{name}` names a revision in lakefile.toml but isn't in "
                                  "lake-manifest.json, so its repository isn't known.")
        found.append({"name": name, "url": url, "rev": str(rev)})
    return found


def _read_inside(folder: Path, path: Path) -> str:
    """Read a regular file inside `folder`, refusing symlinks and paths that lead out of it."""
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(folder.resolve()):
        raise DependencyError(f"`{path.relative_to(folder)}` isn't a regular file inside the dependency folder.")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, encoding="utf-8") as handle:
        return handle.read()


@dataclass
class Result:
    code: int
    output: str

    @property
    def passed(self) -> bool:
        return self.code == 0


def docker(*args: str) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if result.returncode != 0:
        detail = result.stderr.strip()[-2000:]
        raise InfraError(f"Docker failed (`docker {args[0]}`): {detail}" + (
            "\nDocker's disk is full. Free space with `docker system prune`, or raise Docker Desktop's disk limit."
            if NO_SPACE in detail else ""))
    return result.stdout


class Sandbox:
    def __init__(self, cfg: dict, deps_cfg: dict, workspace: Path, state: Path):
        self.cfg = cfg["sandbox"]
        self.deps = deps_cfg
        self.workspace = workspace
        self.state = state
        # Created here: the first dependency download makes its temporary folder inside it.
        self.state.mkdir(parents=True, exist_ok=True)
        self.user = f"{os.getuid()}:{os.getgid()}"
        self.elan = f"{PREFIX}_elan"
        # gVisor when Docker has it (Linux), on KVM when that is registered too (as the reviewer server does).
        runtimes = docker("info", "--format", "{{json .Runtimes}}")
        self.runtime = next((name for name in ("runsc-kvm", "runsc") if f'"{name}"' in runtimes), None)
        self.deps_volume: str | None = None
        self.on_default_branch: dict[str, dict] = {}   # GitHub's answers, see _github
        # What the CI scripts read (/ci-input), in a volume of this writer's own rather than shared from
        # this computer's folder: Docker Desktop's file sharing can show a container a file as it was a
        # moment before, missing, when it was just deleted and made again (see fill_ci_input).
        self.ci_volume = f"{PREFIX}_ci-input-{hashlib.sha256(str(state.resolve()).encode()).hexdigest()[:12]}"

    # ------------------------------------------------------------ running commands

    def _run(self, command: list[str], *, mounts: list[str], network: str, workdir: str,
             timeout_minutes: int) -> Result:
        name = f"{PREFIX}-{uuid.uuid4().hex[:12]}"
        args = ["docker", "run", "--rm", "--name", name, "--user", self.user,
                "--read-only", "--tmpfs", "/tmp:size=4g,exec", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges:true", "--cpus", str(self.cfg["cpus"]),
                "--memory", self.cfg["memory"], "--pids-limit", str(self.cfg["pids"]),
                # Unpacking Mathlib's and Physlib's caches opens thousands of files at once.
                "--ulimit", "nofile=65536:65536",
                "--network", network, "-e", "HOME=/tmp", "-e", "ELAN_HOME=/elan",
                # As the reviewer: Lake's cache in /tmp, not in the toolchain under /elan (Reviewer/app/sandbox.py).
                "-e", f"LAKE_CACHE_DIR={reviewer_sandbox.LAKE_CACHE}",
                "-e", "MATHLIB_NO_CACHE_ON_UPDATE=1", "-w", workdir]
        if self.runtime:
            args += ["--runtime", self.runtime]
        for mount in mounts:
            args += ["--mount", mount]
        args += [self.cfg["image"], "timeout", f"{timeout_minutes}m", *command]
        try:
            proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=timeout_minutes * 60 + 120)
            code, output = proc.returncode, proc.stdout
        except subprocess.TimeoutExpired as error:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            code, output = 124, error.stdout or b""
        text = ANSI_CODES.sub("", output.decode(errors="replace"))
        # Docker itself failing (125), or a full disk: not something the agent's change can fix.
        if code == 125:
            raise InfraError(f"Docker couldn't start the sandbox container (exit code 125):\n{text.strip()[-2000:]}")
        if code != 0 and NO_SPACE in text:
            raise InfraError("A command in the sandbox ran out of disk space (No space left on device): Docker's "
                             "disk, or the sandbox's 4 GB /tmp, is full. Free space with `docker system prune`, "
                             "or raise Docker Desktop's disk limit.")
        return Result(code, text)

    def _work_mounts(self, ci_input: Path | None = None) -> list[str]:
        # The packages are mounted at /work/.lake/packages. If that folder didn't exist in the
        # workspace, Docker on Linux would create it, and .lake with it, owned by root, and Lean
        # couldn't write /work/.lake/config. Made here first, they are yours.
        (self.workspace / ".lake" / "packages").mkdir(parents=True, exist_ok=True)
        mounts = [f"type=bind,src={self.workspace},dst=/work",
                  f"type=volume,src={self.deps_volume},dst=/work/.lake/packages,volume-nocopy",
                  f"type=volume,src={self.elan},dst=/elan,readonly,volume-nocopy"]
        if ci_input:
            mounts += [f"type=volume,src={self.ci_volume},dst=/ci-input,readonly,volume-nocopy",
                       f"type=bind,src={WRITER.parent / 'Reviewer' / 'CI-scripts'},dst=/ci-scripts,readonly"]
        return mounts

    def fill_ci_input(self, ci_input: Path) -> None:
        """Make this writer's /ci-input volume hold exactly `ci_input` (source/, changed-files.txt, task.txt),
        streamed in as a tar through a short-lived container with no network. The CI containers then
        mount the volume, as the reviewer's do, so what they read never goes through Docker Desktop's
        sharing of this computer's folders. Links are copied as links, never followed.

        The volume is made afresh each time and given to you, and the files are unpacked as you: the
        writer's umask (077) makes them readable only by their owner, and the CI scripts run as you."""
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for child in sorted(ci_input.iterdir()):
                tar.add(child, arcname=child.name, recursive=True)
        docker("volume", "rm", "-f", self.ci_volume)   # also clears files an older writer unpacked as root
        self._volume_for_user(self.ci_volume)
        subprocess.run(["docker", "run", "--rm", "-i", "--user", self.user, "--network", "none", "--read-only",
                        "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                        "--mount", f"type=volume,src={self.ci_volume},dst=/ci-input", self.cfg["image"],
                        "sh", "-c", "cd /ci-input && tar -x -f -"],
                       input=archive.getvalue(), capture_output=True, check=True, timeout=300)

    def _ensure_dependencies(self) -> Result | None:
        """Download the dependencies again if the agent changed them. Returns the agent's error, if any (a
        problem with Docker or the download raises InfraError instead)."""
        try:
            self.prepare_dependencies()
        except DependencyError as error:
            return Result(1, f"The dependencies aren't ready: {error}")
        return None

    def run(self, command: str) -> Result:
        """Run a shell command in /work, the project, with no network."""
        if error := self._ensure_dependencies():
            return error
        return self._run(["sh", "-c", command], mounts=self._work_mounts(), network="none",
                         workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])

    def run_ci(self, build_command: list[str], ci_input: Path) -> list[tuple[str, Result]]:
        """Every CI script the reviewers run, as the reviewers run them: those whose names start with `0`
        (the static security checks) first, then, if they pass, the build, then the others."""
        if error := self._ensure_dependencies():
            return [("dependencies", error)]
        try:
            self.fill_ci_input(ci_input)
        except (subprocess.SubprocessError, OSError) as error:
            detail = getattr(error, "stderr", b"") or b""
            raise InfraError(f"Couldn't prepare the CI scripts' input in Docker: {error} "
                             f"{detail.decode(errors='replace').strip()[-2000:]}") from None
        folder = WRITER.parent / "Reviewer" / "CI-scripts"
        scripts = sorted(p.name for p in folder.iterdir() if p.is_file() and os.access(p, os.X_OK))

        def script(name: str) -> tuple[str, Result]:
            return name, self._run([f"/ci-scripts/{name}"], mounts=self._work_mounts(ci_input), network="none",
                                   workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])
        # Before the build: they read the change as text, and nothing of it is built unless they pass.
        results = [script(name) for name in scripts if name.startswith("0")]
        if not all(result.passed for _, result in results):
            return results
        results.append(("build", self._run(build_command, mounts=self._work_mounts(), network="none",
                                           workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])))
        if not results[-1][1].passed:
            return results
        results += [script(name) for name in scripts if not name.startswith("0")]
        return results

    # ------------------------------------------------------------ dependencies

    def _volume_for_user(self, volume: str, *labels: str) -> None:
        docker("volume", "create", *(f"--label={label}" for label in labels), volume)
        docker("run", "--rm", "--user", "0", "--network", "none", "--mount", f"type=volume,src={volume},dst=/v",
               self.cfg["image"], "chown", self.user, "/v")

    def _github(self, url: str) -> dict:
        """GitHub's answer for check_revisions_upstream. Once it says a pinned commit is on the default
        branch, which stays so, the answer is kept in the state folder, and repositories are asked about once
        per run, so checking again doesn't use up GitHub's limit (60 requests an hour without a token)."""
        kept = self.state / "on-default-branch.json"
        try:
            known = json.loads(kept.read_text())
        except (OSError, ValueError):
            known = {}
        if url in known:
            return known[url]
        if url in self.on_default_branch:
            return self.on_default_branch[url]
        answer = reviewer_sandbox._github_json(url)
        if "/compare/" in url and answer.get("status") in ("ahead", "identical"):
            known[url] = {"status": answer["status"]}
            kept.write_text(json.dumps(known))
        elif "/compare/" not in url and answer.get("default_branch"):
            self.on_default_branch[url] = {"default_branch": answer["default_branch"]}
        return answer

    def check_upstream(self, files: dict[str, str]) -> None:
        """Before downloading anything: every commit the dependency files pin, in lake-manifest.json and
        lakefile.toml, is already on its repository's default branch, as the reviewer checks before its
        download. The download runs the packages' code with network access, so it runs only code their
        maintainers have merged. A lakefile revision must be a full commit hash."""
        try:
            reviewer_sandbox.check_revisions_upstream(files["lake-manifest.json"], fetch=self._github)
            reviewer_sandbox.check_revisions_upstream(json.dumps({"packages": lakefile_revisions(files)}),
                                                      fetch=self._github)
        except RuntimeError as error:   # GitHub didn't answer
            raise InfraError(f"Couldn't check the dependencies against GitHub: {error}") from None

    def _dependency_files(self) -> dict[str, str]:
        files = {}
        for name in DEPENDENCY_FILES:
            path = self.workspace / name
            if path.is_symlink() or not path.is_file():
                raise DependencyError(f"`{name}` is missing, or isn't a regular file.")
            files[name] = path.read_text()
        if (self.workspace / "lakefile.lean").exists():
            raise DependencyError("`lakefile.lean` isn't allowed: use `lakefile.toml`, which can't run code.")
        check_dependency_files(files, self.deps)
        return files

    def _with_dependency_files(self, files: dict[str, str], command: list[str], volume: str | None,
                               timeout_minutes: int) -> tuple[Result, dict[str, str]]:
        """Run a command with network access in a folder holding only the three dependency files."""
        with tempfile.TemporaryDirectory(prefix="deps-", dir=self.state) as tmp:
            folder = Path(tmp)
            for name, content in files.items():
                (folder / name).write_text(content)
            (folder / ".lake" / "packages").mkdir(parents=True)
            # volume-nocopy: an empty volume mounted where the image has a folder (such as /elan) would
            # otherwise take that folder's owner (the image's user, 1000), undoing _volume_for_user.
            mounts = [f"type=bind,src={folder},dst=/prep", f"type=volume,src={self.elan},dst=/elan,volume-nocopy"]
            if volume:
                mounts.append(f"type=volume,src={volume},dst=/prep/.lake/packages,volume-nocopy")
            result = self._run(command, mounts=mounts, network="bridge", workdir="/prep",
                               timeout_minutes=timeout_minutes)
            # The container had network access and wrote into this folder, so
            # read its files without following links (a link could point at
            # your secrets).
            after = {name: _read_inside(folder, folder / name) for name in DEPENDENCY_FILES}
            # The toolchain each package asks for, so a bump can match Physlib's.
            for toolchain in sorted((folder / ".lake" / "packages").glob("*/lean-toolchain")):
                after[f"toolchain of {toolchain.parent.name}"] = _read_inside(folder, toolchain).strip()
        return result, after

    def prepare_dependencies(self, log=print) -> None:
        """Download the toolchain and packages for the workspace's dependency files, once per version.

        Each version's packages are a Docker volume, ready once its marker is in the state folder (and the
        volume is still there). The marker's time is when the version was last used: after a download,
        only the KEEP_DEPENDENCIES used last are kept, since each takes several GB of Docker's disk."""
        files = self._dependency_files()
        volume = f"{PREFIX}-deps-{dependency_key(files, self.deps['command'])}"
        self._volume_for_user(self.elan)
        downloaded = not self._ready(volume)
        if downloaded:
            self._download(files, volume, log)
        (self.state / f"{volume}.ready").touch()   # now is when it was last used
        if downloaded:
            self.prune(KEEP_DEPENDENCIES)
        self.deps_volume = volume

    def _download(self, files: dict[str, str], volume: str, log) -> None:
        """Download one version's dependencies into `volume`, once its commits and Docker's free space are checked."""
        self.check_upstream(files)
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)
        self._volume_for_user(volume, f"{DEPS_LABEL}=1")
        self._check_free_space(volume)
        log("Downloading Lean, the dependencies, and Mathlib's and Physlib's prebuilt files. This happens "
            "once for each version and takes several minutes, without output until it's done.")
        try:
            result, _ = self._with_dependency_files(files, self.deps["command"], volume, self.deps["timeout_minutes"])
            if not result.passed:
                raise InfraError(f"Downloading the dependencies failed:\n{result.output[-5000:]}")
        except InfraError:
            subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)   # a part is of no use
            raise

    def _ready(self, volume: str) -> bool:
        """Whether a dependency volume was downloaded in full, and is still in Docker."""
        return (self.state / f"{volume}.ready").exists() and \
            subprocess.run(["docker", "volume", "inspect", volume], capture_output=True).returncode == 0

    def _check_free_space(self, volume: str) -> None:
        """Stop before a download that wouldn't fit. A container's view of a volume shows the free space of
        the disk Docker keeps volumes on (on macOS and Windows, its virtual machine's)."""
        output = docker("run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                        "--mount", f"type=volume,src={volume},dst=/v,readonly", self.cfg["image"], "df", "-Pk", "/v")
        try:
            free = int(output.strip().splitlines()[-1].split()[3]) * 1024 / 1e9
        except (IndexError, ValueError):
            return   # df's answer isn't as expected: leave it to the download
        if free < DOWNLOAD_GB:
            raise InfraError(f"Docker's disk has {free:.0f} GB free; the download needs about {DOWNLOAD_GB} GB. "
                             "Free space with `docker system prune` or raise Docker Desktop's disk limit.")

    def prune(self, keep: int) -> list[str]:
        """Remove all but the `keep` dependency sets used last, and their markers. Returns the volumes removed.
        A volume Docker is still using (another writer's build, say) is left, with its marker."""
        markers = sorted(self.state.glob(f"{PREFIX}-deps-*.ready"), key=lambda path: path.stat().st_mtime,
                         reverse=True)
        removed = []
        for marker in markers[keep:]:
            volume = marker.name.removesuffix(".ready")
            if subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True).returncode == 0:
                marker.unlink(missing_ok=True)
                removed.append(volume)
        return removed

    def update_dependencies(self, package: str) -> Result:
        """Run `lake update` on the dependency files, with network, and copy the new manifest back.

        Only the manifest comes back, and only if it names allowed sources and every commit it pins is on
        its repository's default branch. The revisions it starts from are checked the same way first.
        """
        files = self._dependency_files()
        try:
            self.check_upstream(files)
        except DependencyError as error:
            return Result(1, f"`lake update` wasn't run: {error}")
        command = ["lake", "update"] + ([package] if package else [])
        result, after = self._with_dependency_files(files, command, None, self.deps["timeout_minutes"])
        if not result.passed:
            return result
        try:
            check_dependency_files({**files, "lake-manifest.json": after["lake-manifest.json"]}, self.deps)
            self.check_upstream({**files, "lake-manifest.json": after["lake-manifest.json"]})
        except DependencyError as error:
            return Result(1, f"{result.output}\nThe updated manifest was refused: {error}")
        (self.workspace / "lake-manifest.json").write_text(after["lake-manifest.json"])
        toolchains = "\n".join(f"{key}: {value}" for key, value in after.items() if key.startswith("toolchain of"))
        return Result(0, f"{result.output}\nUpdated lake-manifest.json.\n"
                         f"Toolchains the packages ask for:\n{toolchains or 'none found'}")


def check_docker() -> None:
    if shutil.which("docker") is None:
        raise SystemExit("Docker isn't installed. Install Docker Desktop (or Docker Engine on Linux) first.")
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        raise SystemExit("Docker isn't running, or this user can't use it. Start Docker and try again.")
