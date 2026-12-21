"""Behaviour/Core.feature, checked against project.config and the status page's code
(Behaviour/gherkin.py runs it).

project.config is read as Gerrit reads it (git-config format), and its submit requirements are
evaluated against votes, so a change to who may do what, or to what a change needs to merge, shows
up here.

Run from the repository root: python3 -m unittest discover -s Core/tests
"""

import datetime as dt
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Behaviour"))
sys.path.insert(0, str(ROOT / "Core" / "status"))
from gherkin import Steps, load  # noqa: E402
import metrics  # noqa: E402
import pipeline  # noqa: E402
import status  # noqa: E402

LABELS = ("Verified", "Security-Check", "Code-Review")
REVIEWERS = "group Certified Reviewers"
steps = Steps()


# ------------------------------------------------------------ project.config, as Gerrit reads it

def read_config(text: str) -> dict[str, list[tuple[str, str]]]:
    """Each section (`access "refs/*"`, `label "Verified"`, ...) and its key = value lines, in order."""
    sections: dict[str, list[tuple[str, str]]] = {}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        header = re.fullmatch(r'\[(\S+)(?:\s+"([^"]*)")?\]', line)
        if header:
            current = sections.setdefault(f'{header[1]} "{header[2]}"' if header[2] else header[1], [])
            continue
        key, _, value = line.partition("=")
        current.append((key.strip(), value.strip()))
    return sections


CONFIG = read_config((ROOT / "Core" / "project.config").read_text())


def values(section: str, key: str) -> list[str]:
    return [v for k, v in CONFIG.get(section, []) if k == key]


def granted(permission: str) -> dict[str, list[str]]:
    """Who each access section grants a permission to: {section: [groups]}."""
    return {name: values(name, permission) for name in CONFIG
            if name.startswith("access ") and values(name, permission)}


def label_range(label: str) -> tuple[int, int]:
    numbers = [int(v.split()[0]) for v in values(f'label "{label}"', "value")]
    return min(numbers), max(numbers)


def submittable(votes: dict[str, list[int]]) -> bool:
    """Gerrit's submit requirements in project.config, evaluated against the votes on a change. Knows
    only the forms project.config uses, and fails on any other, so a new form must be taught here."""
    for name in [n for n in CONFIG if n.startswith("submit-requirement ")]:
        if evaluate(values(name, "applicableIf")[0], votes) if values(name, "applicableIf") else True:
            if not evaluate(values(name, "submittableIf")[0], votes):
                return False
    return True


def evaluate(expression: str, votes: dict[str, list[int]]) -> bool:
    result = True
    for term in expression.split(" AND "):
        negated, term = term.startswith("-"), term.removeprefix("-")
        if term in ("is:true", "is:false"):
            value = term == "is:true"
        else:
            found = re.fullmatch(r"label:([\w-]+)=(MAX|MIN)", term)
            if not found:
                raise AssertionError(f"project.config uses a submit requirement this test doesn't know: {term}")
            low, high = label_range(found[1])
            value = (high if found[2] == "MAX" else low) in votes.get(found[1], [])
        result = result and (value != negated)
    return result


@steps.step("anonymous visitors may read every branch and change")
def anyone_reads(world):
    assert values('access "refs/*"', "read") == ["group Anonymous Users"], CONFIG.get('access "refs/*"')


@steps.step("anyone signed in may upload changes for review to main")
def anyone_uploads(world):
    assert values('access "refs/for/refs/heads/main"', "push") == ["group Registered Users"]


@steps.step("no one may push to main directly")
def no_direct_push(world):
    pushes = granted("push")
    assert set(pushes) == {'access "refs/for/refs/heads/main"'}, pushes   # only review uploads
    assert values('access "refs/for/refs/heads/main"', "exclusiveGroupPermissions") == ["push pushMerge"]


@steps.step("nobody may upload a merge commit")
def no_merge_commits(world):
    # Exclusive with no grant: All-Projects' pushMerge for Registered Users doesn't reach main.
    assert "pushMerge" in values('access "refs/for/refs/heads/main"', "exclusiveGroupPermissions")[0].split()
    assert granted("pushMerge") == {}, granted("pushMerge")


def exclusive_on_main(permission: str) -> bool:
    """Whether refs/heads/main's own grants replace inherited ones (All-Projects gives Registered Users
    Code-Review -1..+1 on refs/heads/* unless main's rule is exclusive)."""
    return permission in " ".join(values('access "refs/heads/main"', "exclusiveGroupPermissions")).split()


@steps.step('only Certified Reviewers may vote on "{a}", "{b}" and "{c}"')
def only_reviewers_vote(world, a, b, c):
    for label in (a, b, c):
        grants = granted(f"label-{label}")
        assert grants == {'access "refs/heads/main"': [f"-1..+1 {REVIEWERS}"]}, (label, grants)
        assert exclusive_on_main(f"label-{label}"), f"label-{label} must be exclusive on main"


