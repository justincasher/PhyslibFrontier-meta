"""How the reviewer runs CI (app/sandbox.py): the packages are copied outside gVisor, before any of
the change's code runs, and the build and every CI script run under gVisor.

Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
import sandbox  # noqa: E402


class CiSteps(unittest.TestCase):
    def setUp(self):
        self.box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        self.box.cfg = tomllib.loads((ROOT / "Reviewer" / "reviewer.toml").read_text())
        self.box.image, self.box.runtime, self.box.prefix = "sandbox-image", "runsc", "physlib-reviewer"
        self.box.elan, self.box.host_ci_scripts = "physlib-reviewer_elan", "/host/CI-scripts"
        self.logs = Path(tempfile.mkdtemp())
        self.runs = []

    def ci(self, failing=(), names=("10-copyright", "20-style")):
        def run(args, **kwargs):
            self.runs.append(args)
            return mock.Mock(returncode=1 if any(f in " ".join(args) for f in failing) else 0)
        scripts = Path(tempfile.mkdtemp())
        for script in names:
            (scripts / script).write_text("#!/bin/sh\n"); (scripts / script).chmod(0o755)
        with mock.patch.object(sandbox.subprocess, "run", run), mock.patch.object(sandbox, "CI_SCRIPTS", scripts):
            return self.box.ci("physlib-reviewer-deps-abc", self.logs)

    @staticmethod
    def option(args, name):
        return args[args.index(name) + 1]

    def test_the_packages_are_copied_outside_gvisor_then_everything_else_runs_under_it(self):
        steps = self.ci()
        self.assertEqual([s.name for s in steps], ["packages", "build", "10-copyright", "20-style"])
        copy, build, *scripts = self.runs
        self.assertEqual(self.option(copy, "--runtime"), "runc")
        self.assertIn("rm -rf /work/.lake && mkdir -p /work/.lake/packages && cp -a /deps/. /work/.lake/packages/", copy[-1])
        self.assertIn("type=volume,src=physlib-reviewer-deps-abc,dst=/deps,readonly", copy)
        for args in (copy, build, *scripts):   # every container: no network, no capabilities, read-only root
            self.assertEqual(self.option(args, "--network"), "none")
            self.assertEqual(self.option(args, "--cap-drop"), "ALL")
            self.assertIn("--read-only", args)
            self.assertEqual(self.option(args, "--user"), f"{sandbox.RUNNER}:{sandbox.RUNNER}")
        for args in (build, *scripts):         # the change's code: only under gVisor, never with the packages' source
            self.assertEqual(self.option(args, "--runtime"), "runsc")
            self.assertFalse(any("/deps" in a for a in args))
        self.assertEqual(build[build.index("timeout") + 2:], self.box.cfg["ci"]["build_command"])

    def test_the_static_security_checks_run_before_the_build(self):
        steps = self.ci(names=("05-static-security", "10-copyright"))
        self.assertEqual([s.name for s in steps], ["05-static-security", "packages", "build", "10-copyright"])
        self.assertEqual(self.option(self.runs[0], "--runtime"), "runsc")

    def test_if_they_fail_nothing_is_built(self):
        steps = self.ci(failing=("05-static-security",), names=("05-static-security", "10-copyright"))
        self.assertEqual([s.name for s in steps], ["05-static-security"])
        self.assertFalse(steps[0].passed)
        self.assertEqual(len(self.runs), 1)

    def test_more_cpus_and_memory(self):
        self.ci()
        self.assertEqual((self.option(self.runs[1], "--cpus"), self.option(self.runs[1], "--memory")), ("16", "64g"))

    def test_the_scripts_run_at_once_and_come_back_in_order(self):
        import threading
        import time
        running, most, lock = [0], [0], threading.Lock()

        def run(args, **kwargs):
            with lock:
                self.runs.append(args)
                running[0] += 1
                most[0] = max(most[0], running[0])
            time.sleep(0.2 if "/ci-scripts/" in args[-1] else 0)
            with lock:
                running[0] -= 1
            return mock.Mock(returncode=1 if args[-1].endswith("20-style") else 0)
        scripts = Path(tempfile.mkdtemp())
        names = ["10-copyright", "20-style", "30-module-docs", "60-lean-linters", "80-question-evidence"]
        for script in names:
            (scripts / script).write_text("#!/bin/sh\n"); (scripts / script).chmod(0o755)
        with mock.patch.object(sandbox.subprocess, "run", run), mock.patch.object(sandbox, "CI_SCRIPTS", scripts):
            steps = self.box.ci("physlib-reviewer-deps-abc", self.logs)
        self.assertEqual([s.name for s in steps], ["packages", "build", *names])   # in name order
        self.assertEqual([s.passed for s in steps[2:]], [True, False, True, True, True])   # all run, even after one fails
        self.assertEqual(most[0], self.box.cfg["ci"]["script_parallel"])

    def test_a_failed_copy_stops_before_the_build(self):
        steps = self.ci(failing=("cp -a",))
        self.assertEqual([s.name for s in steps], ["packages"])
        self.assertEqual(len(self.runs), 1)


class DependencyFiles(unittest.TestCase):
    """What is checked before the dependency download, the one step with network access."""
    DEPS = tomllib.loads((ROOT / "Reviewer" / "reviewer.toml").read_text())["dependencies"]
    PHYSLIB = "https://github.com/leanprover-community/physlib.git"
    REV = "7d983883c51c3b2519026b9fff4a1d9d6bc44ad2"

    def files(self, lakefile_extra="", require_rev=REV, manifest=None):
        lakefile = (f'name = "PhyslibFrontier"\n{lakefile_extra}\n[[require]]\nname = "Physlib"\n'
                    f'git = "{self.PHYSLIB}"\nrev = "{require_rev}"\n')
        packages = [{"url": self.PHYSLIB, "type": "git", "rev": self.REV, "inputRev": self.REV, "name": "Physlib",
                     "inherited": False},
                    {"url": "https://github.com/leanprover-community/mathlib4", "type": "git", "rev": "a" * 40,
                     "inputRev": "master", "name": "mathlib", "inherited": True}]
        manifest = {"version": "1.1.0", "packagesDir": ".lake/packages", "packages": packages, **(manifest or {})}
        return {"lean-toolchain": "leanprover/lean4:v4.20.0\n", "lakefile.toml": lakefile,
                "lake-manifest.json": __import__("json").dumps(manifest)}

    def refused(self, files, words):
        with self.assertRaises(sandbox.DependencyError) as caught:
            sandbox.check_dependency_files(files, self.DEPS)
        self.assertIn(words, str(caught.exception))

    def test_matching_files_pass(self):
        sandbox.check_dependency_files(self.files(), self.DEPS)

    def test_the_lakefile_and_manifest_must_agree(self):
        self.refused(self.files(require_rev="b" * 40), "isn't the one `lake-manifest.json` was made from")
        files = self.files()
        files["lakefile.toml"] = files["lakefile.toml"].replace("physlib.git", "physlib-fork.git")
        self.refused(files, "different repositories")
        files = self.files()
        files["lakefile.toml"] = files["lakefile.toml"].replace('name = "Physlib"', 'name = "Other"')
        self.refused(files, "has no entry of its own")

    def test_the_manifest_pins_nothing_the_lakefile_doesnt_require(self):
        files = self.files()
        manifest = __import__("json").loads(files["lake-manifest.json"])
        manifest["packages"][1]["inherited"] = False
        files["lake-manifest.json"] = __import__("json").dumps(manifest)
        self.refused(files, "doesn't require it")

    def test_packages_stay_where_lake_keeps_them(self):
        self.refused(self.files(manifest={"packagesDir": "/tmp/x"}), "`packagesDir`")
        self.refused(self.files(lakefile_extra='packagesDir = "/tmp/x"'), "`packagesDir`")


if __name__ == "__main__":
    unittest.main()
