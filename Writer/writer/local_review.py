"""The reviewers' AI checks, run on your own computer before uploading.

A change merges only if the reviewer's security check passes and every page
of the review handbooks scores 5. The writer holds itself to the same bar:
its agent reviews its own change with this module (the `review` tool) and
fixes what it finds, and the writer uploads only when the final change passes.

To be quicker than the reviewers, without lowering the bar:
- a full review runs every call at once (the reviewers run a few at a time);
- after the first full review in a round, later reviews are a review-check:
  one call that checks every point the full review raised is properly fixed.
  Pages that scored 5 keep their 5. The security check runs again alongside
  whenever the change or its description isn't exactly what it last passed,
  so what was written after the full review (CI's fixes, a scratchpad, the
  final description) is checked too. The reviewers themselves always review
  afresh.

It is the reviewer's own review: the frames, schemas and scoring rule come
from Reviewer/app/ai.py, the instructions from Reviewer/prompts/code-review.md
and Reviewer/prompts/security-check.md, the handbooks from
Reviewer/app/handbooks.py, and the model and effort from reviewer.toml. The
calls go through a backend in agents/: Claude Code on your subscription by
default, your API key with the api backend, or another model ([review]
backend in writer.toml), which judges against the same handbooks but predicts
the reviewers' Claude less closely.
"""

from __future__ import annotations

import hashlib
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agents
import prompts
from agents.base import ReviewUnavailable as AgentReviewUnavailable

REVIEWER = Path(__file__).resolve().parent.parent.parent / "Reviewer"
_spec = importlib.util.spec_from_file_location("reviewer_ai", REVIEWER / "app" / "ai.py")
ai = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ai)


CHECK_FRAME = prompts.text("review-check.md") + ai.UNTRUSTED   # Writer/prompts/review-check.md

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer"},
                    "fixed": {"type": "boolean"},
                    "note": {"type": "string"},
                },
                "required": ["number", "fixed", "note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["points"],
    "additionalProperties": False,
}


