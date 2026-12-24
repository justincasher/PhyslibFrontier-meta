"""Write a change to PhyslibFrontier with an AI agent, on your own computer.

    ./Writer/write work                    choose a useful task, do it, check it, upload it, and see it
                                           through review (revising it) until it merges or is abandoned
    ./Writer/write work --loop             keep making changes until Ctrl-C, revising each sent back
    ./Writer/write work --loop --question ID  keep working on one question until Ctrl-C: see each change
                                           through to merging, then make the next; once it's solved, each change
                                           improves the answer (likewise --direction ID or --paper ID)
    ./Writer/write work --task revise      improve a change the reviewers didn't accept, using their feedback
    ./Writer/write work --change N         revise change N
    ./Writer/write review                  for a trusted reviewer: do the reviewer servers' security checks
                                           and code reviews on your computer (reading changes as text; the
                                           build and CI stay on the servers) until Ctrl-C; --self-review-only
                                           for only your own changes, --max-per-hour N, --max-per-day N
    ./Writer/write review --public-key     your reviewer's public key, and a link to ask for it to be listed
    ./Writer/write write-review [work options]  for a trusted reviewer: make one change (as work, in a
                                           separate process) and review it yourself, until it merges or is
                                           abandoned; with --loop, one after another
    ./Writer/write doctor                  check that everything the writer needs is in place
    ./Writer/write list                    list the tasks
    ./Writer/write questions               list the questions, open ones first (from the Core server)
    ./Writer/write directions              list the directions
    ./Writer/write TASK                    work on a task, then upload the change for review
    ./Writer/write question                work on an open question, chosen at random (upvoted ones more often)
    ./Writer/write question --question ID  work on the question in Questions/ID/Question.md
    ./Writer/write direction               apply a direction, chosen at random
    ./Writer/write direction --direction ID  apply the direction in Directions/ID.md
    ./Writer/write papers                  list the papers, least linked first
    ./Writer/write paper                   link results of a paper, chosen at random
    ./Writer/write paper --paper ID        link results of the paper in Papers/ID/

Options:
    --agent claude  run the agent with Claude Code on your Claude subscription (the default
                    when Claude Code is installed and signed in)
    --agent codex   run it with Codex on your ChatGPT subscription (the default without
                    Claude Code, when Codex is signed in with ChatGPT)
    --agent api     run it with your Anthropic API key (./Writer/setup --api; the default
                    when neither is ready and a key is stored)
    --task TASK     with work: the task to do, instead of one chosen for you
    --note TEXT     extra directions for the agent
    --no-upload     stop before uploading, leaving the change in Writer/.data/workspace
    --yes           upload without asking first (work always does: the reviewers check it)

Each run starts from the Core server's latest code, runs the agent, runs the
reviewers' checks, and, if they pass and you agree, uploads the change with
your Gerrit account. Run ./Writer/setup once first.

A question, direction or paper is worked on by one writer at a time. Before
starting on one, the writer claims it on the Core server, with a
work-in-progress change that the real work later replaces; while it is open no
other writer takes it. (Other tasks, such as clean-up, claim nothing.) The
claim lasts an hour, and the writer asks for more time (up to three times)
while the agent works. With --loop, while the change is in review the writer
goes on with other work, holding at most two claims at once; without --loop, `work`
looks after its one change, revising it after each review until it merges or is
abandoned. With --loop and --question (or --direction, or --paper), the writer works
on that one question, direction or paper: it sees each change through like that, then
makes the next, until Ctrl-C; it starts afresh if a change is abandoned, and stops if a
change needs a person (the security check blocked it, or the reviewer couldn't vote).
A solved question is still worked on: each change then improves its answer, to make
it as good and as clear as possible. If the reviewers send it back, its
writer has an hour to start revising it, and asks for more time while it
finishes what it is doing; a sent-back change comes before new work. After
seven revisions that don't pass, it is abandoned. If its claim lapsed while it
was sent back, the writer comes back to it next time (restoring it), unless
someone else has claimed it since. The rules are in Reviewer/app/changelog.py.

Goals (questions, directions and papers) come only from the repository:
Questions/<id>/Question.md, Directions/*.md and Papers/<arXiv id>/. A question
is open until it has Evidence/Solution.lean. Every task gets all the
directions; the question, direction and paper tasks also get the one they
work on. For a paper, the
writer downloads its PDF from arxiv.org (the version in _defaults.json) and
gives it to the agent. From PhyslibArena the writer reads one thing, the vote
totals, and uses them only to choose: an entry with more upvotes is chosen
more often. The agent is never shown votes or comments.
"""

from __future__ import annotations

import argparse
import base64
import copy
import fcntl
import hashlib
import http.client
import importlib.util
import threading
import time
import json
import os
import random
import re
import shutil
import signal
import ssl
import sys
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def _stopped_quietly(kind, value, trace) -> None:
    """Ctrl-C (or write-review stopping its writer) at any moment, even while the packages below load: say
    so in a line, not a traceback."""
    if issubclass(kind, KeyboardInterrupt):
        print("\nStopped.", file=sys.stderr, flush=True)
        return
    sys.__excepthook__(kind, value, trace)


sys.excepthook = _stopped_quietly

import agents  # noqa: E402 - after the hook, which covers their loading too
import handbook  # noqa: E402
import local_review  # noqa: E402
import selfupdate  # noqa: E402
from agent import Context, make_tools, system_prompt  # noqa: E402
from agents.base import AgentError, Steps, Timeline, UsageLimit, clock_text  # noqa: E402
from agents import choice  # noqa: E402
from sandbox import DependencyError, Sandbox, check_docker
from workspace import Workspace, allowed

WRITER = Path(__file__).resolve().parent.parent
META = WRITER.parent
DATA = WRITER / ".data"
CI_SCRIPTS = META / "Reviewer" / "CI-scripts"   # the reviewers' CI scripts, which the sandbox runs
SECRETS = WRITER / "secrets"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The rules for claims and for reading a change's log, shared with the reviewer and PhyslibArena.
changelog = _load("changelog", META / "Reviewer" / "app" / "changelog.py")


# Terminal control sequences (colours, but also window titles and clipboard
# writes) from model or tool output, and other control characters.
TERMINAL_CONTROL = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
                              r"|[\x00-\x08\x0b-\x1f\x7f]")


def _print(text: str) -> None:
    print(TERMINAL_CONTROL.sub("", text), flush=True)


# The output of `work` and `review` as numbered steps (agents/base.py Timeline), set by main(); other commands
# print plainly.
OUTPUT: dict[str, Timeline | None] = {"timeline": None}


def log(message: str) -> None:
    message = TERMINAL_CONTROL.sub("", message)
    timeline = OUTPUT["timeline"]
    if timeline is None:
        print(message, flush=True)
    else:
        timeline.show(message)


ITEM_ID = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")


# A goal's status, one word in its Status file: "ongoing" or "finished". A goal without one is ongoing.
# Writers work only on ongoing goals; a change may mark its goal finished (Writer/tasks.toml).
STATUS_FILE = {"question": "Questions/{}/Status", "direction": "Directions/{}/Status", "paper": "Papers/{}/Status"}


def is_finished(workspace: Workspace, rev: str, kind: str, item_id: str) -> bool:
    text = workspace.committed_file(rev, STATUS_FILE[kind].format(item_id))
    return text is not None and text.strip() == "finished"


def questions_in(workspace: Workspace, rev: str) -> dict[str, tuple[str, bool]]:
    """Every question: its title, and whether it is solved (has Evidence/Solution.lean)."""
    found = {}
    for question_id in workspace.committed_names(rev, "Questions"):
        text = workspace.committed_file(rev, f"Questions/{question_id}/Question.md") if ITEM_ID.fullmatch(question_id) else None
        if text is not None:
            solved = workspace.committed_file(rev, f"Questions/{question_id}/Evidence/Solution.lean") is not None
            found[question_id] = (item_title(text, question_id), solved)
    return found


def directions_in(workspace: Workspace, rev: str) -> dict[str, str]:
    """Every direction's text, by ID."""
    found = {}
    for name in workspace.committed_names(rev, "Directions"):
        direction_id = name.removesuffix(".md")
        if name.endswith(".md") and ITEM_ID.fullmatch(direction_id):
            text = workspace.committed_file(rev, f"Directions/{name}")
            if text is not None:
                found[direction_id] = text
    return found


# A paper's folder: its arXiv ID, with "/" in an old-style ID written as "_".
PAPER_ID = re.compile(r"\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?_\d{7}")
PDF_LIMIT = 30_000_000


def papers_in(workspace: Workspace, rev: str) -> dict[str, tuple[str, str | None, int]]:
    """Every paper: its title, its version, and how many links it has."""
    found = {}
    for paper_id in workspace.committed_names(rev, "Papers"):
        text = workspace.committed_file(rev, f"Papers/{paper_id}/_defaults.json") if PAPER_ID.fullmatch(paper_id) else None
        if text is None:
            continue
        try:
            subject = json.loads(text).get("subject", {})
            title = subject.get("citation", {}).get("title") or f"arXiv:{paper_id}"
            version = subject.get("version")
        except (ValueError, AttributeError):
            title, version = f"arXiv:{paper_id}", None
        links = workspace.committed_file(rev, f"Papers/{paper_id}/links.jsonl") or ""
        version = version if isinstance(version, str) and re.fullmatch(r"v\d{1,3}", version) else None
        found[paper_id] = (str(title), version, sum(1 for line in links.splitlines() if line.strip()))
    return found


# ------------------------------------------------------------ revising changes after review

TASK_LINE = re.compile(r"^Task:\s*(\S+)\s*$", re.MULTILINE)
OTHERS_IDLE_DAYS = 3     # someone else's change is revised only after this long without activity
# (A claimed change for a question, direction or paper follows the claim rules instead: Reviewer/app/changelog.py.)
reviewer_cfg_cache: dict = {}


# A server that couldn't be reached, or dropped the connection part-way: a network blip, usually.
NETWORK_ERRORS = (urllib.error.URLError, ConnectionError, TimeoutError, ssl.SSLError, http.client.HTTPException)


class Unreachable(SystemExit):
    """A server (the Core, arXiv) couldn't be reached. Without --loop the writer stops with the message;
    `work --loop` waits a few minutes and tries again, so one dropped connection doesn't end it."""


def gerrit_request(cfg: dict, env: dict, path: str, body: object = None):
    """GET (or with a body, POST) the Core's REST API as you."""
    password = (SECRETS / "gerrit-http-password").read_text().strip()
    token = base64.b64encode(f"{env['GERRIT_USER']}:{password}".encode()).decode()
    url = cfg["core"]["url"].rstrip("/") + "/a/" + path.lstrip("/")
    headers = {"Authorization": f"Basic {token}"}
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers["Content-Type"] = "application/json; charset=UTF-8"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=60) as response:
        text = response.read().decode().removeprefix(")]}'")
    return json.loads(text) if text.strip() else None


def gerrit_get(cfg: dict, env: dict, path: str):
    return gerrit_request(cfg, env, path)


# ------------------------------------------------------------ claims on questions, directions and papers (Reviewer/app/changelog.py)

CHANGE_OPTIONS = "o=CURRENT_REVISION&o=CURRENT_COMMIT&o=MESSAGES&o=DETAILED_ACCOUNTS"
# In a claim's commit message: its first, empty patch set says what it is (unnoted_claim).
CLAIM_BODY = "the writer's change will replace this empty patch set"


def open_changes(cfg: dict, env: dict) -> list[dict]:
    """Every open change of the project, work in progress too."""
    core = cfg["core"]
    query = urllib.parse.quote(f"status:open project:{core['project']} branch:{core['branch']}")
    try:
        return gerrit_get(cfg, env, f"changes/?n=200&{CHANGE_OPTIONS}&q={query}") or []
    except (OSError, ValueError) as error:
        raise Unreachable(f"Couldn't read the open changes from {core['url']} ({error}).") from None


def my_account(cfg: dict, env: dict) -> int:
    try:
        return gerrit_get(cfg, env, "accounts/self")["_account_id"]
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Unreachable(f"Couldn't read your account from {cfg['core']['url']} ({error}).") from None


