"""Downloading the dependencies (writer/sandbox.py): once per version, never filling Docker's disk a bump at a
time, and not starting the same failed download again for every command.

Run from Writer/: python3 -m unittest discover -s tests
"""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
import sandbox  # noqa: E402

FILES = {"lean-toolchain": "leanprover/lean4:v4.37.1\n", "lakefile.toml": "", "lake-manifest.json": "{}"}


class Docker:
    """Docker's volumes and the elan volume's toolchains, as the writer sees them through `docker` and `_run`."""

    def __init__(self, volumes, toolchains=(), free=40.0, in_use=()):
        self.volumes, self.toolchains, self.free, self.in_use = set(volumes), set(toolchains), free, set(in_use)
        self.removed_toolchains = []

    def docker(self, *args):
        if args[:2] == ("volume", "ls"):
            return "\n".join(sorted(self.volumes))
        if args[0] == "run" and "df" in args:
            return f"Filesystem 1024-blocks Used Available Capacity Mounted\noverlay 1 1 {int(self.free * 1024 ** 2)} 1% /"
        return ""

    def subprocess_run(self, command, **kwargs):
        if command[:3] == ["docker", "volume", "inspect"]:
            return subprocess.CompletedProcess(command, 0 if command[3] in self.volumes else 1)
        if command[:3] == ["docker", "volume", "rm"]:
            name = command[-1]
            if name in self.in_use:
                return subprocess.CompletedProcess(command, 1)
            self.volumes.discard(name)
            return subprocess.CompletedProcess(command, 0)
        raise AssertionError(command)

    def run(self, command, **kwargs):
        if command[0] == "ls":
            return sandbox.Result(0, "\n".join(sorted(self.toolchains)))
        if command[:2] == ["rm", "-rf"]:
            gone = [path.rsplit("/", 1)[1] for path in command[2:]]
            self.toolchains -= set(gone)
            self.removed_toolchains += gone
            return sandbox.Result(0, "")
        raise AssertionError(command)


class Dependencies(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        self.box.cfg, self.box.deps, self.box.state = {"image": "img"}, {"command": ["get"], "timeout_minutes": 1}, self.state
        self.box.elan, self.box.deps_volume, self.box.failed_downloads = "physlib-writer_elan", None, {}
        self.volume = f"physlib-writer-deps-{sandbox.dependency_key(FILES, ['get'])}"
        self.downloads = []
        self.download_result = sandbox.Result(0, "")

    def ready(self, name, toolchain, age):
        path = self.state / f"{name}.ready"
        path.write_text(toolchain)
        os.utime(path, (time.time() - age, time.time() - age))

    def prepare(self, world):
        def download(files, command, volume, timeout):
            self.downloads.append(volume)
            world.volumes.add(volume)
            return self.download_result, {}
        with mock.patch.object(sandbox, "docker", side_effect=world.docker), \
                mock.patch.object(sandbox.subprocess, "run", side_effect=world.subprocess_run), \
                mock.patch.object(self.box, "_dependency_files", return_value=FILES), \
                mock.patch.object(self.box, "_volume_for_user"), \
                mock.patch.object(self.box, "_run", side_effect=world.run), \
                mock.patch.object(self.box, "_with_dependency_files", side_effect=download):
            self.box.prepare_dependencies(log=lambda text: None)

    def test_a_version_already_downloaded_is_used_as_it_is(self):
        world = Docker({self.volume})
        self.ready(self.volume, "", 100)
        self.prepare(world)
        self.assertEqual((self.downloads, self.box.deps_volume), ([], self.volume))
        self.assertEqual((self.state / f"{self.volume}.ready").read_text(), "leanprover/lean4:v4.37.1")  # and now says

    def test_a_ready_mark_whose_volume_is_gone_downloads_again(self):
        self.ready(self.volume, "", 100)
        self.prepare(Docker(set()))
        self.assertEqual(self.downloads, [self.volume])

    def test_older_downloads_and_their_toolchains_make_room_first(self):
        old, older, broken, busy = (f"physlib-writer-deps-{n}" for n in ("old", "older", "broken", "busy"))
        self.ready(old, "leanprover/lean4:v4.37.0", 100)          # used most recently: kept (main's, say)
        self.ready(older, "leanprover/lean4:v4.36.0", 10_000)
        self.ready(busy, "leanprover/lean4:v4.35.0", 20_000)
        (self.state / "physlib-writer-deps-vanished.ready").write_text("x")   # its volume is long gone
        world = Docker({old, older, broken, busy, "someone-elses-volume"}, in_use={busy},
                       toolchains={"leanprover--lean4---v4.37.0", "leanprover--lean4---v4.36.0",
                                   "leanprover--lean4---v4.37.1", "leanprover--lean4---v4.35.0"})
        self.prepare(world)
        self.assertEqual(world.volumes, {old, busy, "someone-elses-volume", self.volume})   # a running container's stays
        self.assertFalse((self.state / f"{older}.ready").exists())
        self.assertFalse((self.state / "physlib-writer-deps-vanished.ready").exists())
        self.assertEqual(sorted(world.removed_toolchains), ["leanprover--lean4---v4.35.0", "leanprover--lean4---v4.36.0"])
        self.assertEqual(self.downloads, [self.volume])

    def test_toolchains_stay_when_a_kept_version_cant_say_which_it_uses(self):
        old = "physlib-writer-deps-old"
        self.ready(old, "", 100)                                   # from before the toolchain was recorded
        world = Docker({old}, toolchains={"leanprover--lean4---v4.36.0"})
        self.prepare(world)
        self.assertEqual(world.removed_toolchains, [])

    def test_a_full_disk_is_said_plainly_and_not_tried_for_every_command(self):
        world = Docker(set(), free=3.0)
        for _ in range(3):
            with self.assertRaises(RuntimeError) as error:
                self.prepare(world)
        self.assertIn("Docker's disk has only 3.0 GB free", str(error.exception))
        self.assertIn("isn't trying again", str(error.exception))
        self.assertEqual(self.downloads, [])                       # never started a download it had no room for

    def test_a_failed_download_is_tried_twice_a_round_at_most(self):
        self.download_result = sandbox.Result(1, "error: write failed: No space left on device")
        world = Docker(set())
        for _ in range(4):
            with self.assertRaises(RuntimeError):
                self.prepare(world)
        self.assertEqual(self.downloads, [self.volume, self.volume])
        self.assertNotIn(self.volume, world.volumes)                # nothing half downloaded left taking space
        self.assertIn("Docker's disk", self.box.failed_downloads[self.volume][0])

    def test_elan_folder(self):
        self.assertEqual(sandbox.elan_folder("leanprover/lean4:v4.37.1\n"), "leanprover--lean4---v4.37.1")


if __name__ == "__main__":
    unittest.main()
