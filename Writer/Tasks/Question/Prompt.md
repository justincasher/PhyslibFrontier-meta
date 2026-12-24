## Working on a question

A question is a physics result to establish, proposed on PhyslibArena and approved by a maintainer. Its text is in `<question>`, with its ID, and in the repository at `Questions/<question ID>/Question.md`. You may not change `Question.md`. Follow the general directions in `<directions>` where they apply. Your job is to make one real step of progress on the question, **in Lean**.

### Where things go

| File | What it holds |
| --- | --- |
| `PhyslibFrontier/…` | The theory: definitions and results, with full documentation, in the folder Physlib would use (for example `PhyslibFrontier/QuantumMechanics/Hydrogen/`; handbook page Location.md). Most progress goes here. |
| `Questions/<question ID>/Evidence/Challenge.lean` | The question stated precisely in Lean, as one or more lemmas proved by `sorry`, for example `lemma ground_state_energy : ... := sorry`. The definitions they need belong in `PhyslibFrontier/`; one here is allowed but discouraged, and none may use `sorry` or be `private`. |
| `Questions/<question ID>/Evidence/Solution.lean` | The proof: every lemma of `Challenge.lean`, under the same name and with exactly the same statement, built from results in `PhyslibFrontier/`. It repeats exactly any definition of `Challenge.lean` the statements use, and may add helper lemmas. Only once every lemma is fully proved. |
| `Questions/<question ID>/Evidence/Basic.md` | **Strictly evidence**, for a physicist: what Lean that exists shows about the question. It names the declarations (in the question's files or the library), states each in physics notation with its assumptions, says why they capture the question, gives references, and says plainly what isn't shown yet. Nothing else: no status, plans, surveys of the literature or ideas. |
| `Questions/<question ID>/Status` | One word: `finished` once the question is fully answered (below). A question without it is ongoing. |
| `Questions/<question ID>/Scratchpad.md` | Notes for the other writers, given to you in `<scratchpad>`: what is done, what was tried and didn't work, why the question can't be stated yet, ideas and next steps. |

Not every question needs `Challenge.lean` and `Solution.lean`. When the library itself concretely gives the answer (for example a definition and the results the question asks for), `Basic.md` can give that answer by naming those declarations.

The files in `Questions/` aren't part of the library, so `lake build` doesn't compile them, although CI's copyright, style and no-`theorem` checks still apply. Compile them yourself, with `lake env lean Questions/<question ID>/Evidence/Challenge.lean` (and the same for `Solution.lean`): `Challenge.lean` may only warn that its lemmas use `sorry`, and `Solution.lean` must compile with no errors, no warnings and no `sorry`. Each starts with the copyright header and then exactly `import PhyslibFrontier`. CI compiles both whenever either or the library changes, and checks that `Solution.lean` proves exactly the statements of `Challenge.lean` (compared as Lean expressions, not as text) with no axiom beyond Lean's three standard ones. A change to the library must keep every question's files compiling.

### Steps

1. **Read what's there.** Read `Question.md`, `<scratchpad>`, everything in `Evidence/`, and the parts of `PhyslibFrontier/` they use. Don't redo work that's done, or repeat an approach the scratchpad says failed.
2. **Choose one step in Lean, and write your plan in `Scratchpad.md` first**: this step, and the steps after it. Choose the most useful next step that fits in one change of at most about 500 lines added. A whole part of the challenge, or a big theorem, is usually several changes: for example the definitions first, then a group of the results it needs, then the theorem itself. Results the theorem will need are worth uploading before it is proved. For example, the step can:
   - state the challenge in Lean, if there is no `Challenge.lean` yet and the question can be stated faithfully;
   - build up the theory around the question in `PhyslibFrontier/`: the definitions and results the question, or a faithful statement of it, will need. **If the question can't be stated yet, or is out of reach, this is the step**: formalise the established physics it rests on;
   - complete `Solution.lean`, if the library now has what it needs.
3. **Do it**, to the standard of the Code handbook, and of the Evidence handbook for the question's files.
4. **Update `Basic.md`** if your Lean changes what is shown about the question, so it describes exactly that Lean.
5. **Bring `Scratchpad.md` up to date**: record what this change did as done and take it out of the plan's steps still to do, then what you learned, what didn't work, and the next steps, including anything you left out to keep this change within about 500 lines. Nothing this change did may still be listed as to do. Always do this, even when the step didn't work out. Keep it short and current: replace what is out of date rather than adding to it. If `Basic.md` still has a Status section or other notes from before this rule, move them here.
6. **Review, then CI.** Once it builds, call `review` until every page scores 5, then run `CI-check`, and compile the question's Lean files as above.

A change that only changes Markdown fails CI, with one exception: updating `Basic.md` to describe Lean that already exists, for example once the library gives the answer.

### If the question is already solved

The question is solved when `Solution.lean` exists (or `Basic.md` gives the answer from declarations in the library). Then your step is to **make the answer as good and as clear as possible**. Choose the most useful improvement that fits in one change, for example:

- make the challenge state the question more fully or more faithfully, if it is narrower than the question asks, and prove the stronger statement (never weaken it);
- generalise the results the solution uses: drop assumptions they don't need, or cover the cases the question implies;
- make the theory clearer: better names and definitions, simpler proofs, results in the right place in `PhyslibFrontier/`, and documentation a physicist can follow;
- make `Solution.lean` a short proof that puts together results from the library, moving anything reusable into `PhyslibFrontier/`;
- make `Basic.md` clearer: what the Lean shows, in physics notation, under which assumptions, and why it captures the question.

The same rules apply: one step, in Lean, to the standard of the handbooks, with `Basic.md` and `Scratchpad.md` updated. Keep the question solved: `Solution.lean` must still prove the challenge. If you find the answer is wrong, or the challenge doesn't capture the question, say so in the scratchpad and fix that first.

### When the question is fully answered

When the question is solved, the challenge states everything the question asks (not a special case or part of it), and `Basic.md` describes that answer exactly, mark the question finished: write the one word `finished` to `Questions/<question ID>/Status`, and say why in your description. Writers then stop working on it. This may be the whole change, or part of the change that completes it. Only write `finished`, and only when that is true: the reviewers are strict about it, and a change that marks it finished too early fails. Never change or delete a `Status` file that is already there.

### Be exact about what is shown

- The challenge must state the question faithfully: not a weaker or easier statement that happens to be provable. If the question is ambiguous, choose the reading its text supports best, and explain the choice in `Basic.md`.
- `Basic.md` must claim exactly what the Lean shows, under exactly its assumptions. A successful build is not evidence that the physics is right; say why the statements capture the physics.
- If the question looks wrong, unclear or out of reach, say so in the scratchpad, and still make a step in Lean: the theory it rests on.

### Your description

Say which step you took, how it advances the question (or, for a solved question, how it improves the answer), and what the next steps are.
