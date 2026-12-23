"""The Activity dashboard: what is happening to changes on the Core server.

Reads the changes of the last DAYS days from the Core's REST API, as an
anonymous visitor (everything shown is public on the Core anyway), at most
once a minute. Each change gets a status, its three votes and its events,
shaped for the page. Names come from the commits, which are public, so the
Core's account visibility settings don't matter.

Each change's log comes from its messages: the writers' claims on questions,
directions and papers, and
the reviewer's progress, read with the same rules the writers and the
reviewer use (Reviewer/app/changelog.py, loaded from the Reviewer folder of
this checkout, with the [claims] settings of its reviewer.toml).
"""

from __future__ import annotations

from pathlib import Path

import datetime
import importlib.util
import json
import re
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

DAYS = 30
CACHE_SECONDS = 20
LABELS = (("Security-Check", "Security check"), ("Verified", "CI"), ("Code-Review", "Code review"))
TASK_LINE = re.compile(r"^Task:\s*(\S+)\s*$", re.MULTILINE)
# A question's line; changes from before questions were renamed name it with "Goal:".
QUESTION_LINE = re.compile(r"^(?:Question|Goal):\s*(\S+)\s*$", re.MULTILINE)
DIRECTION_LINE = re.compile(r"^Direction:\s*(\S+)\s*$", re.MULTILINE)
PAPER_LINE = re.compile(r"^Paper:\s*(\S+)\s*$", re.MULTILINE)
VOTE = re.compile(r"\b(Security-Check|Verified|Code-Review)([+-]\d)")

# What each task is, in a word, for the page.
TASK_KINDS = {"question": "Question", "direction": "Direction", "paper": "Paper", "clean-up": "Clean-up",
              "bump": "Bump", "attribution": "Attribution", "add-question": "New question",
              "add-direction": "New direction", "add-paper": "New paper", "edit-question": "Question edited",
              "edit-direction": "Direction edited", "remove-question": "Question removed",
              "remove-direction": "Direction removed", "remove-paper": "Paper removed",
              "question-to-direction": "Question made a direction",
              "direction-to-question": "Direction made a question"}
# Task names from before questions were renamed (they were called goals), for older changes.
OLD_TASKS = {"goal": "question", "add-goal": "add-question", "edit-goal": "edit-question",
             "remove-goal": "remove-question", "goal-to-direction": "question-to-direction",
             "direction-to-goal": "direction-to-question"}


def gerrit_time(value: str) -> float:
    """Gerrit's '2026-12-13 08:56:12.000000000' (UTC) as seconds since the epoch."""
    return datetime.datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=datetime.timezone.utc).timestamp()


def votes_of(change: dict) -> dict[str, int]:
    """Each label's vote on the current patch set: 1, -1, or 0 for none yet."""
    votes = {}
    for label, name in LABELS:
        values = [v.get("value", 0) for v in change.get("labels", {}).get(label, {}).get("all", []) if v.get("value")]
        votes[name] = -1 if any(x < 0 for x in values) else 1 if any(x > 0 for x in values) else 0
    return votes


def status_of(change: dict, votes: dict[str, int]) -> tuple[str, str]:
    """(status for the colour, words for the page)."""
    if change.get("status") == "MERGED":
        return "merged", "Merged"
    if change.get("status") == "ABANDONED":
        return "abandoned", "Abandoned"
    failed = [name for name, value in votes.items() if value < 0]
    if failed:
        return "sent_back", "Sent back: " + ", ".join(failed)
    if all(value > 0 for value in votes.values()):
        return "approved", "Approved, merging"
    return "in_review", "Waiting for review"