class Claim:
    """A claim on a question, direction, paper or the version bump: the work-in-progress change that holds it
    while the writer works on it. `item` is ("question", id), ("direction", id), ("paper", id) or changelog.BUMP."""

    def __init__(self, cfg: dict, env: dict, reviewer_cfg: dict, change: dict, item: tuple[str, str], new: bool):
        self.cfg, self.env, self.change, self.item, self.new = cfg, env, change, item, new
        self.what = changelog.describe(item)   # "question `q`", for messages
        self.rules = changelog.settings(reviewer_cfg)
        self.uploaded = False
        self._stop = threading.Event()

    @property
    def number(self) -> int:
        return self.change["_number"]

    def note(self, tag: str, message: str, work_in_progress: bool | None = None) -> None:
        """A message on the change's log, emailing no one."""
        body = {"message": message, "tag": tag, "notify": "NONE"}
        if work_in_progress:
            body["work_in_progress"] = True
        gerrit_request(self.cfg, self.env, f"changes/{self.change['id']}/revisions/current/review", body)

    def keep_alive(self) -> None:
        """While the agent works: ask for more time shortly before each hour runs out, as often as allowed."""
        interval = max(60.0, float(self.rules["hours"]) * 3600 - 900)
        times = int(self.rules["more_time"])

        def beat() -> None:
            for number in range(1, times + 1):
                if self._stop.wait(interval):
                    return
                try:
                    self.note(changelog.MORE_TIME, f"Need more time on {self.what} ({number} of {times}).")
                    log(f"Asked for more time on {self.what}, on change {self.number}: {number} of {times}.")
                except (OSError, ValueError) as error:
                    log(f"Couldn't ask for more time on {self.what}: {error}")

        threading.Thread(target=beat, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def release(self, why: str) -> None:
        """Give the item up: abandon the claim's change."""
        self.stop()
        try:
            gerrit_request(self.cfg, self.env, f"changes/{self.change['id']}/abandon",
                           {"message": f"Released by the writer: {why} {self.what[0].upper()}{self.what[1:]} is "
                                       "free again.", "notify": "NONE"})
            log(f"Released the claim on {self.what} (change {self.number}).")
        except (OSError, ValueError) as error:
            log(f"Couldn't release the claim on {self.what} (change {self.number}): {error}. "
                "It lapses by itself within the hour.")


def counts_toward_limit(change: dict, me: int) -> bool:
    """One of your claims on a question, direction or paper, which count toward `per_writer`. A claim on the
    version bump doesn't: only one writer can hold it at all."""
    item = changelog.item_of(change)
    return bool(changelog.is_claim(change) and item and item[0] not in changelog.SINGLE_ITEMS
                and (change.get("owner") or {}).get("_account_id") == me)


def claim_task(cfg: dict, env: dict, reviewer_cfg: dict, task_id: str, title: str, taken: dict) -> Claim:
    """Claim a task that is one item in itself (the version bump), before the agent starts on it: stop if another
    writer's change holds it (`taken`: each item with an open change, and that change). It doesn't count toward
    the claims a writer may hold: only one writer can hold it at all."""
    item = (task_id, changelog.SINGLE_ITEMS[task_id])
    what = changelog.describe(item)
    if item in taken:
        raise SystemExit(f"{what[0].upper()}{what[1:]} is being done by {changelog.holder(taken[item])} in change "
                         f"{taken[item]['_number']}: one writer does it at a time.")
    claim = claim_item(cfg, env, reviewer_cfg, *item, title)
    if claim is None:
        raise SystemExit(f"{what[0].upper()}{what[1:]} was just claimed by another writer.")
    return claim


def claim_item(cfg: dict, env: dict, reviewer_cfg: dict, kind: str, item_id: str, title: str) -> Claim | None:
    """Claim a question, direction or paper (`kind` "question", "direction" or "paper"): open a
    work-in-progress change for it. None if another writer claimed it first."""
    core = cfg["core"]
    item = (kind, item_id)
    word = changelog.word(kind)
    single = kind in changelog.SINGLE_ITEMS        # the version bump: one of it, nothing to name
    working_on = changelog.describe(item) if single else f"{word} {item_id}"
    # The commit message names the item as the real change will (Task: question / Question: id, and so on).
    message = (f"Working on {working_on}: {title}"[:200] + f"\n\nA claim on the {word}: {CLAIM_BODY}.\n\nTask: {kind}"
               + ("" if single else f"\n{kind.capitalize()}: {item_id}"))
    try:
        change = gerrit_request(cfg, env, "changes/", {"project": core["project"], "branch": core["branch"],
                                                       "subject": message, "work_in_progress": True})
    except (OSError, ValueError) as error:
        raise Unreachable(f"Couldn't claim {changelog.describe(item)} on {core['url']} ({error}).") from None
    claim = Claim(cfg, env, reviewer_cfg, change, item, new=True)
    hours = float(claim.rules["hours"])
    try:
        # The note is what makes the change a claim (changelog.is_claim): until it's there, nothing (no writer, the
        # reviewer, the Arena) knows the change is one, so it would hold the item with no deadline.
        claim.note(changelog.CLAIM, f"Working on {working_on}. No other writer works on it while this change is "
                                    f"open. The claim lasts until {changelog.when(time.time() + hours * 3600)}, and "
                                    f"the writer may ask for more time {claim.rules['more_time']:g} times.")
        # Someone may have claimed it at the same moment: the change opened first holds it.
        first = changelog.holders(open_changes(cfg, env), item, besides=change)
    except BaseException:   # the Core not answering, Ctrl-C: give the change back rather than leave it so
        claim.release("the writer couldn't finish claiming it.")
        raise
    if first:
        claim.release(f"{changelog.holder(first[0])} claimed it first, in change {first[0]['_number']}.")
        return None
    log(f"Claimed {claim.what}: change {claim.number}, "
        f"{core['url'].rstrip('/')}/c/{core['project']}/+/{claim.number}")
    return claim


class Watcher:
    """While a round runs: asks for more time on your claimed changes the reviewers sent back, so what
    they work on stays yours until the writer is free to revise them (your sent-back changes come first in
    every round). Checks every minute; asks when less than a quarter of an hour is left."""

    def __init__(self, cfg: dict, env: dict, reviewer_cfg: dict, busy_with):
        self.cfg, self.env, self.reviewer_cfg, self.busy_with = cfg, env, reviewer_cfg, busy_with
        self._stop = threading.Event()

    def start(self) -> "Watcher":
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        core = self.cfg["core"]
        query = urllib.parse.quote(f"status:open owner:self -is:wip project:{core['project']} branch:{core['branch']}")
        while not self._stop.wait(60):
            try:
                mine = gerrit_get(self.cfg, self.env, f"changes/?n=50&{CHANGE_OPTIONS}&q={query}") or []
            except (OSError, ValueError):
                continue
            for change in mine:
                state = changelog.claim_state(change, self.reviewer_cfg, time.time())
                if not state or state["state"] not in ("sent_back", "conflict") or state["lapsed"] \
                        or not state["more_time_left"] \
                        or change["_number"] == self.busy_with() or state["deadline"] - time.time() > 900:
                    continue
                number, times = state["more_time_used"] + 1, state["more_time_used"] + state["more_time_left"]
                try:
                    gerrit_request(self.cfg, self.env, f"changes/{change['id']}/revisions/current/review",
                                   {"message": f"Need more time on {changelog.describe((state['kind'], state['item']))} "
                                               f"({number} of {times}): the "
                                               "writer is finishing another change first, then revises this one.",
                                    "tag": changelog.MORE_TIME, "notify": "NONE"})
                    log(f"Asked for more time on change {change['_number']}, sent back while the writer is busy: "
                        f"{number} of {times}.")
                except (OSError, ValueError) as error:
                    log(f"Couldn't ask for more time on change {change['_number']}: {error}")


def find_revision(cfg: dict, env: dict, tasks: dict, number: int | None = None, come_back: bool = True) -> dict | None:
    """An open change that a writer may revise, or None: one the reviewers sent back, or one that passed
    review but can no longer merge because main has moved on (the reviewer's `conflict` message), which
    the writer brings up to date.

    Your own changes come first, then your own claimed changes the reviewer
    abandoned because a deadline passed (restored, if no one has claimed what
    they work on since: see return_to_lapsed; not with --no-upload), then other people's that have
    had no activity for OTHERS_IDLE_DAYS. A change qualifies when its latest
    patch set got Code-Review or Verified -1 (never one the security check
    blocked) or passed but can't merge, it was made for a writer task, and it has revisions (or,
    once it has passed review, updates) left under the configured limits.
    """
    core = cfg["core"]
    options = "o=CURRENT_REVISION&o=CURRENT_COMMIT&o=MESSAGES&o=DETAILED_ACCOUNTS"
    me = my_account(cfg, env)
    if number is not None:
        found = [gerrit_get(cfg, env, f"changes/{urllib.parse.quote(core['project'], safe='')}~{number}?{options}")]
        change = first_revisable(found, tasks, me, number)
        if change is None:
            raise SystemExit(f"Change {number} isn't one a writer can revise (open, made for a writer task, "
                             "and sent back by the reviewers, or approved but unable to merge).")
        return change
    wanted = (f"project:{core['project']} branch:{core['branch']} status:open -is:wip "
              "(label:Code-Review<0 OR label:Verified<0 OR label:Code-Review>0) -label:Security-Check<0")

    def query(extra: str) -> list[dict]:
        found = gerrit_get(cfg, env, "changes/?n=25&" + options + "&q=" + urllib.parse.quote(f"{wanted} {extra}"))
        random.shuffle(found)
        return found

    return (first_revisable(query("owner:self"), tasks, me) or (come_back and return_to_lapsed(cfg, env))
            or first_revisable(query(f"-owner:self age:{OTHERS_IDLE_DAYS}d label:Security-Check>0"), tasks, me))


def first_revisable(candidates: list[dict], tasks: dict, me: int, number: int | None = None) -> dict | None:
    """The first of `candidates` a writer may revise now (see find_revision). With `number` (the
    change asked for), says why it can't be instead of passing over it."""
    claim_config = reviewer_cfg_cache.get("cfg")
    max_patch_sets = 1 + int(changelog.settings(claim_config)["revisions"])
    skipped = given_up()
    for change in candidates:
        if change.get("status") != "NEW":
            continue
        if change.get("current_revision") in skipped and number is None:
            continue   # someone else's change this writer gave up on: left to its owner
        # The writer builds and runs the change it revises, on this computer: so only a patch set you
        # uploaded, or one that passed the security check (someone else's change is taken over only then).
        if not safe_to_run(change, me):
            if number is not None:
                whose = "someone else's" if (change.get("owner") or {}).get("_account_id") != me else \
                    "yours, but its latest patch set was uploaded by someone else"
                raise SystemExit(f"Change {number} is {whose}, and that patch set hasn't passed the security "
                                 "check, so the writer won't run it on this computer.")
            continue
        # A change for a question, direction or paper is only ever revised by the writer holding it,
        # and a claimed one only while its claim stands (the reviewer abandons it once the claim lapses).
        if changelog.item_of(change) and (change.get("owner") or {}).get("_account_id") != me:
            if number is not None:
                raise SystemExit(f"Change {number} works on {changelog.describe(changelog.item_of(change))}, held "
                                 f"by {changelog.holder(change)}: only its own writer revises it.")
            continue
        state = changelog.claim_state(change, claim_config, time.time())
        if state is not None:
            if state["state"] not in ("sent_back", "conflict") or state["lapsed"]:
                if number is not None:
                    raise SystemExit(f"Change {number}'s claim isn't one that can be revised now ({state['state']}"
                                     f"{', lapsed' if state['lapsed'] else ''}).")
                continue
            return change
        revision = change["revisions"][change["current_revision"]]
        task_ids = TASK_LINE.findall(revision["commit"]["message"])
        task = tasks.get(task_ids[-1]) if task_ids else None
        if task is None or task.get("made_by") == "arena":
            continue
        if changelog.needs_work(change) is None:
            if number is not None:
                raise SystemExit(f"Change {number} wasn't sent back, and can merge as it is.")
            continue
        if changelog.out_of_updates(change, claim_config):
            if number is not None:
                raise SystemExit(f"Change {number} has had all its updates after passing review; it's being abandoned.")
            continue
        if changelog.first_approval(change) is None and revision["_number"] >= max_patch_sets:
            if number is not None:
                raise SystemExit(f"Change {number} already has {revision['_number']} patch sets, the most a change gets.")
            continue
        return change
    return None


def change_size(workspace: Workspace, base: str, may_change) -> tuple[int, int]:
    """Lines a change adds and deletes since `base`, in the files it would upload, not counting the
    scratchpad (the writers' notes). `CI-check` reports it; about 500 added is the rough upper limit."""
    changed, deleted = workspace.changes(base)
    files = [path for path in changed + deleted if may_change(path) and not path.endswith("Scratchpad.md")]
    return workspace.line_counts(base, files)


def offers_abandon(revision: dict | None, conflicts: list[str], me: int) -> bool:
    """Whether the agent may abandon the change instead of revising it: only when bringing it up to date
    left conflicts, and only on the writer's own change (only its owner may abandon it)."""
    return bool(revision and conflicts) and (revision.get("owner") or {}).get("_account_id") == me


def passed_security(change: dict) -> bool:
    """Whether the reviewer's security check passed the change's latest patch set."""
    patch_set = changelog.current_patch_set(change)
    latest = next((v for v in reversed(changelog.verdicts(change)) if v["patch_set"] == patch_set), None)
    return bool(latest) and latest["votes"].get("Security-Check", 0) > 0


def safe_to_run(change: dict, me: int) -> bool:
    """Whether the writer may build and run the change's latest patch set on this computer: you uploaded it,
    or it passed the security check. Anyone may upload a patch set to any open change, so a change being
    yours doesn't make its latest patch set yours."""
    revision = change["revisions"][change["current_revision"]]
    return (revision.get("uploader") or {}).get("_account_id") == me or passed_security(change)


LAPSED_DAYS = 14   # how far back a writer looks for its own changes lost to a deadline
# Patch sets of other people's changes this writer gave up on: it can't abandon them, so it leaves them to
# their owner (or the reviewer's clean-up of idle changes) rather than try them again.
GIVEN_UP = DATA / "given-up.json"


def given_up() -> set[str]:
    try:
        return set(json.loads(GIVEN_UP.read_text()))
    except (OSError, ValueError, TypeError):
        return set()


def give_up_on(revision_id: str) -> None:
    kept = [r for r in given_up() if r != revision_id][-500:] + [revision_id]
    DATA.mkdir(exist_ok=True)
    GIVEN_UP.write_text(json.dumps(kept))


# How often the agent stopped without submitting on each patch set: once may be the backend failing for a
# while (an overloaded API, say), so the revision is tried again; twice, and the writer gives up on it.
STOPPED = DATA / "stopped.json"
STOPS_BEFORE_GIVING_UP = 2


def stopped_again(revision_id: str) -> int:
    """Count one more stop on this patch set; returns how many there have been."""
    try:
        counts = json.loads(STOPPED.read_text())
        counts = counts if isinstance(counts, dict) else {}
    except (OSError, ValueError):
        counts = {}
    counts[revision_id] = int(counts.get(revision_id, 0)) + 1
    DATA.mkdir(exist_ok=True)
    STOPPED.write_text(json.dumps(dict(list(counts.items())[-500:])))
    return counts[revision_id]


def return_to_lapsed(cfg: dict, env: dict) -> dict | None:
    """Come back to one of your claimed changes that the reviewer abandoned because a deadline passed
    while it was sent back (changelog.can_return): restore it and start revising it at once, so the
    claim stands again. Only while no one else has an open change for what it works on, and while
    you hold fewer claims than a writer may."""
    core, reviewer_cfg = cfg["core"], reviewer_cfg_cache.get("cfg")
    query = urllib.parse.quote(f"project:{core['project']} branch:{core['branch']} status:abandoned owner:self "
                               f"-age:{LAPSED_DAYS}d")
    try:
        me = my_account(cfg, env)
        lapsed = [c for c in gerrit_get(cfg, env, f"changes/?n=25&{CHANGE_OPTIONS}&q={query}") or []
                  if changelog.can_return(c, reviewer_cfg) and safe_to_run(c, me)]
    except (OSError, ValueError):
        return None
    if not lapsed:
        return None
    now_open = open_changes(cfg, env)
    mine = [c for c in now_open if counts_toward_limit(c, me)]
    if len(mine) >= int(changelog.settings(reviewer_cfg)["per_writer"]):
        return None
    path = lambda c: f"changes/{c['id']}"  # noqa: E731
    for change in sorted(lapsed, key=lambda c: c.get("updated", ""), reverse=True):
        item = changelog.item_of(change)
        if [c for c in now_open if changelog.item_of(c) == item]:
            continue   # someone has claimed it since (or has another open change for it)
        what = changelog.describe(item)
        try:
            gerrit_request(cfg, env, f"{path(change)}/restore",
                           {"message": f"Restored by its writer, to carry on revising it: no one else has claimed "
                                       f"{what} since its claim lapsed."})
            # Back to work in progress at once, with the clock restarted, so the claim stands again.
            gerrit_request(cfg, env, f"{path(change)}/revisions/current/review",
                           {"message": f"Working again on {what}, after its claim lapsed. The claim lasts until "
                                       f"{changelog.when(time.time() + float(changelog.settings(reviewer_cfg)['hours']) * 3600)}.",
                            "tag": changelog.WORKING_AGAIN, "notify": "NONE", "work_in_progress": True})
        except (OSError, ValueError) as error:
            log(f"Couldn't restore change {change['_number']} to carry on with {what}: {error}")
            continue
        # If someone claimed it in the same moment, theirs is newer: give this one back to them.
        rivals = [c for c in open_changes(cfg, env) if changelog.item_of(c) == item and c["_number"] != change["_number"]]
        if rivals:
            try:
                gerrit_request(cfg, env, f"{path(change)}/abandon",
                               {"message": f"Abandoned again by its writer: {changelog.holder(rivals[0])} claimed "
                                           f"{what} in change {rivals[0]['_number']} meanwhile.", "notify": "NONE"})
            except (OSError, ValueError, http.client.HTTPException):
                pass
            continue
        log(f"Came back to change {change['_number']} on {what}: its claim had lapsed, and no one else has "
            "claimed it since.")
        restored = gerrit_get(cfg, env, f"changes/{urllib.parse.quote(core['project'], safe='')}~{change['_number']}"
                                        f"?{CHANGE_OPTIONS}")
        restored["_came_back"] = True   # already marked "working again"
        return restored
    return None


def up_to_date_note(branch: str, conflicts: list[str], resolved: bool) -> str:
    """For the agent: the change has been put onto the latest main, and what that left to resolve."""
    note = (f"\n\n`{branch}` has moved on since this patch set was made, so the writer has put the change onto the "
            f"latest `{branch}`: the project folder holds the latest `{branch}` with this change's edits applied. ")
    if resolved:
        note += "Both sides added imports to PhyslibFrontier.lean; the writer merged them. "
    if not conflicts:
        return note + "Nothing else conflicted."
    return note + (f"These files conflict: {', '.join(conflicts)}. Each conflicting part is marked in the file, "
                   f"`<<<<<<<` to `=======` being the latest `{branch}` (what others merged since) and `=======` to "
                   f"`>>>>>>>` this change. Resolve every one, keeping what both sides meant, and remove the markers: "
                   "`CI-check` fails while any are left. If the conflicts show that the latest "
                   f"`{branch}` already does much of what this change did, or makes it pointless, call `abandon` "
                   "instead of submit, saying why.")


def heeded(author: dict | None, change: dict, me: int, reviewer_cfg: dict) -> bool:
    """Whether what `author` wrote on the change reaches the agent: only the change's owner, you, and the
    reviewer servers' accounts ([gerrit] reviewer_accounts in Reviewer/reviewer.toml). Anyone can comment
    on a change, and the agent would read what they wrote as directions."""
    author = author or {}
    owner = (change.get("owner") or {}).get("_account_id")
    accounts = reviewer_cfg.get("gerrit", {}).get("reviewer_accounts", [])
    return (author.get("_account_id") is not None and author["_account_id"] in (me, owner)) \
        or (author.get("username") is not None and author["username"] in accounts)


def review_feedback(cfg: dict, env: dict, change: dict, files: list[str], me: int, reviewer_cfg: dict) -> str:
    """What the reviewers (and the change's owner, or you) said about its latest patch set, for the agent."""
    revision = change["revisions"][change["current_revision"]]
    patch_set = revision["_number"]
    parts = [f"Change {change['_number']}, patch set {patch_set}: {change['subject']}",
             "", "Its commit message:", revision["commit"]["message"].strip(),
             "", "The files it changes:", *[f"  {path}" for path in files]]
    # The reviewer's verdicts and people's comments: not Gerrit's or the log's own notes.
    messages = [m for m in change.get("messages", []) if m.get("_revision_number") == patch_set
                and (m.get("tag") in (changelog.REVIEWER, changelog.CONFLICT)
                     or not str(m.get("tag", "")).startswith("autogenerated:"))
                and heeded(m.get("author"), change, me, reviewer_cfg)]
    for message in messages:
        author = (message.get("author") or {}).get("username", "someone")
        parts += ["", f"Review by {author}:", message.get("message", "").strip()]
    comments = gerrit_get(cfg, env, f"changes/{change['id']}/comments")
    lines = [f"  {path} line {c.get('line', 0)}: {c.get('message', '').strip()}"
             for path, items in sorted(comments.items()) for c in items
             if c.get("patch_set") == patch_set and heeded(c.get("author"), change, me, reviewer_cfg)]
    if lines:
        parts += ["", "Comments on particular lines:", *lines]
    return "\n".join(parts)[:40000]


def paper_pdf(paper_id: str, version: str | None) -> bytes:
    """The paper's PDF, from arxiv.org itself, at the version the links refer to."""
    url = f"https://arxiv.org/pdf/{paper_id.replace('_', '/')}{version or ''}"
    request = urllib.request.Request(url, headers={"User-Agent": "PhyslibFrontier-Writer"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read(PDF_LIMIT + 1)
    except (urllib.error.URLError, OSError) as error:
        raise Unreachable(f"Couldn't download {url}: {error}") from None
    if len(data) > PDF_LIMIT or not data.startswith(b"%PDF"):
        raise SystemExit(f"{url} didn't give a PDF the agent can read.")
    return data


def arena_votes(cfg: dict) -> dict[str, int]:
    """Vote totals from PhyslibArena, by "question/<id>", "direction/<id>" or "paper/<id>".

    Only the numbers are read, and only to weight the choice below. If the
    Arena can't be reached, or answers with anything else, there are no votes."""
    url = cfg.get("arena", {}).get("url", "")
    if not url.startswith("https://"):
        return {}
    try:
        request = urllib.request.Request(url.rstrip("/") + "/api/votes", headers={"User-Agent": "physlib-writer"})
        with urllib.request.urlopen(request, timeout=10) as response:
            votes = json.loads(response.read(1_000_000)).get("votes", {})
        return {item: score for item, score in votes.items() if isinstance(item, str) and type(score) is int}
    except (OSError, ValueError, AttributeError):
        return {}


def choose(options: list[str], what: str, kind: str = "", votes: dict[str, int] | None = None) -> str:
    """One of the options at random; each net upvote on the Arena counts as one more chance."""
    if not options:
        raise SystemExit(f"There is no {what} to work on.")
    votes = votes or {}
    weights = [1 + min(max(votes.get(f"{kind}/{option}", 0), 0), 100) for option in options]
    return random.choices(options, weights=weights)[0]


def item_title(text: str, fallback: str) -> str:
    first = text.splitlines()[0] if text else ""
    return first[2:].strip() if first.startswith("# ") else fallback


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def read_settings() -> dict[str, str]:
    """Writer/.env: KEY="value" lines, as setup writes them (older files have no quotes)."""
    env = {}
    path = WRITER / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = re.sub(r"\\(.)", r"\1", value[1:-1])
                env[key.strip()] = value
    return env


def load_env(agent: str) -> dict[str, str]:
    env = read_settings()
    missing = [key for key in ("GERRIT_USER", "GIT_NAME", "GIT_EMAIL") if not env.get(key)]
    needed = ["gerrit-http-password"] + (["anthropic-api-key"] if agent == "api" else [])
    secrets = [name for name in needed if not (SECRETS / name).is_file()]
    if missing or secrets:
        raise SystemExit("The writer isn't set up yet. Run `physlib-frontier setup` (or ./Writer/setup from a clone)"
                         + (" with --api, to store an API key." if "anthropic-api-key" in secrets else "."))
    return env


def auto_problem(name: str, cfg: dict) -> str | None:
    """What stops `name` (claude, codex or api) running the agent when none is named, or None."""
    if name == "claude":
        status = agents.backend("claude").login_status()
        return "it isn't installed" if status is None else \
            None if status.get("loggedIn") else "it's installed but not signed in"
    if name == "codex":
        if not shutil.which("codex"):
            return "it isn't installed"
        problem = agents.backend("codex").problem(cfg)
        return problem and problem.rstrip(".")
    return None if (SECRETS / "anthropic-api-key").is_file() else "none is stored"


def choose_agent(asked: str | None, cfg: dict, reviewing: str | None = None) -> str:
    """Which backend runs the agent (agents/): --agent, or [agent] backend in writer.toml. "auto" is the first
    of Claude Code, Codex and your Anthropic API key that is ready (agents/choice.py), saying so if it isn't
    Claude Code; with none ready, it stops and says how to run each. For reviewing (`reviewing`: the command,
    review or write-review), the same three, which run the reviewer servers' own models (review.py)."""
    agent = asked or cfg["agent"].get("backend", "auto")
    if agent == "auto":
        found: dict[str, str] = {}
        for name in choice.REVIEWING if reviewing else choice.WRITING:
            problem = auto_problem(name, cfg)
            if problem is None:
                if found:
                    log(" and ".join(f"{SHORT_NAME[n]} isn't ready ({why})" for n, why in found.items())
                        + f", so this uses {choice.WHAT[name]}.")
                return name
            found[name] = problem
        raise SystemExit(choice.none_ready(found, reviewing))
    if agent not in agents.NAMES:
        raise SystemExit(f"Unknown agent `{agent}`: use {', '.join(agents.NAMES)}.")
    if agent != "claude":            # Claude Code says itself what is missing when it runs
        problem = agents.backend(agent).problem(cfg)
        if problem:
            raise SystemExit(problem)
    return agent


SHORT_NAME = {"claude": "Claude Code", "codex": "Codex", "api": "an Anthropic API key"}


def set_model(cfg: dict, agent: str, model: str) -> None:
    """--model: the model for this backend, in place of writer.toml's."""
    if agent in ("auto", "claude", "api"):
        cfg["agent"]["model"] = model
        cfg.setdefault("claude_code", {})["model"] = model
    else:
        cfg.setdefault("agents", {}).setdefault(agent, {})["model"] = model


def choose_reviewer(agent: str, cfg: dict) -> str:
    """Which backend answers the self-review: the same as writes the change ("auto"), unless
    [review] backend in writer.toml names another."""
    chosen = cfg.get("review", {}).get("backend", "auto")
    if chosen == "auto":
        return agent
    if chosen not in agents.NAMES:
        raise SystemExit(f"[review] backend `{chosen}` isn't one of auto, {', '.join(agents.NAMES)}.")
    return chosen


def resolve_task(tasks: dict, task_id: str, args) -> tuple[dict, str | None]:
    """The task and what it works on, after checking the ID and the --question/--direction/--paper options."""
    if task_id not in tasks or tasks[task_id].get("made_by") == "arena":
        raise SystemExit(f"Unknown task `{task_id}`. See ./Writer/write list.")
    task = tasks[task_id]
    works_on = task.get("works_on")
    if works_on not in (None, "question", "direction", "paper"):
        raise SystemExit(f"Task `{task_id}` works on `{works_on}`, which the writer doesn't know.")
    for kind, value in (("question", args.question), ("direction", args.direction), ("paper", args.paper)):
        if value and works_on != kind:
            raise SystemExit(f"Task `{task_id}` doesn't work on a {kind}; leave out --{kind}.")
        if value and not (PAPER_ID if kind == "paper" else ITEM_ID).fullmatch(value):
            raise SystemExit(f"That isn't a {kind} ID. See ./Writer/write {kind}s.")
    return task, works_on


# Given to the agent when it carries on with its own change after the checks found something.
CARRY_ON = """## Carrying on

You have already worked on this change: the project folder holds your work so far, and \
`<review_feedback>` says why it doesn't pass yet, from the same checks the reviewers run. Don't \
start again. Read what's there, fix every point, then call `review` until it passes and run `CI-check` until it \
passes, in that order, then \
submit. Your title and description describe the whole change as it now stands."""


# The tasks `work` chooses from, and how often: questions first, then papers and
# directions, with the occasional tidy-up. A task is left out when there is
# nothing for it to work on. (Bumping versions is left to people.)
AUTO_TASKS = {"question": 4, "paper": 2, "direction": 2, "clean-up": 1, "attribution": 1}


def pick_task(workspace: Workspace, rev: str, directions: dict, tasks: dict, taken: set[tuple[str, str]],
              full: bool) -> str:
    """A task chosen at random; a question, direction or paper only if one is free (ongoing, and not
    claimed by another writer) and you may claim another."""
    weights = dict(AUTO_TASKS)
    ongoing = lambda kind, ids: [i for i in ids if not is_finished(workspace, rev, kind, i)]  # noqa: E731
    free = {"question": ongoing("question", questions_in(workspace, rev)),
            "paper": ongoing("paper", papers_in(workspace, rev)), "direction": ongoing("direction", directions)}
    for kind, ids in free.items():
        if full or not any((kind, item_id) not in taken for item_id in ids):
            weights.pop(kind)
    names = [name for name in weights if name in tasks]
    return random.choices(names, weights=[weights[name] for name in names])[0]


def ci_fingerprint(ci_input: Path, scripts: Path, *settings: object) -> str:
    """Everything a CI run depends on: the files it is given (the change's code, the changed files, the task, the
    base's build files), the CI scripts, and `settings` (the dependencies and the build command). Two runs with
    the same fingerprint check exactly the same thing."""
    digest = hashlib.sha256(repr(settings).encode())
    for root in (ci_input, scripts):
        for path in sorted(root.rglob("*")):
            if "__pycache__" in path.parts or path.is_dir() and not path.is_symlink():
                continue
            digest.update(str(path.relative_to(root)).encode() + b"\0")
            digest.update(os.readlink(path).encode() if path.is_symlink() else path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def doesnt_build(sandbox) -> str | None:
    """Before the agent's `review`: if the change doesn't build, what to tell it instead of reviewing (a review of
    a change that doesn't build isn't worth one, and it doesn't use one up); None if it builds."""
    built = sandbox.run("lake build")
    if built.passed:
        return None
    log("  Review: not run, since the change doesn't build.")
    return ("Not reviewed, since the change doesn't build (this didn't count as one of your reviews). Fix what "
            "`lake build` reports, then call `review` again.\n\n" + build_errors(built.output))


def build_errors(output: str, limit: int = 60) -> str:
    """What a failed `lake build` says that matters: its error lines and the line after each, or else its end."""
    lines = output.splitlines()
    picked = [i for i, line in enumerate(lines) if "error" in line.lower()]
    keep = sorted({j for i in picked for j in (i, i + 1) if j < len(lines)})
    shown = [lines[j] for j in keep] if keep else lines[-limit:]
    return "\n".join(shown[:limit]) + (f"\n… ({len(shown) - limit} more lines)" if len(shown) > limit else "")


class CIProgress:
    """A CI run's progress, as it goes: a line as each script (and the build) ends, saying whether it passed and
    how long it took, and, while one runs long (the build, the question evidence's kernel check), a line each
    minute saying it's still running."""

    EVERY = 60

    def __init__(self, log, clock=time.monotonic, tick: float = 5.0):
        self.log, self.clock = log, clock
        self.current: tuple[str, int, int, float] | None = None
        self.said_minutes = 0
        self._stop = threading.Event()
        if tick:
            threading.Thread(target=self._ticks, args=(tick,), daemon=True).start()

    def __call__(self, name: str, number: int, total: int, result=None) -> None:
        if result is None:
            self.current, self.said_minutes = (name, number, total, self.clock()), 0
            return
        took = clock_text(self.clock() - self.current[3]) if self.current else "?"
        self.current = None
        verdict = "passed" if result.passed else f"FAILED (exit code {result.code})"
        self.log(f"    CI {number}/{total} {name}: {verdict} in {took}")

    def tick(self) -> None:
        current = self.current
        if current:
            minutes = int(self.clock() - current[3]) // self.EVERY
            if minutes > self.said_minutes:
                self.said_minutes = minutes
                self.log(f"    CI {current[1]}/{current[2]} {current[0]}: still running ({minutes}:00)")

    def _ticks(self, every: float) -> None:
        while not self._stop.wait(every):
            self.tick()

    def stop(self) -> None:
        self._stop.set()


def ci_in_order(run, failing: set[str], full: bool, scripts: set[str]) -> tuple[list, str]:
    """The CI runs for one `CI-check`, in order. `run(only)` runs the static security checks, the build and the
    scripts in `only` (None: all of them); `failing` is what failed after the build in the last full run, and
    `scripts` every script after the build. Returns (results, how): "all" when every script has run on these
    files, "failing" when only what failed last time did, after the build, as asked (not `full`), or because it
    still fails: nothing slow runs while that's so. With nothing failing, or nothing known, it runs everything."""
    if not failing:
        return run(None), "all"
    first = run(set(failing))
    if not full or not all(result.passed for _, result in first):
        return first, "failing"
    # What failed passes now: the rest, on the same files; those that just passed aren't run again.
    rest = scripts - set(failing)
    later = run(rest) if rest else [step for step in first if step[0] not in failing]
    return later + [step for step in first if step[0] in failing], "all"


def failing_after_build(results) -> set[str]:
    """The scripts after the build that failed in a full CI run. Empty if the static security checks or the build
    failed: then none of them ran, and the next run must be a full one."""
    if not any(name == "build" and result.passed for name, result in results):
        return set()
    return {name for name, result in results if not result.passed and name != "build" and not name.startswith("0")}


def ci_report(results) -> tuple[bool, str]:
    lines, passed = [], True
    for name, result in results:
        if result.passed:
            lines.append(f"{name}: passed")
        else:
            passed = False
            lines.append(f"{name}: FAILED (exit code {result.code})\n{result.output[-6000:]}")
    return passed, "\n\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("task")
    parser.add_argument("--task", dest="work_task", help="with work: the task to do (default: chosen for you)")
    parser.add_argument("--loop", action="store_true",
                        help="with work: keep going until Ctrl-C")
    parser.add_argument("--agent", choices=list(agents.NAMES),
                        help="who runs the agent: claude (your Claude subscription, the default), api (Anthropic "
                             "API key), codex (your ChatGPT subscription), ollama (a local model), openai (an "
                             "OpenAI-style API) or opencode; see writer.toml")
    parser.add_argument("--change", type=int, help="with work: revise this change, after its review")
    parser.add_argument("--model", help="the model the agent runs on: required with ollama (a model you've pulled, "
                                        "e.g. qwen3.5:9b), openai, and opencode (provider/model, e.g. "
                                        "ollama/qwen3.5:9b); for claude and api it replaces [agent] model")
    parser.add_argument("--question", help="a question's ID (default: an open question at random)")
    parser.add_argument("--goal", help=argparse.SUPPRESS)   # the old name of --question
    parser.add_argument("--direction", help="a direction's ID (default: one at random)")
    parser.add_argument("--paper", help="a paper's folder in Papers/, its arXiv ID (default: one at random)")
    parser.add_argument("--note", default="")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--public-key", action="store_true",
                        help="with review: show your reviewer's public key, for Reviewer/reviewer.toml")
    parser.add_argument("--capacity", type=int, default=1,
                        help="with review and write-review: changes to review at once (1 to 4)")
    parser.add_argument("--self-review-only", action="store_true",
                        help="with review: review only changes you uploaded yourself")
    parser.add_argument("--max-per-hour", type=int, help="with review: at most this many reviews an hour")
    parser.add_argument("--max-per-day", type=int, help="with review: at most this many reviews a day")
    parser.add_argument("--for-write-review", action="store_true", help=argparse.SUPPRESS)   # write-review's half
    args = parser.parse_args()
    if args.goal:
        raise SystemExit("--goal is now --question.")
    if args.task in ("goal", "goals"):
        raise SystemExit(f"`{args.task}` is now `{args.task.replace('goal', 'question')}`.")

    cfg = load_toml(WRITER / "writer.toml")
    if args.model:
        set_model(cfg, args.agent or cfg["agent"].get("backend", "auto"), args.model)
    reviewer_cfg = load_toml(META / "Reviewer" / "reviewer.toml")
    reviewer_cfg_cache["cfg"] = reviewer_cfg
    changelog.trust(reviewer_cfg)   # the reviewer's messages count only from the reviewer servers
    tasks = load_toml(WRITER / "tasks.toml").get("writer-task", {})

    core = cfg["core"]
    project_url = core["url"].rstrip("/") + "/" + core["project"]
    if args.task == "list":
        for task_id, task in tasks.items():
            if task.get("made_by") != "arena":
                log(f"{task_id:12} {task.get('name', '')}\n{'':12} {task.get('description', '')}\n")
        return 0
    if args.task in ("questions", "directions", "papers"):
        with tempfile.TemporaryDirectory() as scratch:
            listing = Workspace(Path(scratch))
            rev = listing.reset(project_url, core["branch"])
            if args.task == "questions":
                found = questions_in(listing, rev)
                for question_id, (title, solved) in sorted(found.items(), key=lambda item: item[1][1]):
                    mark = "  (finished)" if is_finished(listing, rev, "question", question_id) \
                        else "  (solved)" if solved else ""
                    log(f"{question_id}{mark}\n    {title}")
                if not found:
                    log("There are no questions yet.")
            elif args.task == "directions":
                for direction_id, text in directions_in(listing, rev).items():
                    mark = "  (finished)" if is_finished(listing, rev, "direction", direction_id) else ""
                    log(f"{direction_id}{mark}\n    {item_title(text, direction_id)}")
            else:
                found = papers_in(listing, rev)
                for paper_id, (title, _, links) in sorted(found.items(), key=lambda item: item[1][2]):
                    mark = ", finished" if is_finished(listing, rev, "paper", paper_id) else ""
                    log(f"{paper_id}  ({links} link{'' if links == 1 else 's'}{mark})\n    {title}")
                if not found:
                    log("There are no papers yet.")
        return 0
    if args.task == "doctor":
        return doctor(cfg, args.agent)
    # The output of work and review as numbered steps; write-review's own few lines are plain (its two halves,
    # a work and a review, number theirs), as are the listings and doctor.
    if args.task == "review" and not args.public_key:
        OUTPUT["timeline"] = Timeline("reviewer", "⟨⟩", write=_print)
    elif args.task not in ("list", "questions", "directions", "papers", "doctor", "review", "write-review"):
        OUTPUT["timeline"] = Timeline("writer", write=_print)
    if args.task in ("review", "write-review"):
        import review   # here: it loads the reviewer's desk.py, which only these commands need
        login = read_settings().get("GERRIT_USER")   # your Gerrit username is your GitHub login
        if args.public_key:
            return review.show_public_key(login)
        if not 1 <= args.capacity <= 4:
            raise SystemExit("--capacity is from 1 to 4.")
        if any(n is not None and n < 1 for n in (args.max_per_hour, args.max_per_day)):
            raise SystemExit("--max-per-hour and --max-per-day are at least 1.")
        backend = choose_agent(args.agent, cfg, reviewing=args.task)
        limits = review.Limits(args.max_per_hour, args.max_per_day, path=DATA / "reviews-done.json")
        if args.for_write_review:
            # write-review's reviewer half, in a process of its own: write-review holds the lock, and asks it to
            # finish (SIGUSR1) once its writer is done.
            if args.task != "review" or not selfupdate.supervised():
                raise SystemExit("--for-write-review is for write-review's own use.")
            done = threading.Event()
            signal.signal(signal.SIGUSR1, lambda *_: done.set())
            return review.run(cfg, reviewer_cfg, backend, args.capacity, log, until=done.is_set, own_only=True,
                              limits=limits, login=login)
        held = review.one_at_a_time(args.task)   # for as long as it runs; one of these at a time on a computer
        if args.task == "review":
            return review.run(cfg, reviewer_cfg, backend, args.capacity, log, own_only=args.self_review_only,
                              limits=limits, login=login)
        passed = strip_option(sys.argv[2:], "--capacity")   # the rest go to `work`
        for option in ("--max-per-hour", "--max-per-day"):
            passed = strip_option(passed, option)
        passed = [a for a in passed if a != "--self-review-only"]   # write-review reviews only its own anyway
        return review.write_and_review(passed, cfg, reviewer_cfg, backend, args.capacity, log, login=login,
                                       per_hour=args.max_per_hour, per_day=args.max_per_day)
    if args.task == "work":
        return work(args, cfg, reviewer_cfg, tasks, project_url)
    if args.loop or args.work_task or args.change:
        raise SystemExit("--loop, --task and --change go with work, for example: ./Writer/write work --loop")
    return run_round(args, args.task, args.yes, cfg, reviewer_cfg, tasks, project_url)


def strip_option(argv: list[str], name: str) -> list[str]:
    """The arguments without an option and its value (`--name N` or `--name=N`)."""
    kept, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg == name:
            skip = True
        elif not arg.startswith(name + "="):
            kept.append(arg)
    return kept


def run_round(args, task_id: str, yes: bool, cfg: dict, reviewer_cfg: dict, tasks: dict, project_url: str) -> int:
    """Make one change: 0 if it was uploaded (or left for you with --no-upload), 1 if not."""
    core = cfg["core"]
    if OUTPUT["timeline"]:
        OUTPUT["timeline"].restart()
        log("A new round of work. Its steps are numbered from 1, with the time since the round began.")
    if task_id == "auto":   # chosen once the latest code is in, unless an option settles it
        task_id = next((kind for kind in ("question", "direction", "paper") if getattr(args, kind)), "auto")
    if getattr(args, "change", None):
        task_id = "revise"
    if task_id not in ("auto", "revise"):
        task, works_on = resolve_task(tasks, task_id, args)
    agent = choose_agent(args.agent, cfg)
    env = load_env(agent)
    # Changes the reviewers sent back come before new work.
    revision = None
    if task_id in ("auto", "revise"):
        revision = find_revision(cfg, env, tasks, getattr(args, "change", None),
                                 come_back=not getattr(args, "no_upload", False))
        if revision is None and task_id == "revise":
            log("No change needs revising right now.")
            return 1
    if revision:
        message = revision["revisions"][revision["current_revision"]]["commit"]["message"]
        task_id = TASK_LINE.findall(message)[-1]
        args = copy.copy(args)
        for kind in ("question", "direction", "paper"):
            found = re.findall(rf"^{kind.capitalize()}:\s*(\S+)\s*$", message, re.MULTILINE)
            setattr(args, kind, found[-1] if found else None)
        task, works_on = resolve_task(tasks, task_id, args)
    check_docker()
    DATA.mkdir(exist_ok=True)
    lock = (DATA / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another ./Writer/write is already running.") from None
    held: dict = {}
    # Keep your other sent-back claims alive while this round runs (not when trying things out).
    watcher = None if getattr(args, "no_upload", False) else Watcher(
        cfg, env, reviewer_cfg, lambda: held["claim"].number if held.get("claim") else None).start()
    try:
        return _round(args, task_id, yes, cfg, reviewer_cfg, tasks, project_url, core, agent, env,
                      *((task, works_on) if task_id != "auto" else (None, None)), revision, held)
    finally:
        if watcher:
            watcher.stop()
        claim = held.get("claim")
        if claim:
            claim.stop()
            if claim.new and not claim.uploaded:
                claim.release("the writer stopped before opening a change for review.")
        lock.close()


def _round(args, task_id, yes, cfg, reviewer_cfg, tasks, project_url, core, agent, env, task, works_on,
           revision: dict | None = None, held: dict | None = None) -> int:
    held = {} if held is None else held
    # 1. Start from the Core server's latest code (or, to revise a change, from
    #    its latest patch set), and read the questions and directions from `main`.
    workspace = Workspace(DATA)
    feedback = None
    # A revision is made on the latest main, whatever its last patch set was made on: the writer keeps
    # its changes up to date. `conflicts`: files left conflicting, for the agent to resolve.
    need, conflicts, resolved, start, own = None, [], False, None, True
    if revision:
        current = revision["revisions"][revision["current_revision"]]
        need = changelog.needs_work(revision) or "sent_back"
        url = f"{core['url'].rstrip('/')}/c/{core['project']}/+/{revision['_number']}"
        log(f"Revising change {revision['_number']} (patch set {current['_number']}) after its review: "
            f"{revision['subject']}\n{url}" if need == "sent_back" else
            f"Bringing change {revision['_number']} (patch set {current['_number']}) up to date: it passed review, "
            f"but can't merge since `{core['branch']}` moved on. {revision['subject']}\n{url}")
        head, old_base = workspace.reset_to_change(project_url, core["branch"], current["ref"])
        base = main_rev = workspace.git("rev-parse", f"core/{core['branch']}").strip()
        conflicts, resolved = workspace.onto(head, main_rev)
        if old_base != main_rev:
            log(f"Put the change onto the latest `{core['branch']}`"
                + (f": it conflicts in {', '.join(conflicts)}, which the agent resolves." if conflicts else
                   ", merging the root file's imports." if resolved else "."))
        start = workspace.snapshot()
        # Only a change's owner may abandon it: another writer leaves it to them.
        me = my_account(cfg, env)
        own = (revision.get("owner") or {}).get("_account_id") == me
        changed_before, deleted_before = workspace.changes(base)
        feedback = review_feedback(cfg, env, revision, changed_before + deleted_before, me, reviewer_cfg)
        if old_base != main_rev:
            feedback += up_to_date_note(core["branch"], conflicts, resolved)
    else:
        log(f"Fetching the latest {core['project']} from {core['url']}")
        base = main_rev = workspace.reset(project_url, core["branch"])
    directions = directions_in(workspace, main_rev)
    # Claims on questions, directions and papers (not when trying things out with --no-upload):
    # who holds which now.
    claims_on = not args.no_upload
    # Who holds what (taken), and this writer's own claims (mine): needed only to choose new work. A
    # revision already holds its item, and doesn't count against the limit.
    taken, mine = {}, []
    if revision and claims_on and changelog.is_claim(revision) and changelog.item_of(revision):
        held["claim"] = Claim(cfg, env, reviewer_cfg, revision, changelog.item_of(revision), new=False)
    elif claims_on and not revision and (task_id == "auto" or works_on in changelog.ITEM_LINES
                                         or task_id in changelog.SINGLE_ITEMS):
        now_open, me = open_changes(cfg, env), my_account(cfg, env)
        # Each item with an open change, and the change opened first for it (which holds it).
        taken = {}
        for change in sorted(now_open, key=lambda c: (c.get("created", ""), c.get("_number", 0)), reverse=True):
            if changelog.item_of(change):
                taken[changelog.item_of(change)] = change
        mine = [c for c in now_open if counts_toward_limit(c, me)]
    full = len(mine) >= int(changelog.settings(reviewer_cfg)["per_writer"])
    # The version bump: claimed like a goal, so two writers never bump the versions at once.
    if task_id in changelog.SINGLE_ITEMS and claims_on and not revision:
        held["claim"] = claim_task(cfg, env, reviewer_cfg, task_id, task.get("name", task_id), taken)
    if task_id == "auto":
        task_id = pick_task(workspace, main_rev, directions, tasks, set(taken), full)
        task, works_on = resolve_task(tasks, task_id, args)
        log(f"Chose the task `{task_id}`: {task.get('name', '')}")
    log(f"Agent: {agents.backend(agent).label(cfg)}.")
    question = direction = paper = None
    document = None
    votes = arena_votes(cfg) if works_on and not (args.question or args.direction or args.paper) else {}
    given = {"question": args.question, "direction": args.direction, "paper": args.paper}.get(works_on)
    if works_on in changelog.ITEM_LINES and claims_on and not revision:
        word = changelog.word(works_on)
        if given and (works_on, given) in taken:
            other = taken[(works_on, given)]
            raise SystemExit(f"{changelog.describe((works_on, given)).capitalize()} is being worked on by "
                             f"{changelog.holder(other)} in change {other['_number']}: one writer works on a "
                             f"{word} at a time.")
        if full:
            raise SystemExit(f"You already hold {len(mine)} claims ("
                             + ", ".join(f"{changelog.describe(changelog.item_of(c))} in change {c['_number']}"
                                         for c in mine)
                             + "), as many as a writer may at once. `work` revises them if they're sent back.")

    def take(known, ids: list[str], what: str, unknown: str, title_of) -> str:
        """Choose one of `ids` (or the one asked for, which must be in `known`) and, unless revising or
        trying things out, claim it; if another writer claims it at the same moment, choose again."""
        free = [i for i in ids if (works_on, i) not in taken and not is_finished(workspace, main_rev, works_on, i)]
        while True:
            item_id = given or choose(free, what, works_on, votes)
            if item_id not in known:
                raise SystemExit(unknown.format(item_id))
            if given and not revision and is_finished(workspace, main_rev, works_on, item_id):
                raise SystemExit(f"{changelog.describe((works_on, item_id)).capitalize()} is finished, so writers no "
                                 "longer work on it. Only a maintainer can reopen it.")
            if revision or not claims_on:
                return item_id
            claim = claim_item(cfg, env, reviewer_cfg, works_on, item_id, title_of(item_id))
            if claim is not None:
                held["claim"] = claim
                return item_id
            if given or item_id not in free or len(free) == 1:
                raise SystemExit(f"{changelog.describe((works_on, item_id)).capitalize()} was just claimed by "
                                 "another writer.")
            free.remove(item_id)

    if works_on == "question":
        found = questions_in(workspace, main_rev)
        # Any ongoing question, solved or not: the question task improves a solved answer until it marks the
        # question finished (Tasks/Question/Prompt.md).
        question_id = take(found, list(found), "ongoing, unclaimed question",
                       "There is no question `{0}` (no Questions/{0}/Question.md). See ./Writer/write questions.",
                       lambda i: found[i][0])
        question = (question_id, workspace.committed_file(main_rev, f"Questions/{question_id}/Question.md"))
        log(f"Working on question `{question_id}`: {found[question_id][0]}")
    elif works_on == "direction":
        direction_id = take(directions, list(directions), "ongoing, unclaimed direction",
                            "There is no direction `{0}` (no Directions/{0}.md). See ./Writer/write directions.",
                            lambda i: item_title(directions[i], i))
        direction = (direction_id, directions[direction_id])
        log(f"Applying direction `{direction_id}`: {item_title(direction[1], direction_id)}")
    elif works_on == "paper":
        found = papers_in(workspace, main_rev)
        paper_id = take(found, list(found), "ongoing, unclaimed paper",
                        "There is no paper `{0}` (no Papers/{0}/_defaults.json). See ./Writer/write papers.",
                        lambda i: found[i][0])
        title, version, _ = found[paper_id]
        paper = (paper_id, workspace.committed_file(main_rev, f"Papers/{paper_id}/_defaults.json"))
        log(f"Linking paper `{paper_id}`: {title}\nDownloading it from arxiv.org.")
        document = (f"arXiv:{paper_id.replace('_', '/')}{version or ''}: {title}"[:500],
                    paper_pdf(paper_id, version))
    may_change = lambda path: allowed(path, task.get("permissions", []),  # noqa: E731
                                      question[0] if question else None, direction[0] if direction else None,
                                      paper[0] if paper else None)

    # 2. Dependencies, downloaded once per version, without the project's code present.
    sandbox = Sandbox(cfg, reviewer_cfg["dependencies"], workspace.root, DATA / "state")
    if not sandbox.runtime:
        log("gVisor isn't available, so commands run in an ordinary Docker container.")
    try:
        sandbox.prepare_dependencies(log)
    except DependencyError as error:
        raise SystemExit(f"The project's dependency files aren't allowed: {error}") from None

    passed_ci = {"fingerprint": None, "failing": set()}   # the last run that passed, which a run on the very same files would repeat

    def check(full: bool = True) -> str:
        """The reviewers' CI on the change. `full=False` (the agent's `CI-check` while it fixes things): after a full run
        that found failing scripts, only those again, with the static security checks and the build; otherwise,
        and with `full`, everything. A full run after one that found failing scripts runs those first, and the rest
        only once they pass: nothing slow runs while what failed still fails. Only a full run that passes counts."""
        workspace.prepare_ci_input(base, DATA / "ci-input", task_id)
        marked = workspace.marked(conflicts) if conflicts else []
        fingerprint = ci_fingerprint(DATA / "ci-input", CI_SCRIPTS, sandbox.deps_volume,
                                     reviewer_cfg["ci"]["build_command"])
        if fingerprint == passed_ci["fingerprint"] and not marked:
            # The agent's last `CI-check` passed on exactly these files: a run now could only say the same, and the
            # build and the question evidence check can take minutes.
            log("    CI: every check already passed on exactly these files; not running them again.")
            return passed_ci["report"]
        failing = set(passed_ci["failing"])

        def run(only: set[str] | None) -> list:
            progress = CIProgress(log)
            try:
                return sandbox.run_ci(reviewer_cfg["ci"]["build_command"], DATA / "ci-input", progress, only=only)
            finally:
                progress.stop()

        def conflict_note(report: str) -> str:
            return (f"These files still hold conflict markers (<<<<<<< and >>>>>>>): {', '.join(marked)}. "
                    f"Resolve them.\n\n{report}") if marked else report

        names = ", ".join(sorted(failing))
        if failing:
            log(f"    CI: first what failed in the last full run ({names}), with the static security checks and "
                "the build" + (", then, once those pass, everything else." if full else "."))
        scripts = {path.name for path in CI_SCRIPTS.iterdir()
                   if path.is_file() and os.access(path, os.X_OK) and not path.name.startswith("0")}
        results, how = ci_in_order(run, failing, full, scripts)
        passed, report = ci_report(results)
        if how == "all":
            passed_ci["failing"] = failing_after_build(results)
            if passed and not marked:
                passed_ci.update(fingerprint=fingerprint, report="All checks passed.\n\n" + report)
            return conflict_note(("All checks passed.\n\n" if passed and not marked else "Some checks failed.\n\n")
                                 + report)
        if failing_after_build(results) or passed:
            passed_ci["failing"] = failing_after_build(results)   # the build passed: what still fails
        if passed and not marked:
            return conflict_note(f"These now pass: only what failed in the last full run ({names}) was run again, "
                                 "with the static security checks and the build. When you think the change is ready, "
                                 "run `CI-check` with full=true, which runs the rest too, as the reviewers do.\n\n"
                                 + report)
        return conflict_note(f"Some still fail: what failed in the last full run ({names}) was run again first, with "
                             "the static security checks and the build" + (
                                 ", and still fails, so nothing else was run. Fix it, then run `CI-check` again"
                                 if full else "") + ".\n\n" + report)

    # 3. The agent.
    prompt_path = (WRITER / task.get("prompt", "")).resolve() if task.get("prompt") else None
    task_prompt = prompt_path.read_text() if prompt_path and prompt_path.is_file() else ""
    if task.get("prompt") and not task_prompt:
        log(f"Note: the task's prompt file {task['prompt']} doesn't exist; using its description only.")
    if revision:
        task_prompt += "\n\n" + (WRITER / "Tasks" / "Revise" / "Prompt.md").read_text()
    # The writers' notes for each other: the question's or direction's Scratchpad.md, as it is on main.
    scratchpad = None
    if question or direction:
        path = f"Questions/{question[0]}/Scratchpad.md" if question else f"Directions/{direction[0]}/Scratchpad.md"
        scratchpad = (path, workspace.committed_file(main_rev, path))
    # The reviewers' handbooks, and for a new change on a goal the writers' own page on its size (Self-Review/),
    # which only this self-review scores. Not when revising: then the change does what its review asks.
    task_handbooks = {**handbook.for_task(reviewer_cfg["code_review"], DATA, works_on, log),
                      **({} if revision else handbook.self_review(works_on))}
    # A task without its own goal, such as clean-up, may also clean up one question's evidence. The
    # reviewers then review it with that question and the Evidence handbook, so the agent gets both.
    question_handbooks = handbook.for_task(reviewer_cfg["code_review"], DATA, "question", log) \
        if not works_on and any(rule.startswith("./Questions/")
                                and not rule.endswith(("/Evidence/Challenge.lean", "/Evidence/Solution.lean"))
                                for rule in task.get("permissions", [])) else None
    handbooks = question_handbooks or task_handbooks
    system = system_prompt(task_id, task, task_prompt, question, direction, directions, handbooks, paper, feedback,
                           scratchpad)

    def commit_message(title: str, description: str) -> str:
        message = f"{title}\n\n{description}\n\nTask: {task_id}"
        if question:
            message += f"\nQuestion: {question[0]}"
        if direction:
            message += f"\nDirection: {direction[0]}"
        if paper:
            message += f"\nPaper: {paper[0]}"
        if revision:   # the same Change-Id, so Gerrit takes it as a new patch set of the same change
            message += f"\nChange-Id: {revision['change_id']}"
        elif held.get("claim"):   # the claim's change, which this replaces
            message += f"\nChange-Id: {held['claim'].change['change_id']}"
        return message

    # The reviewers' AI checks, run here: the agent's `review` tool, and the last check before uploading.
    review_backend = choose_reviewer(agent, cfg)
    if review_backend != agent:
        log(f"Self-review: {agents.backend(review_backend).label(cfg)}.")
    # A model on this computer answers one question at a time: several at once would each need
    # their own copy of its (long) context in memory.
    parallel = cfg.get("agents", {}).get(review_backend, {}).get("review_parallel", 1) \
        if review_backend in ("ollama", "opencode") else cfg.get("review", {}).get("parallel", 20)
    reviewer = local_review.LocalReview(
        reviewer_cfg, review_backend, handbooks,
        (SECRETS / "anthropic-api-key").read_text().strip() if review_backend == "api" else None, log,
        parallel, cfg)
    # "full": the round's full review, once one has scored every page. Every later review is a
    # review-check of its points (see local_review.py); the reviewers always review afresh.
    reviews = {"rounds": 0, "passed": None, "full": None, "full_handbooks": None,
               "max": cfg.get("review", {}).get("max_rounds", 3)}

    def cleaned_question() -> str | None:
        """For a task without its own goal: the one question whose files the change touches (the reviewers
        refuse more than one), as Reviewer/app/main.py's evidence_question does."""
        if not question_handbooks:
            return None
        changed, deleted = workspace.changes(base)
        questions = sorted({path.split("/")[1] for path in changed + deleted
                            if path.startswith("Questions/") and path.count("/") >= 2 and may_change(path)
                            and not path.endswith(("/Evidence/Challenge.lean", "/Evidence/Solution.lean"))})
        return questions[0] if len(questions) == 1 else None

    def local_check(change: str, indent: str = "") -> dict:
        """The round's first full review, or a review-check of that review's points."""
        # The handbooks the reviewers will use for the change as it now stands: with the Evidence
        # handbook when it cleans up a question's evidence. A check of a full review against other
        # handbooks wouldn't cover every page, so then the review is full again.
        reviewer.handbooks = question_handbooks if question_handbooks and cleaned_question() else task_handbooks
        if reviews["full"] is not None and reviews["full_handbooks"] != sorted(reviewer.handbooks):
            reviews["full"] = None
        if reviews["full"] is not None:
            log(f"{indent}Checking the points of the full review (under a minute).")
            return reviewer.check(change, reviews["full"])
        log(f"{indent}Reviewing the change as the reviewers will: every handbook page (a few minutes).")
        result = reviewer.run(change)
        # Later reviews check this one's points, so it must have scored every page, and its
        # security check must have passed (a review-check doesn't run it again).
        if not result["error"] and result["security"].get("decision") == "pass" \
                and all(isinstance(page, dict) for page in result["pages"].values()):
            reviews["full"], reviews["full_handbooks"] = result, sorted(reviewer.handbooks)
        return result

    def described(title: str, description: str) -> str:
        """The change as the reviewers' AI checks read it: what would be uploaded, with this message."""
        changed, deleted = workspace.changes(base)
        files = sorted(path for path in changed + deleted if may_change(path))
        return local_review.ai.describe_change(
            task, task_id, commit_message(title, description), files,
            workspace.diff(base, reviewer_cfg["ai"]["diff_context_lines"], files),
            question=question[1] if question else (workspace.committed_file(main_rev, f"Questions/{q}/Question.md")
                                                   if (q := cleaned_question()) else None),
            direction=direction[1] if direction else None, paper=paper[1] if paper else None)

    def review(title: str, description: str) -> str:
        broken = doesnt_build(sandbox)
        if broken:
            return broken
        if reviews["rounds"] >= reviews["max"]:
            return (f"You have used all {reviews['max']} reviews. Submit now, saying in the description what "
                    "the last review asked for that is still left. The writer reviews the final change once "
                    "more and uploads it only if that passes.")
        reviews["rounds"] += 1
        change = described(title, description)
        result = local_check(change, "  ")
        reviews["passed"] = local_review.fingerprint(change) if result["passed"] else None
        text = local_review.report(result)
        log(f"  Review {reviews['rounds']} of {reviews['max']}: {text.splitlines()[0]}")
        return f"Review {reviews['rounds']} of {reviews['max']}.\n{text}"

    ctx = Context(workspace=workspace, sandbox=sandbox, may_change=may_change, check=check,
                  can_update_dependencies=may_change("lake-manifest.json"),
                  output_characters=cfg["agent"]["output_characters"], log=log, review=review,
                  can_abandon=offers_abandon(revision, conflicts, me) if revision else False,
                  size=lambda: change_size(workspace, base, may_change))
    # 4-6. The agent works, then the reviewers' checks run on what it made: CI, then the AI review. Until
    #      both pass, the agent carries on with what they said, on the same work. It stops only if it
    #      makes no progress for a few attempts in a row, rather than use up your Claude usage.
    claim = held.get("claim")
    if claim and not claim.new and not revision.get("_came_back"):
        patch_set = revision["revisions"][revision["current_revision"]]["_number"]
        on = (f"on the review of patch set {patch_set}" if need == "sent_back" else
              f"bringing patch set {patch_set} up to date with `{core['branch']}`")
        claim.note(changelog.WORKING_AGAIN,
                   f"Working again on {claim.what}, {on}. The claim lasts "
                   f"until {changelog.when(time.time() + float(claim.rules['hours']) * 3600)}.",
                   work_in_progress=True)
        log(f"Noted on change {claim.number} that the writer is working on {claim.what} again, {on}.")
    if claim:
        claim.keep_alive()

    def upload(files: list[str], message: str) -> int:
        """7. Upload for review: a new change, or a new patch set of the change being revised."""
        log("The change, for review:\n\n" + message.strip() + "\n\nFiles:\n  " + "\n  ".join(files))
        if args.no_upload:
            log(f"\nNot uploaded (--no-upload). The change is in {workspace.root}.")
            return 0
        if not yes:
            answer = input(f"\nUpload this change to {core['url']} as {env['GERRIT_USER']}? [y/N] ")
            if answer.strip().lower() not in ("y", "yes"):
                log(f"Not uploaded. The change is in {workspace.root}.")
                return 0
        # On top of the latest main (a revision too: see Workspace.onto), with the change's Change-Id.
        workspace.commit(files, message, env["GIT_NAME"], env["GIT_EMAIL"])
        try:
            output = workspace.push(project_url, env["GERRIT_USER"], SECRETS / "gerrit-http-password",
                                    core["branch"], ready=claim is not None)
        except RuntimeError as error:
            log(f"\n{error}\nThe change is in {workspace.root}."
                + (f"\nIf the claim on {claim.what} lapsed, its change {claim.number} was abandoned."
                   if claim else ""))
            return 1
        if claim:
            claim.uploaded = True
            claim.stop()
        found = re.search(r"/\+/(\d+)", output)
        UPLOADED["number"] = claim.number if claim else revision["_number"] if revision else \
            int(found.group(1)) if found else None
        log("\nUploaded for review." if not revision else
            f"\nUploaded as a new patch set of change {revision['_number']}, for review.")
        for line in output.splitlines():
            if "http" in line:
                log("  " + line.removeprefix("remote:").strip())
        return 0

    def abandon(why: str, code: int) -> int:
        """End a revision without uploading: abandon the change (its own: freeing what it works on), so no
        writer tries it again; someone else's is left to its owner. Returns `code`."""
        UPLOADED["number"] = None
        if not revision:
            return code
        if args.no_upload:
            log(f"Change {revision['_number']} not abandoned (--no-upload).")
            return code
        if not own:
            give_up_on(revision["current_revision"])
            log(f"Change {revision['_number']} is someone else's, so it's left to its owner; this writer won't "
                "try it again.")
            return code
        why = why.rstrip(".") + "."
        if claim:
            claim.release(why)   # abandons it, and says what it worked on is free again
            return code
        try:
            gerrit_request(cfg, env, f"changes/{revision['id']}/abandon",
                           {"message": f"Abandoned by its writer: {why}", "notify": "NONE"})
            log(f"Abandoned change {revision['_number']}.")
        except (OSError, ValueError) as error:
            give_up_on(revision["current_revision"])
            log(f"Couldn't abandon change {revision['_number']} ({error}); this writer won't try it again.")
        return code

    # A change that passed review and only needed putting onto the latest main: if that left no
    # conflicts for the agent and CI passes, it is uploaded as it is, for the reviewers to review again.
    if revision and need == "conflict" and not conflicts:
        log("\nRunning the reviewers' CI checks on the change, on the latest main.")
        report = check()
        log(report)
        changed, deleted = workspace.changes(base)
        files = [path for path in changed + deleted if may_change(path)]
        if report.startswith("All checks passed") and files:
            return upload(files, revision["revisions"][revision["current_revision"]]["commit"]["message"])
        feedback += (f"\n\nOn the latest `{core['branch']}`, the change no longer passes the CI checks. Fix that; "
                     f"what they found:\n\n{report}")
    attempt, best, stalled = 0, None, 0
    current_prompt, current_feedback = task_prompt, feedback
    stall_limit = cfg.get("review", {}).get("stall_limit", 3)
    while True:
        attempt += 1
        system = system_prompt(task_id, task, current_prompt, question, direction, directions, handbooks, paper,
                               current_feedback, scratchpad)
        ctx.submission = None
        reviews["rounds"] = 0
        if attempt == 1:
            log(f"The agent starts on task `{task_id}`.")
        ctx.steps = Steps(OUTPUT["timeline"] or log)
        submission = agents.backend(agent).run(cfg, system, args.note, ctx, make_tools(ctx), document)
        if submission and not submission.get("abandon"):
            log(f"The agent submitted its change{' again' if attempt > 1 else ''}, after {ctx.steps.summary()}.")
        if submission is None:
            log(f"The agent stopped without submitting a change, after {ctx.steps.summary()}. Nothing was uploaded.")
            if revision and not args.no_upload and \
                    stopped_again(revision["current_revision"]) >= STOPS_BEFORE_GIVING_UP:
                return abandon(f"the agent stopped without revising it, {STOPS_BEFORE_GIVING_UP} times", 1)
            return 1
        if submission.get("abandon") and ctx.can_abandon:
            log(f"\nThe agent abandons change {revision['_number']} instead of bringing it up to date:\n"
                f"{submission['abandon']}")
            return abandon(f"instead of bringing it up to date with the latest `{core['branch']}`: "
                           f"{submission['abandon']}", 0)

        # What changed, limited to what the task may change.
        changed, deleted = workspace.changes(base)
        outside = [path for path in changed + deleted if not may_change(path)]
        files = [path for path in changed + deleted if may_change(path)]
        if outside:
            log("\nThese files changed but the task may not change them, so they are left out:\n  "
                + "\n  ".join(outside))
        if not files or (revision and need == "sent_back" and workspace.snapshot() == start):
            log(f"\nThe agent made no change it may upload.\n\n{submission['description']}")
            return abandon(f"it couldn't revise it: {submission['description'][:1500]}", 1)

        # The reviewers' CI, then their AI checks. As on the reviewers, every handbook page must score 5
        # and the security check must pass.
        log("Running the reviewers' CI checks on the change.")
        report = check()
        log(report if not report.startswith("All checks passed") else report.splitlines()[0])
        if not report.startswith("All checks passed"):
            what, distance, findings, still = "CI", 10_000, report, "the CI checks fail"
        else:
            final = described(submission["title"], submission["description"])
            if reviews["passed"] == local_review.fingerprint(final):
                log("\nThe agent's last review was of exactly this change, and it passed.")
                break
            log("")
            result = local_check(final)
            findings = local_review.report(result)
            log(findings)
            if result["passed"]:
                break
            what, distance, still = "the review", local_review.distance(result), local_review.shortfall(result)

        if best is None or distance < best:
            best, stalled = distance, 0
        else:
            stalled += 1
        if stalled >= stall_limit and conflicts and workspace.marked(conflicts):
            # Never upload conflict markers: the change can't be brought up to date.
            log(f"\n{stall_limit} attempts in a row haven't resolved the conflicts with the latest "
                f"`{core['branch']}`, so the writer gives up on the change.")
            return abandon(f"it couldn't resolve its conflicts with the latest `{core['branch']}` "
                           f"({', '.join(workspace.marked(conflicts))})", 1)
        if stalled >= stall_limit:
            # Upload what there is, so the work isn't lost: the reviewers review it, a writer can revise it
            # (it counts toward the change's revisions), and a person can pick it up.
            log(f"\n{stall_limit} attempts in a row haven't brought the change closer to passing, so the writer "
                f"stops working on it and uploads it as it stands, so the work isn't lost. Still to do: {still}.")
            break
        log(f"The change doesn't pass {what} yet, so the agent goes back to it with what {what} found "
            f"(its go {attempt + 1} at the change).")
        current_prompt = task_prompt + "\n\n" + CARRY_ON
        current_feedback = (f"Your change doesn't pass {what} yet. What it found:\n\n{findings}"
                            + (f"\n\nThe earlier review on Gerrit that this revision started from:\n\n{feedback}"
                               if feedback else ""))

    # Nothing about the writer's own checks goes into the commit message: the reviewers judge the
    # change afresh, and may well find it passes.
    return upload(files, commit_message(submission["title"], submission["description"]))


# ------------------------------------------------------------ work and doctor

def relaunch() -> None:
    """Between rounds of `work --loop`: if a newer version is out, start again on it (selfupdate.Restart)."""
    selfupdate.check(META, log, now=True)


# Set by `work --loop` on one question, direction or paper, which carries on where it was after starting again:
# then waiting for a review or a merge is a safe point to update at, as well as between rounds.
RESUMABLE = {"on": False}


def safe_point() -> None:
    """Somewhere nothing is under way (waiting for the reviewers, say): update here if a newer version is out."""
    if RESUMABLE["on"]:
        selfupdate.check(META, log)


def rest(seconds: float) -> None:
    """Wait, updating meanwhile if a newer version comes out (a wait between rounds is always a safe point)."""
    until = time.monotonic() + seconds
    while (left := until - time.monotonic()) > 0:
        time.sleep(min(60.0, left))
        selfupdate.check(META, log)


UPLOADED: dict = {}   # the change the last round uploaded, which `work` without --loop looks after


def wait_for_verdict(cfg: dict, env: dict, number: int) -> dict:
    """The change once the reviewers have voted on its latest patch set, or once it has closed."""
    core = cfg["core"]
    path = f"changes/{urllib.parse.quote(core['project'], safe='')}~{number}?{CHANGE_OPTIONS}"
    while True:
        try:
            change = gerrit_get(cfg, env, path)
            patch_set = changelog.current_patch_set(change)
            if change.get("status") != "NEW" or \
                    any(v["patch_set"] == patch_set for v in changelog.verdicts(change)):
                return change
        except (OSError, ValueError, http.client.HTTPException):
            pass
        time.sleep(60)
        safe_point()


def look_after(args, cfg: dict, reviewer_cfg: dict, tasks: dict, project_url: str, number: int) -> int:
    """`work` without --loop: after uploading, see the change through (see_through). 0 once it merges."""
    return 0 if see_through(args, cfg, reviewer_cfg, tasks, project_url, number) == "merged" else 1


def wait_until_closed(cfg: dict, number: int) -> dict:
    """The change once it is no longer open (the reviewer abandons a change that is out of revisions or updates)."""
    core = cfg["core"]
    path = f"changes/{urllib.parse.quote(core['project'], safe='')}~{number}?{CHANGE_OPTIONS}"
    while True:
        try:
            change = gerrit_get(cfg, read_settings(), path)
            if change.get("status") != "NEW":
                return change
        except (OSError, ValueError, http.client.HTTPException):
            pass
        time.sleep(60)
        safe_point()


def see_through(args, cfg: dict, reviewer_cfg: dict, tasks: dict, project_url: str, number: int) -> str:
    """See an uploaded change through: wait for each review, revise it when it's sent back, and bring it
    up to date when it passed but can't merge. Returns how it ended: "merged", "abandoned", "needs_person"
    (the security check blocked it, or the reviewer couldn't vote), or "unfinished" (a revision didn't
    get uploaded; the change is still open)."""
    core = cfg["core"]
    url = f"{core['url'].rstrip('/')}/c/{core['project']}/+/{number}"
    while True:
        log(f"\nWaiting for the reviewers on change {number} ({url}). Press Ctrl-C to stop; the change stays "
            "open, and `physlib-frontier work --change N` carries on with it.")
        change = wait_for_verdict(cfg, read_settings(), number)
        if change.get("status") == "MERGED":
            log(f"Change {number} is merged.")
            return "merged"
        if change.get("status") == "ABANDONED":
            log(f"Change {number} was abandoned.")
            return "abandoned"
        latest = [v for v in changelog.verdicts(change) if v["patch_set"] == changelog.current_patch_set(change)][-1]
        if latest["passed"]:
            log(f"Change {number} passed review; waiting for it to merge.")
            # Until it merges, or the reviewer says it can't, because main moved on (then it is brought up to date).
            while change.get("status") == "NEW" and changelog.needs_work(change) is None:
                time.sleep(60)
                safe_point()
                try:
                    change = gerrit_get(cfg, read_settings(), f"changes/{urllib.parse.quote(core['project'], safe='')}"
                                                              f"~{number}?{CHANGE_OPTIONS}")
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            if change["status"] != "NEW":
                log(f"Change {number} is {'merged' if change['status'] == 'MERGED' else change['status'].lower()}.")
                return "merged" if change["status"] == "MERGED" else "abandoned"
            if changelog.out_of_updates(change, reviewer_cfg):
                log(f"Change {number} can't merge and has had all its updates; waiting for the reviewer to abandon it.")
                closed = wait_until_closed(cfg, number)
                return "merged" if closed.get("status") == "MERGED" else "abandoned"
            log(f"Change {number} passed review, but can't merge since `{core['branch']}` moved on; bringing it "
                "up to date.")
        elif latest["blocked"] or not latest["failed"]:
            log(f"Change {number} needs a person to look at it (the reviewer "
                + ("blocked it at the security check)." if latest["blocked"] else "couldn't vote on it)."))
            return "needs_person"
        else:
            log(f"The reviewers sent change {number} back; revising it.")
        revise = copy.copy(args)
        revise.change = number
        try:
            code = run_round(revise, "auto", True, cfg, reviewer_cfg, tasks, project_url)
        except SystemExit as stop:   # for example, out of revisions
            log(str(stop))
            return "unfinished"
        if code != 0:
            return "unfinished"


class StopLoop(Exception):
    """`work --loop` on one question, direction or paper is done: exit with `code`."""

    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


def focus(args) -> tuple[str, str] | None:
    """The one question, direction or paper `work --loop` keeps working on (--question, --direction or --paper),
    or None. Not with --no-upload, where nothing is seen through review."""
    if not getattr(args, "loop", False) or getattr(args, "no_upload", False) or getattr(args, "change", None):
        return None
    return next(((kind, getattr(args, kind)) for kind in ("question", "direction", "paper") if getattr(args, kind, None)),
                None)


def unnoted_claim(change: dict) -> bool:
    """A claim whose note never got posted (a run stopped, or the Core didn't answer, between opening it and saying
    it's a claim): still work in progress, on its first, empty patch set, with the claim's commit message. Nothing
    was uploaded on it, and without the note it would never lapse."""
    return bool(change.get("work_in_progress")) and not changelog.is_claim(change) \
        and changelog.current_patch_set(change) == 1 and CLAIM_BODY in changelog.commit_message(change)


def leftover(change: dict, reviewer_cfg: dict) -> str | None:
    """Whether your open change is left over from a run that stopped part-way: "claim" for a claim whose
    change was never opened for review (nothing was uploaded), "revision" for a revision that stopped before
    uploading (still marked work in progress), or None."""
    if unnoted_claim(change):
        return "claim"
    state = changelog.claim_state(change, reviewer_cfg, time.time())
    if not state or state["state"] != "working":
        return None
    return "revision" if changelog.verdicts(change) else "claim"


def release_leftover(cfg: dict, env: dict, change: dict, why: str) -> None:
    """Give back a claim a stopped run left behind (as Claim.release does), so the item is free again."""
    what = changelog.describe(changelog.item_of(change))
    try:
        gerrit_request(cfg, env, f"changes/{change['id']}/abandon",
                       {"message": f"Released by the writer: {why} {what[0].upper()}{what[1:]} is free again.",
                        "notify": "NONE"})
    except (OSError, ValueError) as error:
        log(f"Couldn't give back change {change['_number']} ({error}); it lapses by itself within the hour.")


def focused_round(args, item: tuple[str, str], cfg: dict, reviewer_cfg: dict, tasks: dict,
                  project_url: str) -> int:
    """One pass of `work --loop` on one question, direction or paper (`item`): see the writer's open change
    for it through (see_through) until it merges or is abandoned; with none open, make a new change for it
    first. Returns 0 to go on (a new change next, starting afresh after an abandoned one), or 1 to try again
    after a wait. Raises StopLoop when a change needs a person. Being solved never stops it: once a question
    is solved, each change improves its answer."""
    env = load_env(choose_agent(args.agent, cfg))
    me = my_account(cfg, env)
    mine = sorted((c for c in open_changes(cfg, env)
                   if changelog.item_of(c) == tuple(item) and (c.get("owner") or {}).get("_account_id") == me),
                  key=lambda c: c["_number"])
    what = changelog.describe(tuple(item))
    left = leftover(mine[0], reviewer_cfg) if mine else None
    if left == "claim":
        # A run stopped after claiming but before uploading anything: no review will ever come for it.
        log(f"Change {mine[0]['_number']} is a claim on {what} left by a run that stopped before uploading "
            "anything; giving it back and starting afresh.")
        release_leftover(cfg, env, mine[0], "the writer stopped before opening a change for review.")
        mine = []
    elif left == "revision":
        # A run stopped part-way through revising it: back out of work in progress, so it is sent back again.
        log(f"Change {mine[0]['_number']} on {what} was being revised by a run that stopped part-way; carrying "
            "on revising it.")
        try:
            gerrit_request(cfg, env, f"changes/{mine[0]['id']}/ready",
                           {"message": "The writer stopped part-way through revising it; carrying on.",
                            "notify": "NONE"})
        except (OSError, ValueError) as error:
            log(f"Couldn't take change {mine[0]['_number']} out of work in progress ({error}); trying again later.")
            return 1
    if mine:
        number = mine[0]["_number"]
        log(f"Carrying on with change {number} on {what}.")
    else:
        UPLOADED["number"] = None
        code = run_round(args, getattr(args, "work_task", None) or "auto", True, cfg, reviewer_cfg, tasks, project_url)
        if code != 0 or not UPLOADED.get("number"):
            return 1
        number = UPLOADED["number"]
    outcome = see_through(args, cfg, reviewer_cfg, tasks, project_url, number)
    if outcome == "needs_person":
        log(f"Stopping: change {number} on {what} needs a person.")
        raise StopLoop(1)
    if outcome == "abandoned":
        log(f"Starting afresh on {what}.")
    return 0 if outcome in ("merged", "abandoned") else 1


def work(args, cfg: dict, reviewer_cfg: dict, tasks: dict, project_url: str) -> int:
    """Choose a useful task, make the change, check it and upload it. Without --loop, then look after
    that change until it merges or is abandoned; with --loop, go on to the next task meanwhile, or, on one
    question, direction or paper (--question, --direction, --paper), see each change through, then make the next."""
    task_id = args.work_task or "auto"
    if task_id != "auto":
        resolve_task(tasks, task_id, args)
    item = focus(args)
    RESUMABLE["on"] = bool(item)
    try:
        while True:
            try:
                code = (focused_round(args, item, cfg, reviewer_cfg, tasks, project_url) if item else
                        run_round(args, task_id, True, cfg, reviewer_cfg, tasks, project_url))
            except StopLoop as stop:
                return stop.code
            except (Unreachable, *NETWORK_ERRORS) as error:
                if not args.loop:
                    raise
                # A dropped connection or a server away for a moment: not a reason to end the loop.
                code, wait = None, 300.0
                message = error.code if isinstance(error, Unreachable) else f"Couldn't reach a server ({error})."
                log(f"\n{message} Trying again in 5 minutes.")
            except UsageLimit as limit:
                if not args.loop:
                    log(f"\nYour Claude usage limit is reached ({limit}). Try again later.")
                    return 75
                wait = max(600.0, limit.resets_at - time.time() + 120) if limit.resets_at else 1800.0
                code = None
                log(f"\nYour Claude usage limit is reached. Waiting until "
                    f"{time.strftime('%H:%M', time.localtime(time.time() + wait))}, then carrying on.")
            except AgentError as error:
                if not args.loop:
                    raise SystemExit(str(error)) from None
                code, wait = 1, 600.0
                log(f"\n{error}")
            if not args.loop:
                if code == 0 and UPLOADED.get("number") and not args.no_upload:
                    return look_after(args, cfg, reviewer_cfg, tasks, project_url, UPLOADED["number"])
                return code
            if code is not None:
                wait = 60.0 if code == 0 else 300.0
            log(f"\nNext round in {max(1, round(wait / 60))} minute(s). Press Ctrl-C to stop.")
            rest(wait)
            relaunch()   # returns unless a newer version is out
    except selfupdate.Restart:
        return selfupdate.restart(sys.argv[1:])
    except KeyboardInterrupt:
        log("\nStopped.")
        return 0


def doctor(cfg: dict, asked_agent: str | None) -> int:
    """Check everything the writer needs, and say how to fix what's missing."""
    import base64 as b64
    import subprocess
    import urllib.error
    import urllib.request

    problems = 0

    def report(ok: bool, what: str, fix: str = "") -> None:
        nonlocal problems
        problems += 0 if ok else 1
        log(f"  {'ok  ' if ok else 'FIX '} {what}" + (f"\n        {fix}" if fix and not ok else ""))

    log("Checking the writer:")
    home = os.environ.get("PHYSLIB_FRONTIER_HOME")
    head = subprocess.run(["git", "-C", str(META), "log", "-1", "--format=%h %cs %s"], capture_output=True,
                          text=True).stdout.strip()
    log(f"  code {head}" + (f"  (kept up to date in {home})" if home else ""))
    docker = subprocess.run(["docker", "info"], capture_output=True)
    report(docker.returncode == 0, "Docker is running", "Start Docker (Docker Desktop on macOS and Windows).")
    if docker.returncode == 0:
        image = subprocess.run(["docker", "image", "inspect", cfg["sandbox"]["image"]], capture_output=True)
        report(image.returncode == 0, "the sandbox image is built", "Run ./Writer/setup to build it.")
    env = read_settings()
    password = SECRETS / "gerrit-http-password"
    if env.get("GERRIT_USER") and password.is_file():
        token = b64.b64encode(f"{env['GERRIT_USER']}:{password.read_text().strip()}".encode()).decode()
        url = cfg["core"]["url"].rstrip("/") + "/a/accounts/self"
        try:
            urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Basic {token}"}),
                                   timeout=30)
            report(True, f"signed in to {cfg['core']['url']} as {env['GERRIT_USER']}")
        except urllib.error.HTTPError as error:
            report(False, f"Gerrit refused {env['GERRIT_USER']} (HTTP {error.code})",
                   "Make a new HTTP password and run ./Writer/setup --replace gerrit-http-password.")
        except OSError as error:
            report(False, f"can't reach {cfg['core']['url']} ({error})")
    else:
        report(False, "your Gerrit account", "Run ./Writer/setup (physlib-frontier asks on first use).")
    status = agents.backend("claude").login_status()
    if status is None:
        log("  --   Claude Code isn't installed (needed for your Claude subscription): https://claude.com/claude-code")
    elif status.get("loggedIn"):
        log(f"  ok   Claude Code is signed in ({status.get('authMethod')}"
            + (f", {status['email']}" if status.get("email") else "") + ")")
        # Nothing of yours (CLAUDE.md, memory, settings) may reach the agent or its self-review.
        leak = agents.backend("claude").isolation_problem()
        report(leak is None, "Claude Code runs the agent and the self-review with nothing of yours "
                             "(no CLAUDE.md, memory, settings or history)",
               f"{leak}. Update Claude Code (`claude update`), and report it at "
               "https://github.com/physlib-community/PhyslibFrontier-meta/issues if it persists.")
    else:
        log("  --   Claude Code isn't signed in: run `claude auth login`")
    has_key = (SECRETS / "anthropic-api-key").is_file()
    log(f"  {'ok  ' if has_key else '--  '} {'an' if has_key else 'no'} Anthropic API key stored"
        + ("" if has_key else " (only needed with --agent api)"))
    for name in ("codex", "ollama", "openai", "opencode"):
        problem = agents.backend(name).problem(cfg)
        log(f"  {'--  ' if problem else 'ok  '} --agent {name}: "
            + (problem if problem else agents.backend(name).label(cfg)))
    try:
        log(f"Agent: {choose_agent(asked_agent, cfg)}.")
    except SystemExit as error:
        report(False, "an agent to run", str(error))
    log("Everything's ready." if not problems else f"{problems} thing(s) to fix.")
    return 0 if not problems else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
