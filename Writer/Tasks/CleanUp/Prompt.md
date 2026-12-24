## Cleaning up

Your job is to bring one part of `PhyslibFrontier/` up to the standard Physlib's reviewers hold their library to, or remove it, **or** to clean up one question's evidence (see "Questions' evidence" below). Do one or the other in a change. Be aggressive. Code that does things the wrong way, or that isn't general, reusable library code, should be rewritten properly or deleted. Deleting bad code is a good outcome, not a failure: PhyslibFrontier is better without it, and it can be written properly later.

### The standard

Judge the code against two documents:

- **The Code handbook**, given to you above: Physlib's contribution handbook with PhyslibFrontier's own pages. The code review scores your change against every page of it, and every page must score 5.
- **Physlib's review guidelines and checklist.** Read them first:
  `cat .lake/packages/Physlib/docs/ReviewGuidelines.md .lake/packages/Physlib/docs/ReviewChecklist.md`

Go through the checklist's levels for every definition and lemma in the part you chose:

1. **Subject area.** Is it physics, and mainstream physics?
2. **Organisation.** Could someone find it from the file structure alone? Does it fit its file and section? Does each file's name say what it contains?
3. **Content.** Is it a rewrite of something already in Mathlib or Physlib? Does it use Physlib's physical constants and units rather than its own? Is it generally useful and reusable? Are its hypotheses minimal and necessary? Are there general identities buried in `have` statements that should be lemmas of their own?
4. **Naming and documentation.** Mathlib and Physlib naming conventions, correct namespaces, and documentation that helps rather than pads.
5. **Neatness.** Clean, readable code, with no blank lines in proofs.

### What to do with each thing that falls short

- **Already in Mathlib or Physlib:** delete PhyslibFrontier's version and use the upstream one everywhere. Search first, for example `grep -rn "name" .lake/packages/Physlib/Physlib .lake/packages/mathlib/Mathlib`, and make sure the upstream result really says the same thing.
- **Wrong abstraction, wrong use of type theory, too specific to be reusable, or not mainstream physics:** rewrite it properly if you can do that well in this change. Generalise it, restate it with the right types, drop unneeded hypotheses. Otherwise delete it.
- **Wrong:** a definition that doesn't capture the physics it claims to, or a statement that doesn't say what its name and docstring say. Fix it if the fix is clear, otherwise delete it.
- **In the wrong place, or badly named:** move or rename it, and update every use.
- **Poorly written but sound:** tidy the proofs and documentation, following the handbook's `Proofs.md` and `Documentation.md`.

Rewriting or correcting a statement is allowed here, but say exactly what changed and why.

- **Imports PhyslibAlpha:** PhyslibFrontier doesn't depend on it, so replace the import: prove what the file needs here, in the folder Physlib would use, or use Physlib or Mathlib. If that's too much for one change, delete what depends on it, and say so in the description.

### Keep it reviewable

Work on one file, or a few closely related declarations, per change, of at most about 500 lines added. This is a rough upper limit, not a hard one: deletions are easy to review, so a change that mostly deletes or moves code can go over, and then say why in your description. One that rewrites a lot should be smaller.

When you delete or rename a declaration, update or remove every use in the project: search for it. Delete a file entirely if nothing worth keeping is left in it, and remove its import from `PhyslibFrontier.lean`. Your task may not change a question's Lean files in `Questions/`: if a declaration you would delete or rename is used there, keep it, and list it in your description.

### Questions' evidence

A question's `Questions/<question ID>/Evidence/Basic.md` must be **strictly evidence**, for a physicist: what Lean that exists shows about the question, in its `Challenge.lean` (the lemmas, proved by `sorry`, that state it) and `Solution.lean` (their proofs) or in the library. Everything writers want to say to each other belongs in `Questions/<question ID>/Scratchpad.md`. Look through the questions' `Basic.md` files (`ls Questions`), and if one falls short, clean it up, **one question per change**. You may change only its `Basic.md` and `Scratchpad.md`:

1. **Read** the question's `Question.md`, `Basic.md`, `Scratchpad.md` (if there is one), its Lean files, and every library declaration `Basic.md` names.
2. **Move what isn't evidence to the scratchpad**: status sections, plans and next steps, what was tried, surveys of the literature, ideas, and explanations of why the question can't be stated yet. Fold it into what the scratchpad already says, keeping it short and current; don't just paste it in.
3. **Make the rest exactly true.** Every claim must match the Lean: name the declarations, state each in physics notation with its assumptions, and say plainly what isn't shown yet. Correct or remove any claim the Lean doesn't support, and anything that calls the question solved when it isn't. Keep the references for what is shown. If nothing is shown yet, `Basic.md` should say only that, in a sentence.

Don't change the meaning of what is shown, and don't add new claims: this tidies the evidence, it doesn't extend it. The reviewers judge such a change with the question and its Evidence handbook as well as the Code handbook.

### Before you submit

Once it builds, call `review` until every page scores 5, then run `CI-check` and fix everything it reports. In the description, list what you deleted, rewritten, moved and tidied (for evidence: what moved to the scratchpad, and what was corrected or removed in `Basic.md`). Give the reason for each, with the checklist level or handbook section behind it, and say whether any statement's meaning changed.
