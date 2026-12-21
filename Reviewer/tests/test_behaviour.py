"""Behaviour/Reviewer.feature, checked against the reviewer's real code (Behaviour/gherkin.py runs it).

Gerrit, the Arena and the AI are replaced: changes are built here with the messages the reviewer and
the writers post, and the key process is a stand-in. Needs the reviewer's packages
(app/requirements.txt); skipped without them.

Run from the repository root: python3 -m unittest discover -s Reviewer/tests
"""

import datetime
import importlib.machinery
import importlib.util
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Behaviour"))
sys.path.insert(0, str(ROOT / "Reviewer" / "app"))
sys.path.insert(0, str(ROOT / "Reviewer" / "CI-scripts" / "lib"))
from gherkin import Steps, load  # noqa: E402

try:
    import anthropic  # noqa: F401
    import changelog
    import main
    import reviewer_keys
    import sandbox
    import static_checks
    LOADED = True
except ImportError:
    LOADED = False

PASSED = "Security-Check+1 Verified+1 Code-Review+1"
SENT_BACK = "Security-Check+1 Verified-1"
START = datetime.datetime(2026, 12, 17, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
ME, AUTHOR = 1000002, 1000010

steps = Steps()


def at(minutes: float) -> str:
    moment = datetime.datetime.fromtimestamp(START + minutes * 60, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%d %H:%M:%S.000000000")


def message(minutes: float, tag: str, text: str = "", patch_set: int = 1, author: int = ME) -> dict:
    return {"date": at(minutes), "tag": tag, "message": text, "_revision_number": patch_set,
            "author": {"_account_id": author}}


def verdict(minutes: float, patch_set: int, votes: str) -> dict:
    return message(minutes, changelog.REVIEWER, f"Patch Set {patch_set}: {votes}\n\nReview.", patch_set)


def change(messages: list[dict], patch_set: int = 1, wip: bool = False, task: str = "Task: question\nQuestion: q",
           claimed: bool = False) -> dict:
    claim = [message(0, changelog.CLAIM, "Working on question q.")] if claimed else []
    return {"_number": 79, "project": "PhyslibFrontier", "status": "NEW", "work_in_progress": wip,
            "current_revision": "abc", "owner": {"_account_id": AUTHOR}, "messages": claim + messages,
            "revisions": {"abc": {"_number": patch_set, "ref": f"refs/changes/79/79/{patch_set}",
                                  "commit": {"message": f"Title\n\n{task}\n"}}}}


def reviewer(world):
    r = main.Reviewer.__new__(main.Reviewer)   # no Gerrit, no sandbox: only what these steps need
    r.cfg, r.account_id, r.state = CFG, ME, mock.Mock(data={})
    return r


def setup(world):
    world.messages = []
    if LOADED:
        changelog._reviewer_accounts = None   # every message counts, until a scenario trusts reviewer.toml


# ------------------------------------------------------------ what a change may touch

def commit(world, message_text, files):
    world.commit, world.files = message_text, files
    world.statuses, world.deleted = [], []
    world.__dict__.setdefault("on_main", {})   # goals' Status files on main


GOAL_FOLDER = {"question": "Questions", "direction": "Directions", "paper": "Papers"}


def set_status(world, kind, item, target_kind, target, text):
    path = f"{GOAL_FOLDER[target_kind]}/{target}/Status"
    commit(world, f"Title\n\nTask: {kind}\n{kind.capitalize()}: {item}\n", [path])
    world.statuses = [(path, text)]


@steps.step('a change for the {kind} "{item}" that sets its status to "{text}"')
def sets_status(world, kind, item, text):
    set_status(world, kind, item, kind, item, text + "\n")


@steps.step('a change for the {kind} "{item}" that deletes its status')
def deletes_status(world, kind, item):
    set_status(world, kind, item, kind, item, None)


@steps.step('a change for the {kind} "{item}" that sets the status of the {other_kind} "{other}" to "{text}"')
def sets_other_status(world, kind, item, other_kind, other, text):
    set_status(world, kind, item, other_kind, other, text + "\n")


@steps.step('a maintainer removes the question "{item}" on PhyslibArena, with its status')
def removes_question(world, item):
    commit(world, f"Title\n\nTask: remove-question\nQuestion: {item}\n",
           [f"Questions/{item}/Question.md", f"Questions/{item}/Status"])
    world.statuses = [(f"Questions/{item}/Status", None)]


@steps.step('a maintainer removes the question "{item}" on PhyslibArena, with its evidence')
def removes_question_evidence(world, item):
    files = [f"Questions/{item}/Question.md", f"Questions/{item}/Evidence/Challenge.lean",
             f"Questions/{item}/Evidence/Solution.lean"]
    commit(world, f"Title\n\nTask: remove-question\nQuestion: {item}\n", files)
    world.deleted = files


@steps.step("it fails, saying only a maintainer can reopen it")
def only_maintainer(world):
    assert world.problem and "only a maintainer can reopen it" in world.problem, world.problem


@steps.step("it fails, saying the status must be one word")
def one_word(world):
    assert world.problem and "exactly one word" in world.problem, world.problem


@steps.step("a change whose commit names no task")
def no_task(world):
    commit(world, "Title\n", ["PhyslibFrontier/A.lean"])


@steps.step('a change whose commit names the task "{task}"')
def named_task(world, task):
    commit(world, f"Title\n\nTask: {task}\n", ["PhyslibFrontier/A.lean"])


@steps.step('a change for the question "{question}" that changes "{path}"')
def question_change(world, question, path):
    commit(world, f"Title\n\nTask: question\nQuestion: {question}\n", [path])


@steps.step('a change for the question "{question}" made with the old names')
def old_names_change(world, question):
    commit(world, f"Title\n\nTask: goal\nGoal: {question}\n", [f"Goals/{question}/Evidence/Basic.md"])


@steps.step('it also changes "{path}"')
def also_changes(world, path):
    world.files.append(path)


@steps.step("the reviewer checks what it touches")
def check_touches(world):
    ids = main.TASK_LINE.findall(world.commit)
    task_id = ids[-1] if ids else None
    task = TASKS.get(task_id) if task_id else None
    kind = (task or {}).get("works_on")
    line = {"question": main.QUESTION_LINE, "direction": main.DIRECTION_LINE, "paper": main.PAPER_LINE}.get(kind)
    item = main.last(line, world.commit) if line else None
    world.problem = main.old_names_problem(task_id, world.commit, world.files) \
        or main.permission_problem(task, task_id, world.commit, world.files) \
        or main.status_problem(task, world.statuses) \
        or main.finished_problem(task, kind, item, world.on_main.get(item)) \
        or main.comparator_problem(task, world.deleted)


@steps.step('the {kind} "{item}" is finished on main')
def finished_on_main(world, kind, item):
    world.on_main = {item: "finished\n"}


@steps.step('a change for the question "{question}" that deletes "{path}"')
def deletes_file(world, question, path):
    commit(world, f"Title\n\nTask: question\nQuestion: {question}\n", [path])
    world.deleted = [path]


@steps.step('a maintainer edits the question "{item}" on PhyslibArena')
def arena_edits(world, item):
    commit(world, f"Title\n\nTask: edit-question\nQuestion: {item}\nApproved-by: alice\n",
           [f"Questions/{item}/Question.md"])


@steps.step("it fails, saying the question is finished")
def says_finished(world):
    assert world.problem and "is finished" in world.problem and "Only a maintainer can reopen it" in world.problem, \
        world.problem


@steps.step("it fails, saying only a maintainer can delete it")
def says_only_maintainer_deletes(world):
    assert world.problem and "only a maintainer can" in world.problem and "deletes" in world.problem, world.problem


@steps.step("it fails, saying the commit must name a task")
def must_name(world):
    assert world.problem and "doesn't name a task" in world.problem, world.problem


@steps.step("it fails, saying that task isn't in Writer/tasks.toml")
def unknown_task(world):
    assert world.problem and "isn't in Writer/tasks.toml" in world.problem, world.problem


@steps.step('it fails, listing "{path}"')
def lists(world, path):
    assert world.problem and f"`{path}`" in world.problem, world.problem


@steps.step("it fails, saying the writer must be updated to the new names")
def old_names(world):
    assert world.problem == main.OLD_NAMES, world.problem
    assert "`Questions/<id>/Question.md`" in world.problem and "git pull" in world.problem, world.problem


@steps.step("nothing is wrong")
def nothing_wrong(world):
    assert world.problem is None, world.problem


@steps.step('a clean-up change that changes "{first}" and "{second}"')
def clean_up(world, first, second):
    commit(world, "Title\n\nTask: clean-up\n", [first, second])


@steps.step('PhyslibArena\'s change adding the question "{item}", approved by a maintainer')
def arena_change(world, item):
    commit(world, f"Add question {item}\n\nTask: add-question\nQuestion: {item}\nApproved-by: alice\n",
           [f"Questions/{item}/Question.md"])
    arena = {"_account_id": 1000050, "username": CFG["arena"]["account"]}
    world.change = change([], task=f"Task: add-question\nQuestion: {item}")
    world.change["owner"] = arena
    world.change["revisions"]["abc"]["uploader"] = arena


@steps.step("someone else uploaded its latest patch set")
def someone_else_uploaded(world):
    world.change["revisions"]["abc"]["uploader"] = {"_account_id": 1000099, "username": "mallory"}


@steps.step("the reviewer checks it came from PhyslibArena")
def check_arena(world):
    world.problem = reviewer(world)._arena_problem(world.change, "abc", world.commit, world.files,
                                                    TASKS["add-question"])


@steps.step("it fails, saying only PhyslibArena's account uploads these changes")
def only_arena(world):
    assert world.problem and f"only its account `{CFG['arena']['account']}` uploads" in world.problem, world.problem


@steps.step('a change for the task "{task}" that changes "{first}" and "{second}"')
def task_change(world, task, first, second):
    commit(world, f"Title\n\nTask: {task}\n", [first, second])


@steps.step("the reviewer checks which question's evidence it cleans up")
def check_evidence(world):
    world.problem = main.evidence_question(TASKS[main.TASK_LINE.findall(world.commit)[-1]], world.files)[1]


@steps.step("it fails, saying one question at a time")
def one_at_a_time(world):
    assert world.problem and "one question's evidence at a time" in world.problem, world.problem


# ------------------------------------------------------------ a question's challenge and solution

CHALLENGE = "import PhyslibFrontier\n\nlemma foo : True := sorry\n"
SOLUTION = "import PhyslibFrontier\n\nlemma foo : True := trivial\n"


def evidence_file(world, question, name, text):
    if not hasattr(world, "source"):
        world.source, world.checker_finds = Path(tempfile.mkdtemp()), []
    path = world.source / "Questions" / question / "Evidence" / f"{name}.lean"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@steps.step('the questions "{first}" and "{second}", each with a challenge and a solution')
def two_questions(world, first, second):
    for question in (first, second):
        evidence_file(world, question, "Challenge", CHALLENGE)
        evidence_file(world, question, "Solution", SOLUTION)


@steps.step('the question "{question}" with a solution but no challenge')
def orphan_solution(world, question):
    evidence_file(world, question, "Solution", SOLUTION)


@steps.step('the checker finds that "{decl}" in the solution of "{question}" "{reason}"')
def checker_finds(world, decl, question, reason):
    world.checker_finds.append(f"COMPARE\t{question}\tSolution\t{decl}\t{reason}")


@steps.step('CI checks the question evidence of a change to "{path}"')
def run_evidence(world, path):
    script = ROOT / "Reviewer" / "CI-scripts" / "80-question-evidence"
    loader = importlib.machinery.SourceFileLoader("question_evidence", str(script))
    evidence = importlib.util.module_from_spec(importlib.util.spec_from_loader("question_evidence", loader))
    loader.exec_module(evidence)
    (world.source / path).parent.mkdir(parents=True, exist_ok=True)
    if not (world.source / path).exists():
        (world.source / path).write_text("")
    changed = world.source / "changed.txt"
    changed.write_text(path + "\n")
    world.compiled = []

    def run(args, **kwargs):   # `lake env lean`: compiling a file prints nothing; the checker passes what isn't found
        if "--run" in args:
            sent = [line.split("\t")[0] for line in Path(args[-1]).read_text().splitlines()]
            found = [line for line in world.checker_finds if line.split("\t")[1] in sent]
            ok = [f"COMPARATOR-OK\t{q}" for q in sent if not any(line.split("\t")[1] == q for line in found)]
            return mock.Mock(returncode=1 if found else 0, stdout="\n".join(["AXIOMS-OK 1 0", *found, *ok]), stderr="")
        world.compiled.append((Path(args[-1]).parent.name, Path(args[-1]).stem))
        return mock.Mock(returncode=0, stdout="", stderr="")
    with mock.patch.object(evidence, "SOURCE", world.source), mock.patch("common.SOURCE", world.source), \
            mock.patch("common.CHANGED_FILES", changed), mock.patch.object(evidence.subprocess, "run", run), \
            mock.patch("builtins.print") as printed:
        world.result = evidence.main()
    world.output = "\n".join(" ".join(map(str, c.args)) for c in printed.call_args_list)


@steps.step('the challenge and the solution of "{question}" are compiled, and nothing of "{other}"')
def compiled_only(world, question, other):
    assert sorted(world.compiled) == [(question, "Challenge"), (question, "Solution")], world.compiled
    assert world.result == 0, world.output


@steps.step('the challenge and the solution of "{question}" are compiled')
def compiled(world, question):
    assert {(question, "Challenge"), (question, "Solution")} <= set(world.compiled), world.compiled
    assert world.result == 0, world.output


@steps.step('the question evidence check fails, saying "{words}"')
def evidence_fails(world, words):
    assert world.result == 1 and words in world.output, world.output


# ------------------------------------------------------------ claims

def state(world, minutes=None):
    return changelog.claim_state(world.change, CFG, START + (world.now if minutes is None else minutes) * 60)


@steps.step("a writer claimed a question {n} minutes ago")
def claimed_ago(world, n):
    world.change, world.now = change([], wip=True, claimed=True), int(n)


@steps.step("the claim stands")
def stands(world):
    assert not state(world)["lapsed"], state(world)


@steps.step("after {n} more minutes it has lapsed")
def lapses_after(world, n):
    assert state(world, world.now + int(n))["lapsed"], state(world, world.now + int(n))


@steps.step("a writer claimed a question and asked for more time {n} times, every 45 minutes")
def asked_more(world, n):
    asks = [message(45 * k, changelog.MORE_TIME) for k in range(1, int(n) + 1)]
    world.change, world.now = change(asks, wip=True, claimed=True), 45 * int(n) + 1


@steps.step("only 3 requests count, and the claim lasts an hour from the third")
def three_count(world):
    s = state(world)
    assert (s["more_time_used"], s["more_time_left"]) == (3, 0), s
    assert s["deadline"] == START + 135 * 60 + 3600, s


@steps.step("a writer's claimed change is waiting for review")
def waiting(world):
    world.change = change([message(30, "autogenerated:gerrit:newPatchSet", "", 2)], 2, claimed=True)
    world.now = 500


@steps.step("its claim has no deadline")
def no_deadline(world):
    s = state(world)
    assert s["state"] == "in_review" and s["deadline"] is None, s


@steps.step("a writer's claimed change was sent back {n} minutes ago")
def sent_back_ago(world, n):
    world.change, world.now = change([verdict(0, 2, SENT_BACK)], 2, claimed=True), int(n)


@steps.step("an unreviewed change for a question that didn't start as a claim")
def unclaimed(world):
    world.change = change([])


@steps.step("the reviewer closes it")
def closes(world):
    why = reviewer(world)._unclaimed_problem(world.change, changelog.settings(CFG))
    assert why and why.startswith("Closed automatically"), why


@steps.step("a writer's claimed change was sent back {n} times")
def sent_back_times(world, n):
    found = [verdict(k, k + 1, SENT_BACK) for k in range(1, int(n) + 1)]
    world.change, world.now = change(found, int(n) + 1, claimed=True), 100


def trusting(world):
    """Read the change's log as the reviewer does: the claim is its owner's."""
    changelog.trust(CFG)
    for m in world.change["messages"]:
        if m["tag"] == changelog.CLAIM:
            m["author"] = {"_account_id": AUTHOR, "username": "writer"}


@steps.step("someone else posted a verdict passing it, tagged as the reviewer's")
def forged_verdict(world):
    trusting(world)
    world.change["messages"].append({**verdict(40, 2, PASSED), "author": {"_account_id": 1000099, "username": "mallory"}})


@steps.step("the reviewer server posted a verdict sending it back")
def real_verdict(world):
    trusting(world)
    world.change["messages"].append({**verdict(40, 2, SENT_BACK), "author": {"_account_id": ME, "username": "reviewer-1"}})


@steps.step("someone else asked for more time on it")
def forged_more_time(world):
    trusting(world)
    world.change["messages"].append({**message(45, changelog.MORE_TIME), "author": {"_account_id": 1000099,
                                                                                  "username": "mallory"}})


@steps.step("the change has no verdict")
def no_verdict(world):
    assert changelog.verdicts(world.change) == [], changelog.verdicts(world.change)


@steps.step("its writer has it to revise")
def to_revise(world):
    assert changelog.needs_work(world.change) == "sent_back", world.change


@steps.step("the claim is out of revisions")
def out_of_revisions(world):
    assert state(world)["state"] == "out_of_revisions", state(world)


# ------------------------------------------------------------ merging

class FakeGerrit:
    def __init__(self, info: dict):
        self.info, self.mergeable, self.notes, self.submitted = info, True, [], []

    @staticmethod
    def change_id(c):
        return str(c["_number"])

    def get(self, path):
        return {"mergeable": self.mergeable} if path.endswith("/mergeable") else self.info

    def note(self, c, rev, tag, text):
        self.notes.append(text)
        self.info["messages"].append(message(600, tag, text, changelog.current_patch_set(c)))

    def submit_if_ready(self, c):
        self.submitted.append(c["_number"])
        return True


def my_votes(account: int = ME) -> dict:
    return {label: {"all": [{"_account_id": account, "value": 1}]} for label in ("Security-Check", "Verified", "Code-Review")}


def step_result(name: str, passed: bool, log_tail: str = ""):
    return sandbox.Step(name, passed, False, log_tail)


def merging(world, info):
    info["labels"] = my_votes()
    world.reviewer = reviewer(world)
    world.reviewer.gerrit = FakeGerrit(info)
    world.reviewer.repo = mock.Mock(conflicts=lambda rev: world.conflicting, tip=lambda: "main",
                                    base=lambda rev: "main", merged=lambda rev, text: "merged",
                                    **{"git.return_value": b"Title\n\nTask: question\nQuestion: q\n"})
    world.reviewer.state = mock.Mock(data={"dependencies": ["deps"], "main_build": {"commit": "main", "key": "deps"}})
    world.reviewer.tasks = TASKS
    world.reviewer.refresh_main_build = lambda download=False: None
    world.reviewer.sandbox = mock.Mock(**{"dependencies.return_value": ("volume", None)})
    world.reviewer.sandbox.ci.side_effect = lambda volume, logs, main_build=False: world.ci_steps
    world.ci_steps = [step_result("build", True)]
    world.conflicting = []


@steps.step("a change that passed review")
def passed(world):
    merging(world, change([verdict(10, 2, PASSED)], 2))


@steps.step("a change that passed review and has had {n} updates since")
def passed_updated(world, n):
    merging(world, change([verdict(10 + k, k, PASSED) for k in range(2, int(n) + 3)], int(n) + 2))


@steps.step("its votes are another account's, not this reviewer's")
def others_votes(world):
    world.reviewer.gerrit.info["labels"] = my_votes(1000099)


@steps.step("it was made on an older main")
def older_main(world):
    world.reviewer.repo.base = lambda rev: "older"


@steps.step("merged into the latest main, it builds and passes CI")
def merged_passes(world):
    world.ci_steps = [step_result("build", True), step_result("20-style", True)]


@steps.step("merged into the latest main, it no longer builds")
def merged_fails(world):
    world.ci_steps = [step_result("build", False, "error: unknown identifier 'oldName'")]


@steps.step("main itself doesn't build")
def main_broken(world):
    world.reviewer.state.data.update(main_build_failed="main", main_build={"commit": "before", "key": "deps"})


def submit_on_main(world):
    with mock.patch.object(main, "dependency_files", return_value={}), \
            mock.patch.object(main, "dependency_key", return_value="deps"):
        world.reviewer._submit(world.reviewer.gerrit.info)


@steps.step("the reviewer says it can't merge, as it no longer builds with main")
def says_no_longer_builds(world):
    notes = world.reviewer.gerrit.notes
    assert len(notes) == 1 and "no longer passes CI" in notes[0] and "unknown identifier" in notes[0], notes
    assert changelog.needs_work(world.reviewer.gerrit.info) == "conflict"


@steps.step("the reviewer says it waits until main builds again")
def says_waits(world):
    notes = world.reviewer.gerrit.notes
    assert len(notes) == 1 and "doesn't build" in notes[0] and "once `main` builds again" in notes[0], notes
    assert changelog.needs_work(world.reviewer.gerrit.info) is None


@steps.step("Gerrit can merge it")
def can_merge(world):
    world.reviewer.gerrit.mergeable = True


@steps.step('Gerrit can\'t merge it, because it conflicts in "{path}"')
def cant_merge(world, path):
    world.reviewer.gerrit.mergeable, world.conflicting = False, [path]


@steps.step("the reviewer tries to submit it")
def submit(world):
    submit_on_main(world)


@steps.step("the reviewer tries to submit it twice")
def submit_twice(world):
    submit(world)
    submit(world)


@steps.step("it is submitted")
def submitted(world):
    assert world.reviewer.gerrit.submitted == [79]


@steps.step("it is not submitted")
def not_submitted(world):
    assert world.reviewer.gerrit.submitted == []


@steps.step('the reviewer says it can\'t merge, naming "{path}", as update 1 of 4')
def says_cant_merge(world, path):
    notes = world.reviewer.gerrit.notes
    assert len(notes) == 1 and f"`{path}`" in notes[0] and "update 1 of 4" in notes[0], notes
    assert changelog.needs_work(world.reviewer.gerrit.info) == "conflict"


@steps.step("it says it can't merge only once")
def only_once(world):
    assert len(world.reviewer.gerrit.notes) == 1, world.reviewer.gerrit.notes


@steps.step("a writer's claimed change was sent back {n} times, then passed review")
def sent_back_then_passed(world, n):
    n = int(n)
    found = [verdict(k, k + 1, SENT_BACK) for k in range(1, n + 1)] + [verdict(n + 1, n + 2, PASSED)]
    world.change, world.now, world.patch_set = change(found, n + 2, claimed=True), 100, n + 2


@steps.step("it couldn't merge, and its update was sent back")
def update_sent_back(world):
    ps = world.patch_set
    world.change["messages"] += [message(50, changelog.CONFLICT, "Can't merge.", ps), verdict(60, ps + 1, SENT_BACK)]
    world.change["revisions"]["abc"]["_number"] = ps + 1


@steps.step("the claim has {revisions} revisions and {updates} updates left")
def left(world, revisions, updates):
    s = state(world)
    assert (s["revisions_left"], s["updates_left"]) == (int(revisions), int(updates)), s


@steps.step("the reviewer abandons it, as it has had all 4 updates")
def abandons_out_of_updates(world):
    why = world.reviewer._unclaimed_problem(world.reviewer.gerrit.info, changelog.settings(CFG))
    assert why and "had all 4 updates" in why, why


# ------------------------------------------------------------ when the reviewer can't finish

MAINTAINER = 1000020


def retrying(world, change_):
    world.reviewer = reviewer(world)
    world.reviewer.state = mock.Mock(data={"reviewed": {}, "attempts": {}, "rechecks": []})
    world.reviewer.ai, world.posted, world.change = None, [], change_
    world.reviewer._post = lambda c, rev, labels, text, comments, trailer="": world.posted.append((labels, text))
    world.reviewer._mark_reviewed = lambda rev, result: world.reviewer.state.data["reviewed"].__setitem__(rev, result)


@steps.step("a change whose review is cut short because downloading its dependencies failed")
def cut_short(world):
    retrying(world, change([], 1))

    def review(c):
        raise main.InfraError("downloading its dependencies failed")
    world.reviewer.review = review


@steps.step("the reviewer reviews it")
def reviews_once(world):
    with mock.patch.object(main.time, "time", return_value=START), mock.patch.object(main.traceback, "print_exc"):
        world.reviewer.review_with_retries(world.change)


@steps.step("the reviewer reviews it {n} times")
def reviews_times(world, n):
    for _ in range(int(n)):
        reviews_once(world)


@steps.step("nothing is posted on the change")
def nothing_posted(world):
    assert world.posted == [], world.posted


@steps.step("it is tried again after {n} minutes, and not before")
def tried_again_after(world, n):
    with mock.patch.object(main.time, "time", return_value=START + int(n) * 60 - 1):
        assert world.reviewer._retry_later("abc")
    with mock.patch.object(main.time, "time", return_value=START + int(n) * 60):
        assert not world.reviewer._retry_later("abc")


@steps.step("it says, with no vote, that the problem is on the reviewer's side and a person needs to look")
def gave_up(world):
    assert len(world.posted) == 1, world.posted
    labels, text = world.posted[0]
    assert labels == {} and "reviewer's side, not the change's" in text and "person needs to look" in text, text
    assert "`recheck`" in text, text


@steps.step("a sandbox step that Docker couldn't start")
def docker_fails(world):
    world.box = main.Sandbox.__new__(main.Sandbox)
    world.box.cfg, world.box.image, world.box.runtime, world.box.prefix = CFG, "image", "runsc", "p"
    world.log = Path(__import__("tempfile").mkdtemp()) / "build.log"

    def run(args, stdout=None, **kwargs):
        stdout.write(b"docker: Error response from daemon: failed to create task.\n")
        return mock.Mock(returncode=125)
    world.run = run


@steps.step("the step runs")
def step_runs(world):
    with mock.patch.object(main.subprocess, "run", world.run):
        try:
            world.box._step("build", ["lake", "build"], mounts=[], network="none", workdir="/work",
                            timeout_minutes=1, log=world.log)
            world.error = None
        except main.InfraError as error:
            world.error = error


@steps.step("the review is cut short by a problem on the reviewer's side")
def infra_error(world):
    assert isinstance(world.error, main.InfraError) and isinstance(world.error, main.INFRA_ERRORS), world.error


def looked_at(world, votes):
    retrying(world, change([verdict(10, 1, votes)], 1))
    world.change["owner"]["username"] = "writer"
    world.reviewer.state.data["reviewed"]["abc"] = "gave up"
    world.reviewer.gerrit = mock.Mock(**{"group_members.side_effect": lambda group: [
        {"_account_id": MAINTAINER, "username": "maintainer"}] if group == "Certified Reviewers" else []})


@steps.step("a change the reviewer gave up on")
def gave_up_on(world):
    looked_at(world, "")


@steps.step("a change the reviewer sent back")
def sent_back_one(world):
    looked_at(world, SENT_BACK)


def commented(world, account, text, minutes=20):
    world.change["messages"].append({**message(minutes, None, f"Patch Set 1:\n\n{text}", 1, account),
                                     "id": f"m{len(world.change['messages'])}"})


@steps.step('a member of Certified Reviewers commented "{text}" on it')
def maintainer_commented(world, text):
    commented(world, MAINTAINER, text)


@steps.step('a member of Certified Reviewers had commented "{text}" on it before that')
def maintainer_commented_before(world, text):
    commented(world, MAINTAINER, text, minutes=5)


@steps.step('the change\'s owner commented "{text}" on it')
def owner_commented(world, text):
    commented(world, AUTHOR, text)


@steps.step("the reviewer looks at the change")
def looks(world):
    world.rechecked = 0
    world.reviewer.recheck(world.change)
    if "abc" not in world.reviewer.state.data["reviewed"]:
        world.rechecked += 1
        world.reviewer.state.data["reviewed"]["abc"] = "reviewed again"


@steps.step("the reviewer looks at the change twice")
def looks_twice(world):
    looks(world)
    first = world.rechecked
    looks(world)
    world.rechecked += first


@steps.step("the patch set is reviewed again, once")
def reviewed_again(world):
    assert world.rechecked == 1, world.rechecked


@steps.step("the patch set isn't reviewed again")
def not_again(world):
    assert world.rechecked == 0, world.rechecked


# ------------------------------------------------------------ stopping

@steps.step("two changes waiting for review")
def two_waiting(world):
    first, second = change([], 1), change([], 1)
    second["_number"], second["current_revision"] = 80, "def"
    world.waiting, world.finished = [first, second], []


@steps.step("the reviewer is asked to stop during the first one's review")
def stop_during_first(world):
    def review(c):
        main.ask_to_stop(main.signal.SIGTERM, None)   # as Docker does, while the review runs
        world.finished.append(c["_number"])
    world.review = review


@steps.step("the reviewer runs")
def runs(world):
    r = reviewer(world)
    r.state = mock.Mock(data={"reviewed": {}, "attempts": {}, "rechecks": []})
    r.gerrit = mock.Mock(**{"get.return_value": {"_account_id": ME, "username": "reviewer-1"},
                            "open_changes.return_value": world.waiting})
    r.sandbox, r.keys = mock.Mock(runtime="runsc"), mock.Mock()
    r.abandon_stale = r.keep_claims = r.submit_approved = r.refresh_main_build = lambda *a, **k: None
    r.recheck, r.choose_key, r.review_with_retries = (lambda c: None), (lambda c: True), world.review
    main.STOP["asked"] = False
    try:
        with mock.patch.object(main.handbooks, "refresh_physlib"), mock.patch.object(main.signal, "signal"):
            r.run_forever()
    finally:
        main.STOP["asked"] = False


@steps.step("it finishes reviewing the first change")
def finished_first(world):
    assert world.finished[:1] == [79], world.finished


@steps.step("it stops without starting on the second")
def not_second(world):
    assert world.finished == [79], world.finished


# ------------------------------------------------------------ reviewer keys

class FakeKeys:
    def __init__(self, world):
        self.world, self.enabled = world, True

    def lease(self, change_number, owner, providers, patch_set=None):
        self.world.asked.append(providers)
        return self.world.free.pop(0) if self.world.free else None

    def report(self, lease, state, message="", used=True):
        self.world.reports.append((lease.id, state, used))

    def run(self, lease, op, args):
        return self.world.behaviour[lease.id]()


def keyed(world, problem, provider="openai"):
    world.asked, world.reports, world.free = [], [], []

    def fail():
        raise reviewer_keys.KeyProblem(problem, problem)
    world.behaviour = {"a": fail, "b": lambda: {"decision": "pass", "reason": "fine"}}
    world.ai = reviewer_keys.KeyedAI(FakeKeys(world), 79, "alice",
                                     reviewer_keys.Lease("a", "alice", "anyone", "x", provider), lambda line: None)


@steps.step("a review running on an OpenAI key that OpenAI refuses")
def refused(world):
    keyed(world, "invalid")


@steps.step("another OpenAI key is free")
def another_free(world):
    world.free.append(reviewer_keys.Lease("b", "carol", "anyone", "x", "openai"))


@steps.step("a review running on a key that is out of credit")
def out_of_credit(world):
    keyed(world, "out_of_credit", "anthropic")


@steps.step("no other key is free")
def none_free(world):
    world.free.clear()


@steps.step("the security check is run")
def run_security(world):
    try:
        world.result, world.error = world.ai.security_review("prompt", "change"), None
    except reviewer_keys.NoKey as error:
        world.result, world.error = None, error


@steps.step("the refused key is reported as invalid")
def reported_invalid(world):
    assert ("a", "invalid", False) in world.reports, world.reports


@steps.step("the check is run on the other key")
def ran_on_other(world):
    assert world.result == {"decision": "pass", "reason": "fine"} and world.ai.lease.id == "b"


@steps.step("the reviewer asked only for OpenAI keys")
def asked_openai(world):
    assert world.asked == [["openai"]], world.asked


@steps.step("the review waits for a key")
def waits(world):
    assert isinstance(world.error, reviewer_keys.NoKey), world.error


@steps.step("the Arena offers alice's key for her own changes only, for bob's change")
def own_key_offered(world):
    world.requests = []
    keys = reviewer_keys.ReviewerKeys(CFG, "reviewer-1", Path("/nonexistent"), Path("/nonexistent"), lambda line: None)
    keys.enabled = True

    def request(path, body):
        world.requests.append((path, body))
        if path.endswith("/lease"):
            return {"key": {"id": "k1", "owner": "alice", "scope": "own", "ciphertext": "x", "provider": "anthropic"}}
        return {"stored": True}
    keys._request = request
    world.keys = keys


@steps.step("the reviewer asks for a key")
def asks_key(world):
    world.lease = world.keys.lease(79, "bob", ["anthropic"])


@steps.step("it doesn't use the key, and tells the Arena")
def refuses_key(world):
    assert world.lease is None
    reports = [body for path, body in world.requests if path.endswith("/report")]
    assert reports and reports[0]["id"] == "k1" and reports[0]["used"] is False, world.requests


@steps.step("alice's change, whose latest patch set bob uploaded")
def bobs_patch_set(world):
    world.change = change([], 2)
    world.change["owner"] = {"_account_id": AUTHOR, "username": "alice"}
    world.change["revisions"]["abc"]["uploader"] = {"_account_id": 1000011, "username": "bob"}


@steps.step("the reviewer chooses a key for it")
def chooses_key(world):
    r = reviewer(world)
    r.keys, r.reviewed_by = mock.Mock(**{"lease.return_value": None}), lambda c: None
    r.choose_key(world.change)
    world.lease_args = r.keys.lease.call_args


@steps.step("it asks the Arena for a key for bob's patch set, not alice's")
def asked_for_bob(world):
    assert world.lease_args.args[:2] == (79, "bob"), world.lease_args


@steps.step("the Arena has a key for anyone's changes")
def arena_has_key(world):
    world.requests = []
    keys = reviewer_keys.ReviewerKeys(CFG, "reviewer-1", Path("/nonexistent"), Path("/nonexistent"), lambda line: None)
    keys.enabled = True

    def request(path, body):
        world.requests.append((path, body))
        if path.endswith("/lease"):
            return {"key": {"id": "k1", "owner": "alice", "scope": "anyone", "ciphertext": "x", "provider": "anthropic",
                            "named": True, "use": 41}}
        return {"stored": True}
    keys._request = request
    world.keys = keys


@steps.step("the reviewer asks for a key for change {change}, patch set {patch_set}")
def asks_for_patch_set(world, change, patch_set):
    world.lease = world.keys.lease(int(change), "bob", ["anthropic"], patch_set=int(patch_set))


@steps.step("the request names change {change} and patch set {patch_set}")
def request_names(world, change, patch_set):
    body = next(body for path, body in world.requests if path.endswith("/lease"))
    assert (body["change"], body["patch_set"]) == (int(change), int(patch_set)), body


@steps.step("its report on the key names the same use")
def report_names_use(world):
    world.keys.report(world.lease, "working")
    report = next(body for path, body in world.requests if path.endswith("/report"))
    assert report["use"] == 41 and world.lease.named, report


def answered_on(world, named):
    world.reviewer = reviewer(world)
    world.reviewer.ai = reviewer_keys.KeyedAI(mock.Mock(), 79, "bob",
                                              reviewer_keys.Lease("k1", "alice", "anyone", "x", "anthropic", named),
                                              lambda line: None)
    world.reviewer.ai.keys.run.return_value = {"decision": "pass", "reason": "fine"}
    world.reviewer.ai.security_review("prompt", "change")
    world.posted = []
    world.reviewer._post = lambda change_, rev, labels, text, comments, trailer="": world.posted.append(
        f"{text}\n\n{trailer}")
    world.reviewer._mark_reviewed = lambda rev, result: None


@steps.step("a review in which the model answered on alice's key, which names her")
def answered_named(world):
    answered_on(world, True)


@steps.step("a review in which the model answered on alice's key, which doesn't name her")
def answered_unnamed(world):
    answered_on(world, False)


@steps.step('the verdict ends by naming the model, then "{credit}"')
def ends_with_credit(world, credit):
    expected = f"AI reviewer: {CFG['ai']['model']} (Anthropic), {credit}"
    assert world.posted[0].endswith(expected), world.posted


@steps.step("only the other key is credited")
def only_other_credited(world):
    assert [lease.id for lease in world.ai.used] == ["b"], world.ai.used
    assert world.ai.credit() == "on a contributed key", world.ai.credit()


# ------------------------------------------------------------ one model per change

class MessagesOnly:
    def __init__(self, messages):
        self.messages = messages

    @staticmethod
    def change_id(c):
        return "79"

    def get(self, path):
        return {"messages": self.messages}


@steps.step('the reviewer\'s first review of a change was by "{model}"')
def first_review(world, model):
    world.messages.append(message(10, main.TAG, f"Patch Set 1: Code-Review-1\n\nSecurity check: passed.\n\n"
                                                f"AI reviewer: {model}"))


@steps.step('a later one was by "{model}"')
def later_review(world, model):
    world.messages.append(message(20, main.TAG, f"Patch Set 2: Code-Review-1\n\nAI reviewer: {model}", 2))


@steps.step('the change\'s author posted "{text}"')
def author_posted(world, text):
    world.messages.append(message(5, main.TAG, text, author=AUTHOR))


@steps.step("the reviewer passed a change's security check before reviews named their model")
def old_review(world):
    world.messages.append(message(10, main.TAG, "Patch Set 1: Security-Check+1\n\nSecurity check: passed."))


def reviewed_by(world):
    r = reviewer(world)
    r.gerrit = MessagesOnly(world.messages)
    return r.reviewed_by({"_number": 79})


@steps.step("the change is reviewed by OpenAI's model")
def by_openai(world):
    assert reviewed_by(world) == "openai"


@steps.step("the change is reviewed by Anthropic's model")
def by_anthropic(world):
    assert reviewed_by(world) == "anthropic"


@steps.step("a review in which the model answered")
def model_answered(world):
    world.reviewer = reviewer(world)
    world.reviewer.ai = mock.Mock(answered=True, provider="anthropic", **{"credit.return_value": ""})
    world.posted = []
    world.reviewer._post = lambda change_, rev, labels, text, comments, trailer="": world.posted.append(
        f"{text}\n\n{trailer}")
    world.reviewer._mark_reviewed = lambda rev, result: None


@steps.step("the reviewer posts its verdict")
def posts(world):
    with mock.patch.dict(main.os.environ, getattr(world, "env", {})), \
            mock.patch.object(main, "REVIEWS", getattr(world, "records", Path("/nonexistent"))):
        world.reviewer._finish({"_number": 79}, "abc", {"Security-Check": 1}, "Security check: passed.", {})


@steps.step('the reviewer runs PhyslibFrontier-meta at commit "{commit}"')
def meta_commit(world, commit):
    world.env = {"META_COMMIT": commit}


@steps.step('the verdict says "{line}", just before naming the model')
def says_rules(world, line):
    lines = world.posted[0].splitlines()
    assert lines[-2] == line and lines[-1].startswith("AI reviewer: "), lines


@steps.step('a review whose security check blocked the change, saying "{reason}"')
def blocked_review(world, reason):
    model_answered(world)
    world.records = Path(__import__("tempfile").mkdtemp())
    world.reviewer.record = {"change": 79, "patch_set": 1, "seconds": {},
                             "security": {"decision": "block", "reason": reason}}
    world.reason = reason


@steps.step("the review's record on the server holds that reason")
def record_holds(world):
    record = __import__("json").loads((world.records / "79-1.json").read_text())
    assert record["security"]["reason"] == world.reason and record["model"] == CFG["ai"]["model"], record


@steps.step("the verdict doesn't")
def verdict_doesnt(world):
    assert world.reason not in world.posted[0], world.posted


@steps.step("the verdict ends by naming the model")
def names_model(world):
    assert world.posted[0].endswith(f"AI reviewer: {CFG['ai']['model']} (Anthropic)"), world.posted



# ------------------------------------------------------------ static security checks

ORDINARY_LEAN = """/-!
# The harmonic oscillator's energy

## i. Overview

The energy of the oscillator is conserved.
-/

namespace HarmonicOscillator

/-- The total energy of the harmonic oscillator. -/
def energy (m k x v : ℝ) : ℝ := m * v ^ 2 / 2 + k * x ^ 2 / 2

/-- The total energy is never negative when the mass and spring constant aren't. -/
lemma energy_nonneg (m k x v : ℝ) (hm : 0 ≤ m) (hk : 0 ≤ k) : 0 ≤ energy m k x v := by
  unfold energy
  positivity

end HarmonicOscillator
"""
LAKEFILE = """name = "PhyslibFrontier"

[[require]]
name = "Physlib"
git = "https://github.com/leanprover-community/physlib.git"
rev = "{rev}"
"""


def lean_change(world, text):
    world.static_files = [static_checks.ChangedFile("PhyslibFrontier/Mechanics/Oscillator.lean", "100644", text, None)]
    world.static_task = "question"


@steps.step('a change whose Lean file contains "{text}"')
def lean_containing(world, text):
    lean_change(world, ORDINARY_LEAN + "\n" + text + "\n")


@steps.step("a change whose Lean file holds an invisible direction-changing character")
def lean_hidden(world):
    lean_change(world, ORDINARY_LEAN.replace("total energy", "total \u202eenergy"))


@steps.step("an ordinary change to a Lean file")
def lean_ordinary(world):
    lean_change(world, ORDINARY_LEAN)


@steps.step('a change for the task "{task}" that changes Physlib\'s rev in lakefile.toml')
def lakefile_rev(world, task):
    world.static_files = [static_checks.ChangedFile("lakefile.toml", "100644", LAKEFILE.format(rev="b" * 40),
                                                    LAKEFILE.format(rev="a" * 40))]
    world.static_task = task


@steps.step("the reviewer runs the static security checks")
def run_static(world):
    world.found = static_checks.problems(world.static_files, "Title", world.static_task)


@steps.step('it fails before anything is built, naming "{what}"')
def static_fails(world, what):
    assert any(what in problem for problem in world.found), world.found
    assert "nothing of it was built" in static_checks.report(world.found)


@steps.step('a change whose Lean file contains "{text}", as git holds it')
def lean_in_git(world, text):
    path = "PhyslibFrontier/Mechanics/Oscillator.lean"
    world.repo = mock.Mock(base=lambda rev: "base",
                           entry=lambda rev, p: ("100644", (ORDINARY_LEAN + text + "\n").encode())
                           if (rev, p) == ("abc", path) else None)
    world.files = [path]


@steps.step("the reviewer checks it before the AI security check")
def static_before_ai(world):
    r = reviewer(world)
    r.repo = world.repo
    world.problem = r._static_problem("abc", world.files, "Title\n\nTask: question\nQuestion: q\n", "question")
    world.found = [world.problem] if world.problem else []


@steps.step("the static security checks find nothing")
def static_passes(world):
    assert world.found == [], world.found

if LOADED:
    CFG = tomllib.loads((ROOT / "Reviewer" / "reviewer.toml").read_text())
    TASKS = tomllib.loads((ROOT / "Writer" / "tasks.toml").read_text())["writer-task"]
    load_tests = load(ROOT / "Behaviour" / "Reviewer.feature", steps, setup)
else:
    @unittest.skip("needs the reviewer's packages (app/requirements.txt)")
    class ReviewerBehaviour(unittest.TestCase):
        def test_skipped(self):
            pass

if __name__ == "__main__":
    unittest.main()
