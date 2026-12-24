## Bumping Physlib, Mathlib and Lean

Your job is to move PhyslibFrontier onto the latest Physlib, and with it the Mathlib and Lean versions Physlib uses, then make everything build again with no warnings.

PhyslibFrontier depends on Physlib directly, in `lakefile.toml`. Mathlib and the other packages come through Physlib, so they move with it. The Lean version in `lean-toolchain` must match the one Physlib uses.

### Steps

1. **Read** `lakefile.toml`, `lake-manifest.json` and `lean-toolchain`, and note the current versions for your description.
2. **Find the latest Physlib.** Set Physlib's `rev` in `lakefile.toml` to `"master"`, then call `update_dependencies` with `Physlib`. Its result lists the toolchain each package asks for. Read the new Physlib commit from `lake-manifest.json`.
3. **Pin it.** Set Physlib's `rev` in `lakefile.toml` to that commit hash, then call `update_dependencies` with `Physlib` again, so the manifest records the pinned commit.
4. **Match the toolchain.** Set `lean-toolchain` to exactly the toolchain Physlib asks for.
5. **Build.** Run `lake build` (the first one downloads the new dependencies, with Mathlib's and Physlib's prebuilt files, which takes a few minutes) and fix every error and warning. Then compile every question's evidence, which the build doesn't: `lake env lean Questions/<question ID>/Evidence/Challenge.lean` (it may only warn that its lemmas use `sorry`) and the same for `Solution.lean` (no output at all), for every question that has them (`ls Questions/*/Evidence/*.lean`).
   - For a renamed or removed lemma, look for `@[deprecated` in `.lake/packages/` to find what replaced it.
   - Deprecation warnings count: the build must have no warnings at all.
   - Fix things properly. Don't weaken a statement, and never use `sorry`, to make something compile.
   - You may fix a question's `Solution.lean`, and its `Challenge.lean` if that no longer compiles. Change a `Challenge.lean` only as the new versions force, for example a renamed declaration or a changed notation, so that each statement still means exactly what it did: never weaken, strengthen, drop or add a lemma to prove. Every lemma `Solution.lean` proves for the challenge must then have exactly the statement `Challenge.lean` gives it (CI compares them), so change both files together.
6. **Remove what has moved upstream.** For each definition and lemma in `PhyslibFrontier/`, search the new Physlib and Mathlib for the same result. If one is there now, delete PhyslibFrontier's copy and use the upstream one everywhere in `PhyslibFrontier/`. Make sure the upstream result really says the same thing, not just something with a similar name. A declaration that a question's `Challenge.lean` uses may go too, once the challenge uses the upstream one, which must say exactly the same thing; otherwise keep it.
7. **Review, then CI.** Call `review` until every page scores 5, then run `CI-check` and fix everything it reports.

If the latest Physlib can't be made to work, for example because something PhyslibFrontier needs was removed with no replacement, stop, and submit without changes, explaining exactly what breaks.

### Your description

Give the old and new versions of Physlib, Mathlib and Lean. List what you had to change to make the code build, and every declaration you removed because it is now upstream, with the upstream name that replaced it. List every question whose `Solution.lean` you changed. For every `Challenge.lean` you changed, give each changed statement before and after, and say why it means the same.
