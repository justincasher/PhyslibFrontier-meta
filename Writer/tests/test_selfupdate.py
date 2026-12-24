"""Updating the writer while it runs (writer/selfupdate.py): finding a newer version, starting again on it at a
safe point, and write-review keeping its writer and reviewer half each on the latest version.

Run from Writer/: python3 -m unittest discover -s tests
"""

import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
import selfupdate  # noqa: E402

try:
    import main
    import review
    LOADED = True
except ImportError:
    LOADED = False


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                   capture_output=True)


class Behind(unittest.TestCase):
    """Whether main has moved on from the clone, as a real git clone of a real (local) repository shows it."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.origin, self.clone = self.dir / "origin", self.dir / "clone"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        (self.origin / "a.txt").write_text("one\n")
        git(self.origin, "add", "a.txt")
        git(self.origin, "commit", "-q", "-m", "one")
        subprocess.run(["git", "clone", "-q", "--branch", "main", str(self.origin), str(self.clone)], check=True)

    def commit_upstream(self, text="two\n"):
        (self.origin / "a.txt").write_text(text)
        git(self.origin, "commit", "-q", "-am", text.strip())

    def test_up_to_date_is_not_behind(self):
        self.assertFalse(selfupdate.behind(self.clone))

    def test_a_new_commit_on_main_is(self):
        self.commit_upstream()
        self.assertTrue(selfupdate.behind(self.clone))

    def test_not_with_edits_here_or_a_rewritten_main_or_offline(self):
        self.commit_upstream()
        (self.clone / "a.txt").write_text("edited\n")
        self.assertFalse(selfupdate.behind(self.clone))          # the launcher wouldn't update it
        git(self.clone, "checkout", "-q", "a.txt")
        git(self.clone, "commit", "-q", "--allow-empty", "-m", "mine")
        self.assertFalse(selfupdate.behind(self.clone))          # not a fast-forward
        git(self.clone, "remote", "set-url", "origin", str(self.dir / "nowhere"))
        self.assertFalse(selfupdate.behind(self.clone))          # can't check: carry on


class Check(unittest.TestCase):
    def test_a_safe_point_starts_again_only_when_a_newer_version_is_out(self):
        launcher = Path(tempfile.mkdtemp()) / "physlib-frontier"
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o755)
        with mock.patch.dict(os.environ, {"PHYSLIB_FRONTIER_LAUNCHER": str(launcher)}), \
                mock.patch.object(selfupdate, "behind", return_value=False) as behind:
            selfupdate.check(Path("."), lambda text: None, now=True)
            behind.return_value = True
            with self.assertRaises(selfupdate.Restart):
                selfupdate.check(Path("."), lambda text: None, now=True)
            behind.reset_mock()
            selfupdate.check(Path("."), lambda text: None)       # looked a moment ago: not again yet
            behind.assert_not_called()

    def test_without_the_physlib_frontier_command_nothing_starts_again(self):
        with mock.patch.dict(os.environ, {"PHYSLIB_FRONTIER_LAUNCHER": ""}), \
                mock.patch.object(selfupdate, "behind", return_value=True):
            selfupdate.check(Path("."), lambda text: None, now=True)

    def test_starting_again(self):
        with mock.patch.dict(os.environ, {selfupdate.SUPERVISED: "1"}):
            self.assertEqual(selfupdate.restart(["work", "--loop"]), selfupdate.UPDATE_EXIT)
        with mock.patch.dict(os.environ, {selfupdate.SUPERVISED: ""}), \
                mock.patch.object(selfupdate, "launcher", return_value="/bin/physlib-frontier"), \
                mock.patch.object(selfupdate.os, "execv") as execv:
            selfupdate.restart(["work", "--loop"])
        execv.assert_called_once_with("/bin/physlib-frontier", ["/bin/physlib-frontier", "work", "--loop"])


@unittest.skipUnless(LOADED, "needs the writer's packages")
class TheWriter(unittest.TestCase):
    def args(self, **given):
        return types.SimpleNamespace(**{"loop": True, "question": None, "direction": "d", "paper": None,
                                        "no_upload": False, "change": None, "agent": None, "work_task": None, **given})

    def test_work_loop_starts_again_after_unwinding(self):
        unwound = []

        def round_(*args):
            try:
                raise selfupdate.Restart()    # a safe point found a newer version (waiting for a review, say)
            finally:
                unwound.append(True)
        with mock.patch.object(main, "focused_round", side_effect=round_), \
                mock.patch.object(selfupdate, "restart", return_value=selfupdate.UPDATE_EXIT) as restart:
            code = main.work(self.args(), {}, {}, {}, "https://frontier/P")
        self.assertEqual((code, unwound), (selfupdate.UPDATE_EXIT, [True]))
        restart.assert_called_once()

    def test_waits_are_safe_points_only_on_one_item(self):
        with mock.patch.object(selfupdate, "check") as check:
            main.RESUMABLE["on"] = False
            main.safe_point()
            check.assert_not_called()         # `work` without --loop looks after its one change: no restarting
            main.RESUMABLE["on"] = True
            main.safe_point()
            check.assert_called_once()
            main.RESUMABLE["on"] = False


@unittest.skipUnless(LOADED, "needs the writer's packages")
class TheReviewer(unittest.TestCase):
    def test_review_finishes_goes_offline_and_starts_again_on_a_newer_version(self):
        calls = []

        class Client:
            def call(self, path, body=None):
                calls.append(path)
                return {}
        folder = Path(tempfile.mkdtemp())
        with mock.patch.multiple(review, out_of_date=mock.Mock(return_value=None),
                                 ready=mock.Mock(return_value=(Client(), {"login": "alice"})),
                                 signing_key=mock.Mock(), SIGNED=folder / "signed.json", UP_TO_DATE_SECONDS=0), \
                mock.patch.object(review.desk, "review_version", return_value="v" * 24), \
                mock.patch.object(selfupdate, "can_update", return_value=True), \
                mock.patch.object(selfupdate, "behind", return_value=True), \
                mock.patch.object(selfupdate, "restart", return_value=selfupdate.UPDATE_EXIT) as restart:
            code = review.run({"arena": {"url": "https://arena"}}, {"ai": {"model": "m"}}, "claude", 1,
                              lambda text: None)
        self.assertEqual(code, selfupdate.UPDATE_EXIT)
        restart.assert_called_once()
        self.assertIn("offline", calls)
        self.assertNotIn("take", calls)       # took nothing new once a newer version was out

    def test_a_review_under_way_is_answered_before_it_goes_offline(self):
        # Going offline gives back the jobs a computer holds: done first, the answer would be refused and the
        # server would review the change itself.
        calls = []
        job = {"id": "job-1", "fingerprint": "f", "payload": {"change_number": 324, "patch_set": 2}}

        class Client:
            def call(self, path, body=None):
                calls.append(path)
                return {"job": job} if path == "take" and calls.count("take") == 1 else {}

        def review_it(*args):
            import time
            time.sleep(0.3)   # still under way when the newer version is noticed
            return {"version": "v" * 24, "security": {"decision": "pass", "reason": ""}, "pages": {}}
        folder = Path(tempfile.mkdtemp())
        with mock.patch.multiple(review, out_of_date=mock.Mock(return_value=None),
                                 ready=mock.Mock(return_value=(Client(), {"login": "alice"})),
                                 signing_key=mock.Mock(), sign=mock.Mock(return_value="sig"),
                                 answer_for=mock.Mock(side_effect=review_it), SIGNED=folder / "signed.json",
                                 UP_TO_DATE_SECONDS=0, TAKE_EVERY_SECONDS=0.01), \
                mock.patch.object(review.desk, "review_version", return_value="v" * 24), \
                mock.patch.object(review.desk, "fingerprint", return_value="f"), \
                mock.patch.object(review.local_review, "LocalReview"), \
                mock.patch.object(selfupdate, "can_update", return_value=True), \
                mock.patch.object(selfupdate, "behind", side_effect=[False] + [True] * 100), \
                mock.patch.object(selfupdate, "restart", return_value=selfupdate.UPDATE_EXIT):
            code = review.run({"arena": {"url": "https://arena"}}, {"ai": {"model": "m"}}, "claude", 1,
                              lambda text: None)
        self.assertEqual(code, selfupdate.UPDATE_EXIT)
        self.assertIn("answer", calls)
        self.assertLess(calls.index("answer"), calls.index("offline"), calls)

    def test_the_limits_hold_across_starting_again(self):
        path = Path(tempfile.mkdtemp()) / "reviews-done.json"
        now = [1000.0]
        first = review.Limits(per_hour=2, clock=lambda: now[0], path=path)
        first.count()
        first.count()
        self.assertTrue(review.Limits(per_hour=2, clock=lambda: now[0], path=path).reached())
        now[0] += 3601
        self.assertFalse(review.Limits(per_hour=2, clock=lambda: now[0], path=path).reached())


class FakeProcess:
    """A process of write-review's that exits with each of `codes` in turn, one per start."""

    def __init__(self, code, signals=None):
        self.code, self.returncode, self.signals = code, None, signals if signals is not None else []

    def poll(self):
        self.returncode = self.code
        return self.code

    def wait(self, timeout=None):
        self.returncode = 0 if self.code is None else self.code
        return self.returncode

    def send_signal(self, number):
        self.signals.append(number)
        self.code = 0

    def terminate(self):
        self.code = -15


