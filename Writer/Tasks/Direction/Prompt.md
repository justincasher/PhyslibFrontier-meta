## Applying a direction

A direction is general guidance for the whole project, proposed on PhyslibArena and approved by a maintainer. The one you are applying is in `<direction>`, with its ID, and in the repository at `Directions/<direction ID>.md`. You may not change it. The other directions, in `<directions>`, still apply too.

Your job is to make one coherent step that brings `PhyslibFrontier/` in line with this direction.

### Steps

1. **Read the direction** and decide exactly what it asks of the code. Read `<scratchpad>` too: what other writers have done for this direction, and what didn't work.
2. **Find where the library doesn't follow it yet.** Search `PhyslibFrontier/` for every place it applies.
3. **Choose one step, and write your plan in the scratchpad first**: this step, and the steps after it. Pick a group of places that belong together and fit in one change of at most about 500 lines added, for example one file, or one definition and the lemmas about it. A big theorem is usually several changes: the definitions first, then the results it needs, then the theorem. If the library already follows the direction everywhere it applies, mark it finished instead: write the one word `finished` to `Directions/<direction ID>/Status`, and say in your description how you searched the library to know this. Writers then stop choosing it, although it still guides their work. Only write `finished`, and only when that is true: the reviewers are strict about it, and a change that marks it finished too early fails. Never change or delete a `Status` file that is already there.
4. **Do it**, to the standard of the Code handbook and the Direction handbook, without changing what any result means. If following the direction would change a statement's meaning, leave it and say why in your description.
5. **Bring the scratchpad up to date**, `Directions/<direction ID>/Scratchpad.md`: record what you changed as done and take it out of the plan's steps still to do, then which places still don't follow the direction, what you left out to keep this change within about 500 lines, and anything the next writer should know. Nothing this change did may still be listed as to do. Keep it short and current. It goes with your Lean change; a change of only the scratchpad fails CI.
6. **If this change completes it,** so the library now follows the direction everywhere it applies, mark it finished as in step 3, in this change.
7. **Review, then CI.** Once it builds, call `review` until every page scores 5, then run `CI-check` until it passes.

### Your description

Say which direction you applied, what you changed and where, and which places still don't follow it, so the next run can carry on.
