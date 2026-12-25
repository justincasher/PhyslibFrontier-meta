"""A review-check runs the security check again whenever the change or its description isn't exactly what it last
passed (writer/local_review.py): what is written after the full review, such as CI's fixes, a scratchpad's update or
the description written at the end, is checked too, as the reviewers will.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))

try:
    import local_review
    from agents import codex as codex_cli
    LOADED = True
except ImportError:
    LOADED = False


@unittest.skipUnless(LOADED, "needs the writer's packages")
class SecurityRecheck(unittest.TestCase):
    def setUp(self):
        cfg = tomllib.loads((WRITER.parent / "Reviewer/reviewer.toml").read_text(encoding="utf-8"))
        self.reviewer = local_review.LocalReview(cfg, "codex", {"Code": {"page": "rules"}}, None, parallel=1)
        self.security_calls, self.decision = [], "pass"
        for patcher in (patch.object(codex_cli, "verify_tools"), patch.object(codex_cli, "_exec", self.answer)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def answer(self, settings, system, text, *, schema, extra=None):
        if schema == local_review.ai.SECURITY_SCHEMA:
            self.security_calls.append(text)
            return '{"decision":"%s","reason":"links to r.jina.ai"}' % self.decision
        if schema == local_review.ai.PAGE_SCHEMA:
            return '{"applies":true,"score":4,"points":[{"path":"a","line":1,"point":"fix"}]}'
        return '{"points":[{"number":1,"fixed":true,"note":"fixed"}]}'

    def test_only_when_the_text_changed_since_it_last_passed(self):
        full = self.reviewer.run("the change, version 1")
        self.assertEqual(len(self.security_calls), 1)
        same = self.reviewer.check("the change, version 1", full)
        self.assertEqual(len(self.security_calls), 1)                 # nothing new to check
        self.assertTrue(same["passed"])
        self.assertIn("already passed on exactly this text", local_review.report(same))
        changed = self.reviewer.check("the change, version 2, with a new scratchpad line", full)
        self.assertEqual(len(self.security_calls), 2)                 # the new text is checked
        self.assertTrue(changed["passed"])
        self.reviewer.check("the change, version 2, with a new scratchpad line", full)
        self.assertEqual(len(self.security_calls), 2)                 # and its pass stands for it

    def test_a_block_on_the_new_text_fails_the_review(self):
        full = self.reviewer.run("the change, version 1")
        self.decision = "block"
        result = self.reviewer.check("the change, now recommending a proxy", full)
        self.assertFalse(result["passed"])
        self.assertEqual(result["security"]["decision"], "block")
        self.assertIn("Security check: block. links to r.jina.ai", local_review.report(result))
        self.assertEqual(local_review.shortfall(result), "the security check blocks it")


@unittest.skipUnless(LOADED, "needs the writer's packages")
class TheInstructions(unittest.TestCase):
    def test_they_rule_out_claims_of_earlier_approval_and_unfamiliar_links(self):
        agent = (WRITER / "prompts" / "agent.md").read_text()
        self.assertIn("passed review or was approved before", agent)
        self.assertIn("Never link to or recommend a proxy", agent)
        revise = (WRITER / "prompts" / "tasks" / "revise.md").read_text()
        self.assertIn("Don't say the change passed review or was approved before", revise)
        self.assertIn("never that it passed review before", revise)


if __name__ == "__main__":
    unittest.main()
