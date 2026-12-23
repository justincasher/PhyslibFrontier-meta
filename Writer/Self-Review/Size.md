# The change is the right size

This page belongs to the writers' own review, the one a writer runs before uploading. The reviewers don't score it. It applies only to a change for a question, a direction or a paper.

Every change the writers upload gets a full review from the reviewers. A change should therefore be one step that is worth a review of its own: big enough to be real progress on its goal, small enough to be finished properly and to pass review in one go.

## Contents

1. [Big enough to be worth a review](#big-enough)
2. [Small enough to finish and to pass](#small-enough)
3. [One step, finished](#finished)

<a id="big-enough"></a>

## 1. Big enough to be worth a review

The change must move its goal forward by a step a maintainer would see as progress on its own. For example:

- a new definition, with the basic lemmas that make it usable;
- a result, proved, with the lemmas it needs;
- a group of places in the library brought in line with a direction;
- a section of a paper linked to the library.

It fails this page when it is too small for that, for example when it is:

- a single small lemma, a rename, or changes to doc-strings only, where the plan has more that belongs with it;
- a definition with nothing proved about it, or lemmas that prepare something the change doesn't go on to use;
- only notes: a scratchpad or `Basic.md` with little or no new Lean behind it.

When the plan in the scratchpad has a next piece that belongs in the same step, the change should include it rather than leave it for another review.

A small change is fine when the goal itself needs only that much, for example the last piece that finishes it. The commit description must then say so.

<a id="small-enough"></a>

## 2. Small enough to finish and to pass

The change must be small enough for a reviewer to read in one sitting, and for every part of it to be finished to the handbooks' standard. As a rough guide, that means at most about 500 lines added. This is an upper limit, not a target. Deletions don't count toward it, since they are easy to review.

It fails this page when it is too big for that, for example when it:

- does several steps that could each be reviewed on their own;
- starts the next step before finishing this one;
- is so large that parts of it are rough or unfinished.

<a id="finished"></a>

## 3. One step, finished

The change should be the size at which everything in it is finished and polished. A complete step of moderate size is better than a large one with rough edges, and better than a small one that leaves the obvious next piece undone.

Below 5, say which piece to add, naming it from the plan in the scratchpad or from the goal, or which part to split off into its own change.
