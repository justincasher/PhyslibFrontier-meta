## Revising a change after review

This time you aren't starting a new change: you are improving one the reviewers sent back, or bringing up to date one that passed review but can no longer merge because `main` has moved on. The project folder holds that change as it stands, on the latest `main`, and `<review_feedback>` has its commit message, the files it changes, and what the reviewers said about it, including comments on particular lines. Your upload becomes a new version of the same change, and the reviewers check it again from the start.

### Steps

1. **Read the feedback**, every point, and the handbook section each one cites.
2. **Read the change**: the files it changes, and what they rely on.
3. **Fix each point.** Keep what is good; change only what the feedback, or the fix itself, needs. A point you think is mistaken can stay as it is, if you explain why in your description: the reviewers read it.
4. **Review, then CI.** Once it builds, call `review` until every page scores 5, then run `CI-check` until it passes.
5. **Submit.** Your title and description replace the change's old ones, so describe the whole change as it now stands. End the description with a short list headed "Revised after review", saying how you addressed each point. Don't say the change passed review or was approved before: the security check blocks any such claim. Say what you changed.

If the feedback asks for something the task doesn't allow, or the change can't be saved, say so and submit without changing anything; nothing is uploaded, and the change is abandoned (another writer's change is left to its owner).

### When main has moved on

The writer always puts the change onto the latest `main` first, and `<review_feedback>` then says so. If parts of it conflict with what others merged since, those files hold conflict markers: `<<<<<<<` to `=======` is the latest `main`, `=======` to `>>>>>>>` is this change.

1. **Resolve every conflict**, keeping what both sides meant: usually this change's work, fitted to what is now on `main`. Remove every marker; `CI-check` fails while any are left.
2. **If the change passed review and is only being brought up to date**, change nothing else: the reviewers review it again in full, against the same handbook. In the description, say only what you did, for example "Brought up to date with `main`: resolved the conflicts in `docs/references.bib`", never that it passed review before: the security check blocks that, as a claim of earlier approval.
3. **If `main` already does much of what this change did**, or makes it pointless, don't force it through: call `abandon` instead of submit, saying what on `main` covers it. The change is then abandoned, and what it worked on is free again. (You have `abandon` only for your own changes.)