@unittest.skipUnless(LOADED, "needs the writer's packages")
class WriteReview(unittest.TestCase):
    def test_each_half_that_asks_is_started_again_on_the_latest_version_and_the_end_is_tidy(self):
        writers = [FakeProcess(selfupdate.UPDATE_EXIT), FakeProcess(0)]       # updates once, then its loop ends
        reviewer_signals = []
        reviewers = [FakeProcess(None, reviewer_signals)]
        started, updates = [], []

        def start(args, updated=False):
            started.append((args[0], updated))
            return (writers if args[0] == "work" else reviewers).pop(0)
        with mock.patch.multiple(review, ready=mock.Mock(return_value=(None, {})),
                                 out_of_date=mock.Mock(return_value=None), start=start,
                                 update_clone=lambda log: updates.append(True)), \
                mock.patch.object(review.time, "sleep"):
            code = review.write_and_review(["--loop", "--direction", "d"], {"arena": {"url": "https://a"}},
                                           {"ai": {"model": "m"}}, "claude", 1, lambda text: None, "alice")
        self.assertEqual(code, 0)
        self.assertEqual(started, [("work", False), ("review", False), ("work", True)])
        self.assertEqual(updates, [True])
        import signal
        self.assertEqual(reviewer_signals, [signal.SIGUSR1])   # asked to finish its reviews, then stop

    def test_the_reviewer_half_stopping_doesnt_stop_the_writer(self):
        writer = FakeProcess(None)
        polls = iter([None, None, None])
        writer.poll = lambda: (setattr(writer, "returncode", code := next(polls, 0)), code)[1]
        reviewers = [FakeProcess(1), FakeProcess(None)]
        started = []

        def start(args, updated=False):
            started.append(args[0])
            return writer if args[0] == "work" else reviewers.pop(0)
        clock = iter(range(0, 10_000, 100))
        with mock.patch.multiple(review, ready=mock.Mock(return_value=(None, {})),
                                 out_of_date=mock.Mock(return_value=None), start=start), \
                mock.patch.object(review.time, "sleep"), mock.patch.object(review.time, "monotonic",
                                                                           side_effect=lambda: next(clock)):
            review.write_and_review(["--loop"], {"arena": {"url": "https://a"}}, {"ai": {"model": "m"}}, "claude", 1,
                                    lambda text: None, "alice")
        self.assertEqual(started, ["work", "review", "review"])   # started again after a pause; the writer went on


if __name__ == "__main__":
    unittest.main()
