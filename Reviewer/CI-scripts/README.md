# CI scripts

The reviewer runs every executable file in this folder, in name order: those whose names start with `0` before the build (if one fails, nothing is built), the rest after the change builds. The writer's `check` runs them the same way. The build itself fails on any warning, including `sorry`, and on any other output, such as a leftover `#check` (`lake build --iofail`, as in Physlib's CI). All of them run, even after one fails, so the author sees every problem at once. Each one checks **only the files the change adds or modifies**.

Most are adapted from [Physlib's required linters](https://github.com/leanprover-community/physlib/tree/master/scripts/lint/required), so a change that passes here should also pass Physlib's checks when its results move upstream.

| Script | Checks | Adapted from |
| --- | --- | --- |
| `05-static-security` | **Before the build.** The static security checks: deterministic checks on the change's text, with no model, mirroring the AI security check's rules ([`../Security-Checks/Prompt.md`](../Security-Checks/Prompt.md)). No code that runs while Lean compiles or imports (including `run_tac` and `by_elab` inside a proof, and `simproc`, `delab` and `norm_num`/`positivity` extensions), no `IO`, no `unsafe`/`implemented_by`/`extern`, no new `axiom` or `native_decide`, nothing naming Lean's build output, no build settings or toolchain changes outside the version bump, only allowed file types (no executables, symbolic links or binaries), no invisible or lookalike characters, encoded strings, raw HTML, odd links or secrets. Matches anywhere in a Lean file, comments included. Reads `/ci-input/base/` and `/ci-input/commit-message.txt` too. Rules in [`lib/static_checks.py`](lib/static_checks.py). | New here |
| `10-copyright` | Every Lean file starts with the PhyslibFrontier copyright header (below). | New |
| `20-style` | Line length, isolated `by`, `.` instead of `·`, trailing whitespace, indentation of multi-line statements, non-terminal `simp`, a space after `←`, forbidden `set_option`s, importing all of `Mathlib.Tactic`, the module docstring's position, files over 1500 lines, executable Lean files, and file names that differ only in case. | `lint-style.py`, `lint-style.sh` |
| `30-module-docs` | The module documentation's layout: title, `## i. Overview`, `## ii. Key results`, `## iii. Table of contents`, `## iv. References`, sections tagged `## A.`, `### A.1.` and so on, a table of contents that matches them, and no headings ending in a full stop. | `module_doc_lint.lean` |
| `35-reference-keys` | Every `[ref: key]` in a changed Lean file names an entry in `docs/references.bib`, which the website builds its references from (handbook page `References.md`, section 2). A change that modifies `docs/references.bib` has every Lean file checked, so removing an entry can't leave another file's key pointing nowhere. | `check_references.py` (optional in Physlib) |
| `40-root-imports` | `PhyslibFrontier.lean` imports every changed library file, and its imports are sorted. | `check_file_imports.lean` |
| `45-file-location` | Every changed library file is in one of Physlib's areas (`PhyslibFrontier/QuantumMechanics/…` and so on), never directly in `PhyslibFrontier/`; the code review checks the rest of the path (handbook page `Location.md`). | New here |
| `50-no-theorems` | No `theorem` keyword anywhere: every result is a `lemma`. The word in comments, doc-strings, strings and names is fine. | Replaces `theorem_lint.lean` |
| `55-no-physlib-alpha` | No changed Lean file imports anything from PhyslibAlpha, the second library in Physlib's repository, which PhyslibFrontier doesn't depend on. Every form of import is read (`import`, `public import`, `meta import`, `import all`, several modules to an import, names in `«»`), and comments are ignored. | New here |
| `60-lean-linters` | Lean's environment linters (`#lint`), such as missing doc-strings, unused arguments, and `simp` lemmas that can't fire. | `runPhyslibLinters.lean` |
| `80-question-evidence` | A question's evidence is a comparator pair, checked for every question whose `Challenge.lean` or `Solution.lean` changed, and for every question with either file whenever the library (`PhyslibFrontier.lean`, `PhyslibFrontier/**.lean`) or a build file changed, both files read from the change's source. Each is compiled on top of the library (the build doesn't compile them): `Challenge.lean` may print only `declaration uses 'sorry'` warnings, `Solution.lean` nothing at all, and a `Solution.lean` needs a `Challenge.lean`. Then, in one Lean process from the build ([`lib/axioms.lean`](lib/axioms.lean)), Lean's kernel checks every declaration of the library again, since the build ran the change's code, and then each question's two compiled files on top of it. `Challenge.lean` and `Solution.lean` import only `PhyslibFrontier` (one `import PhyslibFrontier` line); `Challenge.lean` states lemmas proved by `sorry`, its targets; nothing else in it may use `sorry`, and nothing may be `private`. `Solution.lean` proves every target under the same name with the same statement (equal as elaborated expressions, up to binder names, not as text), and repeats exactly every declaration of `Challenge.lean` a statement rests on (definitions with their values, inductive types with their constructors). No declaration in `Solution.lean` or in a changed library file may depend on an axiom beyond `propext`, `Classical.choice` and `Quot.sound`. | New here, a comparator pair in the style of [leanprover/comparator](https://github.com/leanprover/comparator) |
| `82-question-markdown` | A change whose added and modified files are all Markdown must update a question's `Evidence/Basic.md` (it may update that question's `Scratchpad.md` too). A change of only scratchpads fails: progress is made in Lean, with notes alongside it. The `clean-up` task, which also cleans up questions' evidence, is exempt. | New here |

## The copyright header

Every Lean file must start with exactly this header, where `YYYY` is the year the file was created:

```lean
/-
Copyright (c) YYYY Physlib Frontier Contributors. All rights reserved.
Released under Apache 2.0 license.
Authors: Physlib Frontier Contributors
-/
```

Both the copyright and the authors are always "Physlib Frontier Contributors", never a person or an AI model. Who contributed what is recorded in the project's history.

## Physlib linters not copied

- **`theorem_lint`**, which allows `theorem` for results listed in Physlib's `Theorems.txt`. PhyslibFrontier doesn't allow `theorem` at all, which `50-no-theorems` checks.
- **`pseudo_lint`**, which checks that results relying on `Lean.ofReduceBool` (for example through `native_decide`) are marked `@[pseudo]`. The security check blocks any change that uses `native_decide` or `Lean.ofReduceBool`, so PhyslibFrontier has no such results.
- **`forMathlib_lint`**, **`api_map_lint`**, **`auxillary_script_test`** and the PhyslibAlpha linters, which check parts of Physlib's layout and website that PhyslibFrontier doesn't have.
- **`redundant_imports`**, and the other optional linters (`style_lint`, `spelling`, `type_former_lint`), which Physlib doesn't require. Its optional `check_references.py` is copied, as `35-reference-keys`, without the parts about PhyslibAlpha's bibliography and Zulip links.

## Writing a CI script

A CI script is an executable file with a `#!` line. It runs in a sandbox with no network, with `lake`, `git` and `python3` available. Exit 0 to pass. If it fails, the last lines of its output are posted on the change, so print what the author needs to fix.

The reviewer gives each script, read-only:

- `/ci-input/changed-files.txt`: the files the change adds or modifies, one per line.
- `/ci-input/source/`: the change's code, exactly as committed.
- `/ci-input/task.txt`: the task the change names on its `Task:` line, if any.

The working folder, `/work`, holds the built project. Read source files from `/ci-input/source/`, not from `/work`, because the build runs the change's code and could have modified `/work`.

Files in `lib/` are helpers and don't run on their own: `lib/common.py` for the Python scripts, and the Lean files that `60-lean-linters` and `80-question-evidence` run with `lake env lean --run`.

To run a Python script on your own checkout of PhyslibFrontier:

```sh
git diff --name-only --diff-filter=d main > /tmp/changed.txt
CI_SOURCE=. CI_CHANGED_FILES=/tmp/changed.txt path/to/CI-scripts/20-style
```

The Lean scripts also read `CI_SOURCE` and `CI_CHANGED_FILES`. Run them from a built checkout with `lake env lean --run path/to/CI-scripts/lib/lean_linters.lean`.