@steps.step("only Certified Reviewers may submit")
def only_reviewers_submit(world):
    assert granted("submit") == {'access "refs/heads/main"': [REVIEWERS]}, granted("submit")
    assert exclusive_on_main("submit"), "submit must be exclusive on main"


@steps.step("only Certified Reviewers may abandon a change they don't own")
def only_reviewers_abandon(world):
    assert granted("abandon") == {'access "refs/heads/main"': [REVIEWERS]}, granted("abandon")


@steps.step('"{a}", "{b}" and "{c}" each take -1, 0 or +1')
def label_values(world, a, b, c):
    for label in (a, b, c):
        assert [int(v.split()[0]) for v in values(f'label "{label}"', "value")] == [-1, 0, 1], label
        assert values(f'label "{label}"', "function") == ["NoBlock"], label   # the submit requirements decide


@steps.step('a change with "{a}" +1, "{b}" +1 and "{c}" +1')
def three_votes(world, a, b, c):
    world.votes = {a: [1], b: [1], c: [1]}


@steps.step('a change with "{a}" +1 and "{b}" +1')
def two_votes(world, a, b):
    world.votes = {a: [1], b: [1]}


@steps.step('someone also voted "{label}" -1')
def minus_one(world, label):
    world.votes.setdefault(label, []).append(-1)


@steps.step("it can be submitted")
def can_submit(world):
    assert submittable(world.votes), world.votes


@steps.step("it can't be submitted")
def cannot_submit(world):
    assert not submittable(world.votes), world.votes


@steps.step('votes on "{a}", "{b}" and "{c}" carry over only to a patch set with the same code')
def copy_condition(world, a, b, c):
    for label in (a, b, c):
        assert values(f'label "{label}"', "copyCondition") == ["changekind:NO_CHANGE"], label


@steps.step("unresolved comments are not a requirement for submitting")
def comments_dont_block(world):
    assert values('submit-requirement "No-Unresolved-Comments"', "applicableIf") == ["is:false"]
    assert submittable({label: [1] for label in LABELS})


# ------------------------------------------------------------ the status page

def checks(world, last_state):
    with status.LOCK:
        world.saved = dict(status.STATE)
        status.STATE["checks"] = {"gerrit": {"state": status.OK}, "disk": {"state": status.OK},
                                  "mirror": {"state": last_state}}


@steps.step("the status checks are all passing but one, which failed")
def one_failed(world):
    checks(world, status.FAIL)


@steps.step("the status checks are all passing but one, which is switched off")
def one_off(world):
    checks(world, status.OFF)


def health(world):
    try:
        return status.healthy()
    finally:
        with status.LOCK:
            status.STATE.clear()
            status.STATE.update(world.saved)


@steps.step("the health check answers that attention is needed")
def unhealthy(world):
    assert health(world) is False


@steps.step("the health check answers healthy")
def healthy(world):
    assert health(world) is True


@steps.step("Gerrit returns the same change on two pages while the status page reads them")
def moved(world):
    pages = [[{"_number": 1}, {"_number": 2, "_more_changes": True}], [{"_number": 2}]]
    world.get = lambda path: pages.pop(0)


@steps.step("the status page rejects that list rather than count it")
def rejects(world):
    try:
        pipeline.fetch_changes(world.get, "status:open")
    except ValueError as error:
        assert "moved" in str(error), error
        return
    raise AssertionError("the list was accepted")


@steps.step('a change whose review text says "{words}", reviewed by account {account}')
def private_change(world, words, account):
    world.words, world.account = words, account
    world.changes = [{
        "status": "NEW", "created": "2026-12-13 10:00:00", "owner": {"_account_id": int(account)}, "labels": {},
        "current_revision": "abc", "revisions": {"abc": {"_number": 1, "commit": {"message": "Title\n\nTask: question"}}},
        "messages": [{"message": f"Patch Set 1: Code-Review-1\n\n{words}", "_revision_number": 1,
                      "date": "2026-12-13 12:00:00", "tag": "autogenerated:physlib-reviewer",
                      "author": {"_account_id": int(account)}}]}]


@steps.step("the status page computes its figures")
def compute(world):
    world.figures = json.dumps(metrics.aggregate(world.changes, dt.datetime(2026, 12, 13, 18, tzinfo=dt.timezone.utc)))


@steps.step('neither "{words}" nor "{account}" appears in them')
def private(world, words, account):
    assert words not in world.figures and account not in world.figures, world.figures


load_tests = load(ROOT / "Behaviour" / "Core.feature", steps)

if __name__ == "__main__":
    unittest.main()