class LocalReview:
    """The reviewers' checks, asked of `backend` (a name in agents.NAMES): the api backend uses the
    reviewers' own client, the others answer each question with backend.ask_json."""

    def __init__(self, reviewer_cfg: dict, backend: str, handbooks: dict[str, dict[str, str]], api_key: str | None,
                 log=print, parallel: int = 20, writer_cfg: dict | None = None):
        self.cfg = reviewer_cfg
        self.writer_cfg = writer_cfg or {}
        self.agent = backend
        self.backend = agents.backend(backend)
        self.handbooks = handbooks
        self.log = log
        self.parallel = max(1, parallel)
        self.code_prompt = (REVIEWER / reviewer_cfg["code_review"]["prompt"]).read_text()
        self.security_instructions = (REVIEWER / reviewer_cfg["security_review"]["prompt"]).read_text()
        self.api = ai.AIReviewer(api_key, reviewer_cfg) if backend == "api" else None

    # ------------------------------------------------------------ one model call, by the review's backend

    def _ask(self, system: str, text: str, schema: dict, effort: str) -> dict:
        try:
            return self.backend.ask_json(self.writer_cfg, self.cfg, system, text, schema, effort)
        except AgentReviewUnavailable as error:
            raise ai.ReviewUnavailable(str(error)) from None

    # ------------------------------------------------------------ the two checks

    def security(self, change: str) -> dict:
        if self.api:
            return self.api.security_review(self.security_instructions, change)
        return self._ask(ai.security_prompt(self.security_instructions), change, ai.SECURITY_SCHEMA,
                         self.cfg["security_review"]["effort"])

    def page(self, handbook: str, page: str, text: str, change: str) -> dict:
        if self.api:
            return self.api.review_page(self.code_prompt, handbook, page, text, change)
        system, page_block = ai.page_prompt(self.code_prompt, handbook, page, text)
        return ai.page_result(lambda: self._ask(system, f"{change}\n\n{page_block}", ai.PAGE_SCHEMA,
                                                self.cfg["code_review"]["effort"]))

    def run(self, change: str) -> dict:
        """A full review of a described change (ai.describe_change): the security check and every page,
        all at once. {"passed", "security", "pages", "error", "kind": "full"}."""
        if len(change) > self.cfg["ai"]["max_diff_characters"]:
            return {"passed": False, "security": None, "pages": {}, "kind": "full", "error":
                    "The change is too large for the reviewers' automatic review; make it smaller."}
        keys = [(handbook, name) for handbook, items in self.handbooks.items() for name in sorted(items)]
        pages: dict[tuple[str, str], dict | Exception] = {}

        def one(key: tuple[str, str]) -> None:
            handbook, name = key
            try:
                pages[key] = self.page(handbook, name, self.handbooks[handbook][name], change)
            except ai.ReviewUnavailable as error:
                pages[key] = error

        with ThreadPoolExecutor(max_workers=self.parallel) as pool:
            security = pool.submit(self.security, change)
            list(pool.map(one, keys))
        try:
            security = security.result()
        except ai.ReviewUnavailable as error:
            return {"passed": False, "security": None, "pages": {}, "kind": "full",
                    "error": f"The security check gave no answer ({error})."}
        passed = security.get("decision") == "pass" and keys and \
            all(isinstance(r, dict) and r["score"] == 5 for r in pages.values())
        return {"passed": bool(passed), "security": security, "pages": pages, "error": None, "kind": "full",
                "security_on": fingerprint(change)}

    def check(self, change: str, full: dict) -> dict:
        """A review-check: whether the change now fixes every point of an earlier full review (`full`),
        whose security check passed. Same shape as run(), "kind": "check": a page whose points are all
        fixed scores 5, and a page that scored 5 in the full review keeps it. The security check is run
        again, alongside, whenever the change or its description isn't exactly what it last passed: what
        was written after the full review (CI's fixes, a scratchpad's update, the description written at
        the end) is checked too, as the reviewers will. Its pass then stands for that text (in `full`)."""
        if len(change) > self.cfg["ai"]["max_diff_characters"]:
            return {"passed": False, "security": None, "pages": {}, "kind": "check", "error":
                    "The change is too large for the reviewers' automatic review; make it smaller."}
        numbered = []          # (key, point) for every point of every page below 5
        blocks = []
        for key, page in sorted(full["pages"].items()):
            if isinstance(page, dict) and page["score"] == 5:
                continue
            handbook, name = key
            blocks.append(ai.page_prompt("", handbook, name, self.handbooks[handbook][name])[1])
            raised = page["points"] if isinstance(page, dict) else \
                [{"path": "", "line": 0, "point": "This page couldn't be scored; it must score 5."}]
            numbered += [(key, point) for point in raised]
        lines = []
        for number, ((handbook, name), point) in enumerate(numbered, 1):
            where = f" ({point['path']} line {point['line']})" if point["path"] else ""
            lines.append(f"{number}. [{handbook} / {name}]{where} {point['point']}")
        text = f"{change}\n\n" + "\n\n".join(blocks) + "\n\n<points>\n" + "\n".join(lines) + "\n</points>"

        again = full.get("security_on") != fingerprint(change)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fresh = pool.submit(self.security, change) if again else None
            points = pool.submit(self._check_points, text) if numbered else None
            try:
                security = fresh.result() if fresh else {**full["security"], "kept": True}
            except ai.ReviewUnavailable as error:
                return {"passed": False, "security": None, "pages": {}, "kind": "check",
                        "error": f"The security check gave no answer ({error})."}
            try:
                verdicts = {item["number"]: item for item in (points.result()["points"] if points else [])
                            if isinstance(item, dict)}
            except ai.ReviewUnavailable as error:
                return {"passed": False, "security": security, "pages": {}, "kind": "check",
                        "error": f"The review-check gave no answer ({error})."}
        if fresh and security.get("decision") == "pass":
            full["security_on"] = fingerprint(change)   # this text passed: not checked again unless it changes
        pages: dict[tuple[str, str], dict] = {}
        for key, page in full["pages"].items():
            if isinstance(page, dict) and page["score"] == 5:
                pages[key] = {**page, "kept": True}
        for number, (key, point) in enumerate(numbered, 1):
            previous = full["pages"][key]
            page = pages.setdefault(key, {"applies": True, "score": 5, "points": [],
                                          "was": previous["score"] if isinstance(previous, dict) else None})
            verdict = verdicts.get(number)
            if not (verdict and verdict.get("fixed") is True):
                note = (verdict or {}).get("note") or "The review-check gave no answer for this point."
                page["points"].append({**point, "point": f"{point['point']} (Still open: {note})"})
                page["score"] = page["was"] if page["was"] and page["was"] < 5 else 4
        passed = security.get("decision") == "pass" and all(page["score"] == 5 for page in pages.values())
        return {"passed": passed, "security": security, "pages": pages, "error": None, "kind": "check"}

    def _check_points(self, text: str) -> dict:
        effort = self.cfg["code_review"]["effort"]
        if self.api:
            return self.api._ask(CHECK_FRAME, [{"type": "text", "text": text}], CHECK_SCHEMA, effort)
        return self._ask(CHECK_FRAME, text, CHECK_SCHEMA, effort)


