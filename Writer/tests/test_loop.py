"""`work --loop` riding out a network blip: a server that can't be reached for a moment doesn't end the loop.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
try:
    import main
    LOADED = True
except ImportError:
    LOADED = False


@unittest.skipUnless(LOADED, "needs the writer's packages")
class NetworkBlips(unittest.TestCase):
    def args(self, **given):
        return types.SimpleNamespace(**{"loop": True, "question": None, "direction": None, "paper": "2104.14555",
                                        "no_upload": False, "change": None, "agent": None, "work_task": None,
                                        **given})

    def run_work(self, rounds, **given):
        logged, waits = [], []
        with mock.patch.object(main, "focused_round", side_effect=rounds), \
                mock.patch.object(main, "run_round", side_effect=rounds), \
                mock.patch.object(main, "rest", side_effect=waits.append), \
                mock.patch.object(main, "relaunch"), \
                mock.patch.object(main, "log", side_effect=logged.append):
            code = main.work(self.args(**given), {}, {}, {}, "https://frontier/P")
        return code, waits, "\n".join(logged)

    def test_a_dropped_connection_waits_and_tries_again(self):
        dropped = urllib.error.URLError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
        code, waits, logged = self.run_work([dropped, main.Unreachable("Couldn't read the open changes (timed out)."),
                                             main.StopLoop(0)])
        self.assertEqual((code, waits), (0, [300.0, 300.0]))
        self.assertIn("Couldn't reach a server", logged)
        self.assertIn("Couldn't read the open changes (timed out). Trying again in 5 minutes.", logged)

    def test_the_general_loop_too(self):
        code, waits, _ = self.run_work([ConnectionResetError("reset"), main.StopLoop(0)], paper=None)
        self.assertEqual((code, waits), (0, [300.0]))

    def test_without_loop_it_stops_with_the_message(self):
        with self.assertRaises(main.Unreachable):
            self.run_work([main.Unreachable("Couldn't claim paper 2104.14555 (timed out).")], loop=False)

    def test_your_account_unreadable_is_unreachable(self):
        with mock.patch.object(main, "gerrit_get", side_effect=urllib.error.URLError("timed out")), \
                self.assertRaises(main.Unreachable) as stop:
            main.my_account({"core": {"url": "https://frontier"}}, {})
        self.assertIn("Couldn't read your account from https://frontier", str(stop.exception.code))


class ClaimingHalfway(unittest.TestCase):
    """The note is what makes a change a claim: if it can't be posted, the change is given back at once."""

    def test_a_claim_whose_note_fails_is_given_back(self):
        calls = []

        def gerrit(cfg, env, path, body=None):
            calls.append(path)
            if path == "changes/":
                return {"_number": 317, "id": "PhyslibFrontier~317"}
            if path.endswith("/review"):
                raise urllib.error.URLError("EOF occurred in violation of protocol")
            return None
        cfg = {"core": {"url": "https://frontier.example", "project": "PhyslibFrontier", "branch": "main"}}
        with mock.patch.object(main, "gerrit_request", gerrit), mock.patch.object(main, "log"):
            with self.assertRaises(urllib.error.URLError):
                main.claim_item(cfg, {}, {}, "paper", "2104.14555", "A paper")
        self.assertEqual(calls, ["changes/", "changes/PhyslibFrontier~317/revisions/current/review",
                                 "changes/PhyslibFrontier~317/abandon"])

    def test_a_claim_left_without_its_note_is_a_leftover(self):
        claim = {"work_in_progress": True, "messages": [], "current_revision": "r1",
                 "revisions": {"r1": {"_number": 1, "commit": {"message": (
                     f"Working on paper 2104.14555: A paper\n\nA claim on the paper: {main.CLAIM_BODY}.\n\n"
                     "Task: paper\nPaper: 2104.14555\n")}}}}
        self.assertEqual(main.leftover(claim, {}), "claim")
        # Not once it has the writer's own work, or is ready for review.
        self.assertIsNone(main.leftover({**claim, "work_in_progress": False}, {}))
        worked = {**claim, "current_revision": "r2",
                  "revisions": {"r2": {"_number": 2, "commit": {"message": "Paper links\n\nTask: paper\n"}}}}
        self.assertIsNone(main.leftover(worked, {}))


if __name__ == "__main__":
    unittest.main()
