"""Which changes a writer picks up (main.first_revisable): one the reviewers sent back, or one that passed
review but can't merge because main moved on (the reviewer's conflict message), while it has updates left;
and the agent's `abandon` tool, offered only when bringing a change up to date left conflicts.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
try:
    import main
    from agent import Context, make_tools
    changelog = main.changelog   # loaded by main from the reviewer's checkout
    LOADED = True
except ImportError:   # the writer's packages aren't installed here
    LOADED = False

PASSED = "Security-Check+1 Verified+1 Code-Review+1"
TASKS = {"tidy": {"name": "Tidy up", "permissions": ["./PhyslibFrontier/**"]}}


def message(minute: int, tag: str, text: str, patch_set: int) -> dict:
    return {"date": f"2026-12-17 10:{minute:02d}:00.000000000", "tag": tag, "message": text, "_revision_number": patch_set}


def verdict(patch_set: int, votes: str = PASSED) -> dict:
    return message(patch_set, changelog.REVIEWER, f"Patch Set {patch_set}: {votes}\n\nReview.", patch_set)


def conflict(patch_set: int) -> dict:
    return message(patch_set + 30, changelog.CONFLICT, "Passed review, but it can't merge.", patch_set)


def change(messages: list[dict], patch_set: int, number: int = 5) -> dict:
    return {"_number": number, "status": "NEW", "owner": {"_account_id": 1}, "current_revision": "r",
            "messages": messages, "revisions": {"r": {"_number": patch_set, "uploader": {"_account_id": 1},
                                                      "commit": {"message": "Title\n\nTask: tidy\n"}}}}


@unittest.skipUnless(LOADED, "needs the writer's packages")
class PickingUp(unittest.TestCase):
    def setUp(self):
        main.reviewer_cfg_cache["cfg"] = tomllib.loads((WRITER.parent / "Reviewer" / "reviewer.toml").read_text())

    def test_sent_back_or_unable_to_merge(self):
        sent_back = change([verdict(1, "Verified-1")], 1, number=1)
        approved = change([verdict(1)], 1, number=2)
        cant_merge = change([verdict(1), conflict(1)], 1, number=3)
        self.assertIs(main.first_revisable([approved, sent_back], TASKS, me=1), sent_back)
        self.assertIs(main.first_revisable([approved, cant_merge], TASKS, me=1), cant_merge)
        self.assertIsNone(main.first_revisable([approved], TASKS, me=1))   # it merges by itself

    def test_updates_have_their_own_limit(self):
        # Seven patch sets sent back would be the end of a change before it passed review; an update isn't.
        many = [verdict(k, "Verified-1") for k in range(1, 8)] + [verdict(8), conflict(8)]
        self.assertIsNotNone(main.first_revisable([change(many, 8)], TASKS, me=1))
        out = [m for k in range(1, 6) for m in (verdict(k), conflict(k))]   # passed, then 4 updates
        self.assertIsNone(main.first_revisable([change(out, 5)], TASKS, me=1))
        with self.assertRaises(SystemExit):
            main.first_revisable([change(out, 5)], TASKS, me=1, number=5)

    def test_someone_elses_change_only_once_it_passed_the_security_check(self):
        failed_ci = change([verdict(1, "Verified-1")], 1)   # sent back before the security check ran
        self.assertIs(main.first_revisable([failed_ci], TASKS, me=1), failed_ci)   # its owner may
        self.assertIsNone(main.first_revisable([failed_ci], TASKS, me=2))         # no one else
        checked = change([verdict(1, "Security-Check+1 Verified-1")], 1)
        self.assertIs(main.first_revisable([checked], TASKS, me=2), checked)

    def test_someone_elses_change_given_up_on_is_left_to_its_owner(self):
        sent_back = change([verdict(1, "Security-Check+1 Verified-1")], 1)
        with patch.object(main, "GIVEN_UP", Path(tempfile.mkdtemp()) / "given-up.json"):
            self.assertIs(main.first_revisable([sent_back], TASKS, me=2), sent_back)
            main.give_up_on(sent_back["current_revision"])
            self.assertIsNone(main.first_revisable([sent_back], TASKS, me=2))
            # A new patch set (by its owner, say) is a new start.
            newer = {**change([verdict(1, "Verified-1"), verdict(2, "Security-Check+1 Verified-1")], 2),
                     "current_revision": "r2",
                     "revisions": {"r2": {**sent_back["revisions"]["r"], "_number": 2}}}
            self.assertIs(main.first_revisable([newer], TASKS, me=2), newer)


    def test_a_stop_is_tried_again_once(self):
        with patch.object(main, "STOPPED", Path(tempfile.mkdtemp()) / "stopped.json"):
            self.assertEqual(main.stopped_again("r"), 1)   # perhaps the backend was down: try again
            self.assertEqual(main.stopped_again("other"), 1)
            self.assertEqual(main.stopped_again("r"), main.STOPS_BEFORE_GIVING_UP)   # then give up


@unittest.skipUnless(LOADED, "needs the writer's packages")
class Abandoning(unittest.TestCase):
    def tools(self, can_abandon: bool):
        ctx = Context(workspace=Mock(), sandbox=Mock(), may_change=lambda path: True, check=lambda: "",
                      can_update_dependencies=False, output_characters=1000, can_abandon=can_abandon)
        return ctx, {tool.name: tool for tool in make_tools(ctx)}

    def test_offered_only_when_there_are_conflicts(self):
        self.assertNotIn("abandon", self.tools(False)[1])
        ctx, tools = self.tools(True)
        tools["abandon"].call({"reason": "main already proves the same lemma."})
        self.assertEqual(ctx.submission["abandon"], "main already proves the same lemma.")


if __name__ == "__main__":
    unittest.main()