def distance(result: dict) -> int:
    """How far a review is from passing: the points missing to 5 on every page, more for a security
    block, a page with no score, or no review at all. The writer uses it to tell whether the agent is
    still making progress."""
    if result["error"]:
        return 1_000
    total = 50 if result["security"].get("decision") != "pass" else 0
    for page in result["pages"].values():
        total += 5 if isinstance(page, Exception) else 5 - page["score"]
    return total


def shortfall(result: dict) -> str:
    """What still keeps a review from passing, in one line."""
    if result["error"]:
        return result["error"]
    parts = [] if result["security"].get("decision") == "pass" else ["the security check blocks it"]
    for (handbook, name), page in sorted(result["pages"].items()):
        if isinstance(page, Exception):
            parts.append(f"{handbook} / {name} couldn't be scored")
        elif page["score"] < 5:
            parts.append(f"{handbook} / {name} scores {page['score']}/5")
    return "; ".join(parts) or "nothing"


def fingerprint(change: str) -> str:
    return hashlib.sha256(change.encode()).hexdigest()


def report(result: dict) -> str:
    """The review as the agent and you read it: every page's score, then what to fix."""
    if result["error"]:
        return f"Not passed: {result['error']}"
    security = result["security"]
    lines = [("PASSED: the reviewers' security check passes and every page scores 5."
              if result["passed"] else "NOT PASSED: the reviewers would send this change back."),
             *(["Review-check: whether every point of your first full review is now fixed. Pages that scored 5 "
                "there keep their 5."] if result.get("kind") == "check" else []),
             f"Security check: {security['decision']}" + (" (it already passed on exactly this text)." if security.get("kept")
                                                         else ".")
             + (f" {security['reason']}" if security["decision"] != "pass" else "")]
    by_handbook: dict[str, list[str]] = {}
    for (handbook, name), r in sorted(result["pages"].items()):
        score = "no score" if isinstance(r, Exception) else ("n/a" if not r["applies"] else f"{r['score']}/5")
        if isinstance(r, dict) and r.get("was"):
            score += f" (was {r['was']}/5)"
        by_handbook.setdefault(handbook, []).append(f"{name} {score}")
    lines += [f"{handbook} handbook: " + ", ".join(items) for handbook, items in by_handbook.items()]
    low = [(key, r) for key, r in sorted(result["pages"].items()) if isinstance(r, Exception) or r["score"] < 5]
    if low:
        lines.append("\nTo reach 5:")
        for (handbook, name), r in low:
            if isinstance(r, Exception):
                lines.append(f"{handbook} / {name}: couldn't be scored ({r}).")
                continue
            lines.append(f"{handbook} / {name} ({r['score']}/5):")
            for point in r["points"]:
                where = f"{point['path']} line {point['line']}: " if point["path"] else ""
                lines.append(f"  - {where}{point['point']}")
    return "\n".join(lines)