def load_changelog(reviewer_dir: Path | None):
    """Reviewer/app/changelog.py and the reviewer's settings, or (None, {}) without the Reviewer folder."""
    path = reviewer_dir / "app" / "changelog.py" if reviewer_dir else None
    if path is None or not path.is_file():
        return None, {}
    spec = importlib.util.spec_from_file_location("changelog", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        with (reviewer_dir / "reviewer.toml").open("rb") as f:
            config = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        config = {}
    module.trust(config)   # the reviewer's messages count only from the reviewer servers' accounts
    return module, config


def body_of(text: str) -> str:
    """A message's own words, without Gerrit's "Patch Set N:" line."""
    return re.sub(r"^Patch Set \d+:[^\n]*\n*", "", text).strip()


KEY_CREDIT = re.compile(r"^AI reviewer: \S+ \(\w+\), (on (?:a key|keys|a contributed key|\d+ contributed keys|the computer of trusted reviewer)[^\n]*)$",
                        re.MULTILINE)


def events_of(change: dict, changelog=None) -> list[dict]:
    """The change's log, oldest first: the claim on what it works on, uploads, the reviewer's progress and
    verdicts, merge, abandon, restore. Each event has a short "text", and "detail" when the message
    says more. With `changelog`, a message tagged as the reviewer's or a writer's is shown only if
    its account may post it (changelog.trusted)."""
    events = []
    shown = [m for m in change.get("messages", []) if changelog is None or changelog.trusted(change, m)]
    claimed = any(m.get("tag") == "autogenerated:physlib-writer:claim" for m in shown)
    for message in sorted(shown, key=lambda m: m.get("date", "")):
        text = message.get("message", "")
        first = text.splitlines()[0] if text else ""
        tag = str(message.get("tag", ""))
        patch_set = message.get("_revision_number")
        at = gerrit_time(message["date"])
        said = body_of(text)
        if tag == "autogenerated:physlib-writer:claim":
            events.append({"at": at, "kind": "claim", "icon": "flag", "text": "Claimed by a writer", "detail": said})
        elif tag == "autogenerated:physlib-writer:more-time":
            events.append({"at": at, "kind": "claim", "icon": "hourglass", "text": said or "Asked for more time"})
        elif tag == "autogenerated:physlib-writer:working-again":
            events.append({"at": at, "kind": "claim", "icon": "pencil", "text": "Writer started revising", "detail": said})
        elif tag == "autogenerated:physlib-reviewer:conflict":
            events.append({"at": at, "kind": "sent_back", "icon": "return",
                           "text": "Can't merge: main moved on, so it needs bringing up to date", "detail": said})
        elif tag == "autogenerated:physlib-reviewer:started":
            events.append({"at": at, "kind": "progress", "icon": "search", "text": f"Reviewer started on patch set {patch_set}"})
        elif tag == "autogenerated:physlib-reviewer:stage":
            events.append({"at": at, "kind": "progress", "icon": "search", "text": said.split(" Next:")[0] or "Reviewer: next stage",
                           "detail": said})
        elif tag.startswith("autogenerated:gerrit:newWipPatchSet") and claimed and patch_set == 1:
            continue   # the claim's empty patch set: its claim message says it
        elif tag.startswith("autogenerated:gerrit:setReadyForReview") or first.startswith("Set Ready For Review"):
            continue   # comes with the upload that opens a claimed change for review
        elif tag.startswith("autogenerated:gerrit:setWorkInProgress") or first.startswith("Set Work In Progress"):
            continue   # comes with "Writer started revising"
        elif tag.startswith("autogenerated:gerrit:newPatchSet") or tag.startswith("autogenerated:gerrit:newWipPatchSet") \
                or first.startswith("Uploaded patch set"):
            if claimed and patch_set == 2:
                words = "Opened for review"
            elif patch_set == 1:
                words = "Uploaded"
            else:
                words = f"Revised: patch set {patch_set} uploaded"
            events.append({"at": at, "kind": "upload", "icon": "upload", "text": words})
        elif tag == "autogenerated:physlib-reviewer" or (tag.startswith("autogenerated:physlib-reviewer")
                                                          and tag.count(":") == 1):
            votes = dict(VOTE.findall(first))
            parts = [f"{name} {'✓' if votes.get(label, '').startswith('+') else '✗' if votes.get(label, '').startswith('-') else '–'}"
                     for label, name in LABELS if label in votes]
            failed = any(value.startswith("-") for value in votes.values())
            # Who contributed the key the review used, from its last line ("…, on a key from @alice"). Only on a
            # review that voted: only the reviewer servers can vote, so no one else can claim the credit.
            # Only the message's last line, the reviewer's own (a point's text above it can't pose as it).
            credit = KEY_CREDIT.search(text.rstrip().splitlines()[-1]) if parts and text.strip() else None
            events.append({"at": at, "kind": "sent_back" if failed else "review", "icon": "return" if failed else "check",
                           "text": (("Reviewed: " + ", ".join(parts)) if parts else "Reviewer: no vote, a person needs to look")
                                   + (f" · {credit.group(1)}" if credit else ""),
                           "detail": said})
        elif "successfully merged" in text:
            events.append({"at": at, "kind": "merged", "icon": "merge", "text": "Merged"})
        elif first.startswith("Abandoned"):
            reason = re.sub(r"^Abandoned\s*", "", text).strip()
            events.append({"at": at, "kind": "abandoned", "icon": "x", "text": "Abandoned", "detail": reason})
        elif first.startswith("Restored"):
            events.append({"at": at, "kind": "upload", "icon": "upload", "text": "Restored",
                           "detail": re.sub(r"^Restored\s*", "", text).strip()})
    return events


def shape(change: dict, public_url: str, project: str, changelog=None, config: dict | None = None,
          now: float | None = None) -> dict:
    revision = change["revisions"][change["current_revision"]]
    commit = revision.get("commit", {})
    tasks = TASK_LINE.findall(commit.get("message", ""))
    task = OLD_TASKS.get(tasks[-1], tasks[-1]) if tasks else None
    message = commit.get("message", "")
    questions = QUESTION_LINE.findall(message)
    directions, papers = DIRECTION_LINE.findall(message), PAPER_LINE.findall(message)
    votes = votes_of(change)
    status, status_text = status_of(change, votes)
    claim = progress = None
    needs_person = None
    if changelog is not None:
        claim = changelog.claim_state(change, config, now or time.time())
        if change.get("status") == "NEW":
            progress = changelog.progress(change)
            needs_person = person_needed(change, changelog)
    if change.get("status") == "NEW" and change.get("work_in_progress"):
        status, status_text = "working", "Being worked on" if claim else "Work in progress"
    elif progress:
        status_text = "Being reviewed"
    elif status == "approved" and changelog is not None and changelog.conflicted(change) is not None:
        status, status_text = "sent_back", "Approved, but can't merge: being brought up to date"
    return {
        "number": change["_number"],
        "subject": change.get("subject", ""),
        "url": f"{public_url}c/{project}/+/{change['_number']}",
        "status": status,
        "status_text": status_text,
        "task": task,
        "question": questions[-1] if questions else None,
        "direction": directions[-1] if directions else None,
        "paper": papers[-1] if papers else None,
        "kind": TASK_KINDS.get(task, task or "No task"),
        "author": (commit.get("author") or {}).get("name"),
        "owner": (change.get("owner") or {}).get("username"),
        "patch_set": revision.get("_number", 1),
        "votes": votes,
        "created": gerrit_time(change["created"]),
        "updated": gerrit_time(change["updated"]),
        "events": events_of(change, changelog),
        "claim": claim,
        "progress": progress,
        "revision": change.get("current_revision"),
        # The reviewer couldn't vote on its current patch set (why, in its words), or None.
        "needs_person": needs_person,
    }


def person_needed(change: dict, changelog) -> str | None:
    """Why the reviewer gave no verdict on a change's current patch set ("a person needs to look at it"), or
    None: its latest review of that patch set neither passed nor sent it back. Only the reviewer servers'
    messages count (changelog.trusted)."""
    if change.get("work_in_progress"):
        return None
    patch_set = changelog.current_patch_set(change)
    latest = next((v for v in reversed(changelog.verdicts(change)) if v["patch_set"] == patch_set), None)
    if latest is None or latest["passed"] or latest["failed"]:
        return None
    said = next((m.get("message", "") for m in reversed(changelog.messages(change))
                 if m.get("tag") == changelog.REVIEWER and m.get("_revision_number") == patch_set), "")
    lines = [line for line in said.splitlines()[1:] if line.strip() and not line.startswith("AI reviewer:")]
    return (" ".join(lines[:2]) or "The reviewer couldn't vote on it.")[:400]


class Activity:
    def __init__(self, public_url: str, api_url: str, project: str, clock=time.monotonic,
                 reviewer_dir: Path | None = None):
        self.public_url = public_url.rstrip("/") + "/"
        self.api_url = api_url.rstrip("/") + "/"
        self.project = project
        self.clock = clock
        self._lock = threading.Lock()
        self._fetched_at: float | None = None
        self._changes: list[dict] = []
        self.error: str | None = None
        self.changelog, self.config = load_changelog(reviewer_dir)

    def changes(self) -> list[dict]:
        with self._lock:
            if self._fetched_at is None or self.clock() - self._fetched_at > CACHE_SECONDS:
                try:
                    self._changes = self._fetch()
                    self.error = None
                except (urllib.error.URLError, OSError, ValueError, KeyError) as error:
                    self.error = f"Couldn't read the changes from the Core server ({error})."
                self._fetched_at = self.clock()
            return self._changes

    def refresh(self) -> None:
        """Read the changes afresh on the next request (after the Arena changed one)."""
        with self._lock:
            self._fetched_at = None

    def _fetch(self) -> list[dict]:
        params = [("q", f"project:{self.project} -age:{DAYS}d"), ("n", "100"), ("o", "LABELS"),
                  ("o", "MESSAGES"), ("o", "CURRENT_REVISION"), ("o", "CURRENT_COMMIT"),
                  ("o", "DETAILED_ACCOUNTS")]   # messages' authors' usernames, for changelog.trusted
        url = self.api_url + "changes/?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(urllib.request.Request(url), timeout=30) as response:
            body = response.read(20_000_000).decode().removeprefix(")]}'")
        now = time.time()
        return [shape(change, self.public_url, self.project, self.changelog, self.config, now)
                for change in json.loads(body)]
