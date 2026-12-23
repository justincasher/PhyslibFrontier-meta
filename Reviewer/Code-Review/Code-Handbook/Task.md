# The change's task

Every change to PhyslibFrontier is written to make progress on one task, named by a `Task: <id>` line in its commit message. The tasks are listed in `Writer/tasks.toml`, and the reviewer gives the change's task, with its description and the files it may change, in the `<task>` section. This page is PhyslibFrontier's own, part of the Code handbook; Physlib has no page like it.

## Contents

1. [Name an existing task](#name-a-task)
2. [Make real progress on the task](#make-progress)
3. [Change only what the task needs](#stay-on-task)

<a id="name-a-task"></a>

## 1. Name an existing task

The commit message must name exactly one task that exists, with a line such as `Task: clean-up`.

<a id="make-progress"></a>

## 2. Make real progress on the task

The change must do what its task describes, in a way a maintainer would be glad to merge. A change that only renames things, moves code around, or adds results nobody needs, without moving the task forward, doesn't pass. No change may go against the project's general directions in `Directions/`. For the `question`, `direction` and `paper` tasks, whether the change answers its question, direction or paper is checked by that task's own handbook; this page checks only that the change moves the task forward.

<a id="stay-on-task"></a>

## 3. Change only what the task needs

The change may only modify the files its task allows, and only in ways the task needs. Unrelated fixes, however good, belong in a change of their own.

The version bump may change a question's `Evidence/Challenge.lean`, but only as the new versions force (a renamed declaration, a changed notation), so that every statement in it means exactly what it did before. A changed challenge that is weaker, stronger or about something else, or that drops or adds a lemma to prove, fails this page, however well the rest of the bump is done. The commit description must give each changed statement before and after, and say why it means the same.
