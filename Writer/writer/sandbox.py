"""Run commands for the agent in a container on this computer.

The agent's commands, and the Lean code they build, run in Docker with no
network, no secrets, a read-only root file system, all capabilities
dropped, and only the project folder mounted (the CI scripts also get a
read-only copy of their input, in a Docker volume of this writer's own). With gVisor installed (Linux
only), they also run under it. On macOS and Windows, Docker runs every
container inside a virtual machine, which adds another wall.

Downloading the toolchain and packages needs the network. That step only
ever sees `lean-toolchain`, `lakefile.toml` and `lake-manifest.json`, after
checking they name only allowed sources, never the project's Lean code.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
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
# Each version of the dependencies takes about 8 GB of Docker's disk, and its Lean toolchain about 4 GB more. A
# writer keeps this many (the one in use, and the one used before it: main's and a bump's, say), and deletes
# older ones before downloading another, so Docker's disk doesn't fill up a bump at a time.
KEEP_DEPENDENCY_SETS = 2
SPACE_NEEDED_GB = 12          # free space on Docker's disk a new version needs: its packages and toolchain
DOWNLOAD_TRIES = 2            # downloads of one version per round before giving up on it (each takes minutes)
ANSI_CODES = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")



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


NO_SPACE = re.compile(r"No space left on device|ENOSPC|disk quota exceeded", re.IGNORECASE)


def elan_folder(toolchain: str) -> str:
    """Where elan keeps a toolchain: leanprover/lean4:v4.37.1 in leanprover--lean4---v4.37.1."""
    return toolchain.strip().replace("/", "--").replace(":", "---")


def disk_full(free: float | None) -> str:
    left = f"only {free:.1f} GB free" if free is not None else "no space left"
    return (f"Docker's disk has {left}, and a new version of Lean, Mathlib and Physlib needs about {SPACE_NEEDED_GB} GB. "
            "The writer has already deleted its own older downloads. A person needs to free space on Docker's "
            "disk: `docker system df` shows what uses it, and Docker Desktop's settings can make the disk bigger.")


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout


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
        self.failed_downloads: dict[str, list[str]] = {}    # this round's failed downloads, by volume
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
        return Result(code, ANSI_CODES.sub("", output.decode(errors="replace")))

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
        """Download the dependencies again if the agent changed them. Returns an error, if any."""
        try:
            self.prepare_dependencies()
        except (DependencyError, RuntimeError) as error:
            return Result(1, f"The dependencies aren't ready, so the command didn't run: {error}")
        return None

    def run(self, command: str) -> Result:
        """Run a shell command in /work, the project, with no network."""
        if error := self._ensure_dependencies():
            return error
        return self._run(["sh", "-c", command], mounts=self._work_mounts(), network="none",
                         workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])

    def run_ci(self, build_command: list[str], ci_input: Path, progress=None,
               only: set[str] | None = None) -> list[tuple[str, Result]]:
        """Every CI script the reviewers run, as the reviewers run them: those whose names start with `0`
        (the static security checks) first, then, if they pass, the build, then the others. `progress(name,
        number, total)` is told as each one starts, since some take minutes and say nothing until they end, and
        `progress(name, number, total, result)` as it ends.
        With `only`, of the scripts after the build just those (the static security checks and the build always
        run: they're quick, and nothing else can run without them)."""
        if error := self._ensure_dependencies():
            return [("dependencies", error)]
        try:
            self.fill_ci_input(ci_input)
        except (subprocess.SubprocessError, OSError) as error:
            detail = getattr(error, "stderr", b"") or b""
            return [("ci-input", Result(1, f"Couldn't prepare the CI scripts' input in Docker: {error} "
                                           f"{detail.decode(errors='replace').strip()[-2000:]}"))]
        folder = WRITER.parent / "Reviewer" / "CI-scripts"
        scripts = sorted(p.name for p in folder.iterdir() if p.is_file() and os.access(p, os.X_OK)
                         and (only is None or p.name.startswith("0") or p.name in only))

        total, started = len(scripts) + 1, [0]

        def starting(name: str) -> None:
            started[0] += 1
            if progress:
                progress(name, started[0], total)

        def ended(name: str, result: Result) -> Result:
            if progress:
                progress(name, started[0], total, result)
            return result

        def script(name: str) -> tuple[str, Result]:
            starting(name)
            return name, ended(name, self._run([f"/ci-scripts/{name}"], mounts=self._work_mounts(ci_input),
                                                network="none", workdir="/work",
                                                timeout_minutes=self.cfg["command_timeout_minutes"]))
        # Before the build: they read the change as text, and nothing of it is built unless they pass.
        results = [script(name) for name in scripts if name.startswith("0")]
        if not all(result.passed for _, result in results):
            return results
        starting("build")
        results.append(("build", ended("build", self._run(build_command, mounts=self._work_mounts(), network="none",
                                                          workdir="/work",
                                                          timeout_minutes=self.cfg["command_timeout_minutes"]))))
        if not results[-1][1].passed:
            return results
        results += [script(name) for name in scripts if not name.startswith("0")]
        return results

    # ------------------------------------------------------------ dependencies

    def _volume_for_user(self, volume: str) -> None:
        docker("volume", "create", volume)
        docker("run", "--rm", "--user", "0", "--network", "none", "--mount", f"type=volume,src={volume},dst=/v",
               self.cfg["image"], "chown", self.user, "/v")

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
        Each version's `.ready` file holds its toolchain, and its time says when it was last used."""
        files = self._dependency_files()
        volume = f"{PREFIX}-deps-{dependency_key(files, self.deps['command'])}"
        toolchain = files["lean-toolchain"].strip()
        self._volume_for_user(self.elan)
        ready = self.state / f"{volume}.ready"
        if ready.exists() and self._volume_exists(volume):
            ready.write_text(toolchain)               # last used now
            self.deps_volume = volume
            return
        failures = self.failed_downloads.get(volume, [])
        if len(failures) >= DOWNLOAD_TRIES:
            # Each try takes minutes: don't start another for every command.
            raise RuntimeError(f"downloading these versions failed {len(failures)} times this round, so the writer "
                               f"isn't trying again. The last time:\n{failures[-1]}")
        self.prune_dependencies(keep=volume, keep_toolchain=toolchain, log=log)
        free = self.docker_free_gb()
        if free is not None and free < SPACE_NEEDED_GB:
            failures.append(disk_full(free))
            self.failed_downloads[volume] = failures
            raise RuntimeError(failures[-1])
        log("Downloading Lean, the dependencies, and Mathlib's and Physlib's prebuilt files. This happens "
            "once for each version and takes several minutes, without output until it's done.")
        ready.unlink(missing_ok=True)
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)
        self._volume_for_user(volume)
        result, _ = self._with_dependency_files(files, self.deps["command"], volume, self.deps["timeout_minutes"])
        if not result.passed:
            # What's half downloaded only takes space: a new try starts afresh.
            subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)
            failures.append(disk_full(self.docker_free_gb()) if NO_SPACE.search(result.output)
                            else f"Downloading the dependencies failed:\n{result.output[-5000:]}")
            self.failed_downloads[volume] = failures
            raise RuntimeError(failures[-1])
        ready.parent.mkdir(parents=True, exist_ok=True)
        ready.write_text(toolchain)
        self.deps_volume = volume

    def _volume_exists(self, volume: str) -> bool:
        return subprocess.run(["docker", "volume", "inspect", volume], capture_output=True).returncode == 0

    def docker_free_gb(self) -> float | None:
        """Free space on Docker's disk (inside its virtual machine on macOS), where volumes live; None if unknown."""
        try:
            out = docker("run", "--rm", "--network", "none", self.cfg["image"], "df", "-Pk", "/")
            return int(out.splitlines()[-1].split()[3]) / 1024 ** 2
        except (subprocess.CalledProcessError, OSError, ValueError, IndexError):
            return None

    def prune_dependencies(self, keep: str, keep_toolchain: str, log=print) -> None:
        """Delete this writer's older downloads, so a new one has room: every version but `keep` and the most
        recently used other (KEEP_DEPENDENCY_SETS in all), anything half downloaded, and the Lean toolchains
        no kept version uses. A volume a running container still uses is left alone."""
        listed = docker("volume", "ls", "--format", "{{.Name}}").split()
        volumes = [v for v in listed if v.startswith(f"{PREFIX}-deps-") and v != keep]
        readies = sorted(((self.state / f"{v}.ready") for v in volumes if (self.state / f"{v}.ready").exists()),
                         key=lambda path: path.stat().st_mtime, reverse=True)
        kept = {path.name.removesuffix(".ready") for path in readies[:KEEP_DEPENDENCY_SETS - 1]}
        removed = []
        for name in volumes:
            if name not in kept and subprocess.run(["docker", "volume", "rm", name], capture_output=True).returncode == 0:
                (self.state / f"{name}.ready").unlink(missing_ok=True)
                removed.append(name)
        for ready in self.state.glob(f"{PREFIX}-deps-*.ready"):       # their volumes are gone already
            if ready.name.removesuffix(".ready") not in listed:
                ready.unlink(missing_ok=True)
        # The toolchains the kept versions use (each `.ready` holds its own; an older one, empty, can't say,
        # and then no toolchain is deleted).
        toolchains = {keep_toolchain} | {(self.state / f"{v}.ready").read_text().strip() for v in kept}
        old_toolchains = []
        if "" not in toolchains:
            folders = {elan_folder(t) for t in toolchains}
            found = self._run(["ls", "/elan/toolchains"], mounts=[f"type=volume,src={self.elan},dst=/elan,readonly,"
                                                                 "volume-nocopy"], network="none", workdir="/",
                              timeout_minutes=1)
            old_toolchains = [f for f in found.output.split() if f.startswith("leanprover--lean4---") and f not in folders]
            if found.passed and old_toolchains:
                self._run(["rm", "-rf", *(f"/elan/toolchains/{f}" for f in old_toolchains)],
                          mounts=[f"type=volume,src={self.elan},dst=/elan,volume-nocopy"], network="none", workdir="/",
                          timeout_minutes=10)
        if removed or old_toolchains:
            log(f"Deleted {len(removed)} older download(s) of the dependencies"
                + (f" and Lean toolchain(s) {', '.join(old_toolchains)}" if old_toolchains else "")
                + " to make room on Docker's disk.")

    def update_dependencies(self, package: str) -> Result:
        """Run `lake update` on the dependency files, with network, and copy the new manifest back.

        Only the manifest comes back, and only if it names allowed sources.
        """
        files = self._dependency_files()
        command = ["lake", "update"] + ([package] if package else [])
        result, after = self._with_dependency_files(files, command, None, self.deps["timeout_minutes"])
        if not result.passed:
            return result
        try:
            check_dependency_files({**files, "lake-manifest.json": after["lake-manifest.json"]}, self.deps)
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
