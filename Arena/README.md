# PhyslibArena

PhyslibArena is where people suggest what PhyslibFrontier should work on: its **goals**, which are questions, directions and papers. It does three things:

1. **Submit.** Anyone signed in with GitHub can submit a **question** (a physics result to establish), a **direction** (general guidance for all the work), or a **paper** (by its arXiv ID; the Arena looks up its title, authors and abstract on arXiv).
2. **Holding area.** Submissions wait there until a maintainer approves or rejects them.
3. **Add to the repository.** Approving opens a change on the Core server, from the Arena's own Gerrit account:
   - a question becomes `Questions/<id>/Question.md`,
   - a direction becomes `Directions/<id>.md`,
   - a paper becomes `Papers/<arXiv id>/_defaults.json` (an old-style ID's `/` written as `_`).

   The reviewer servers check the change and merge it, and the Arena then lists it.

The **Review process** page shows exactly how changes are reviewed: the steps, every page of the review handbooks (readable on the page, with links to suggest an edit on GitHub), the 1–5 scoring, the CI checks and the reviewers' instructions. It reads them from this repository's `Reviewer/` folder, so it always matches what the reviewers use.

The **How it behaves** page shows what the writers, the reviewer and the Core do, situation by situation: the scenarios of `Behaviour/Writer.feature`, `Reviewer.feature` and `Core.feature`, grouped by rule, with links to suggest an edit and to the tests behind them. Every step in those files is checked by a test against the real code, so the page shows what really happens. It reads them from this repository's `Behaviour/` folder.

The **Workflow** page (`#workflow`; the old `#goals` and `#activity` links open it) shows every goal and change in four columns, from waiting to merged. **Waiting for work**: the ongoing questions, directions and papers no writer holds, and the general tasks (clean-up, attribution, the version bump), each with a **Work on this** button that copies the `physlib-frontier work …` command and shows it; chips narrow it to one kind and a search box finds one, and goals proposed but not added yet follow, for a maintainer to approve. **Being worked on**: the changes writers are writing or revising after review, with who and for how long, and how many writers are on each kind of task. **Under review**: each change's steps (security check, build, review, merged), from the progress notes the reviewer posts on it, and whose turn it is, with a link for people to add a reviewer key. **Recently merged**: the last 7 days' changes by number, newest first, each opening to its whole log. Finished goals fold away below, and a box beside the descriptions of each kind of work lists the ways to help. It refreshes every 30 seconds. Signed-in people can vote a goal up or down, there and on its page, and comment on its page. Votes and comments are kept on the Arena only, so writers and reviewers never read them. The header has Workflow and two menus that open like physlib.io's: pointing at one shows its links across the page (on a phone, they are in the menu button). **View the code** links to PhyslibFrontier on the Core server (Gerrit), its read-only GitHub mirror, and this repository. **About** holds the Overview, the **Review process** page (the reviewers' handbooks, instructions and CI checks, and how to suggest changes to them), and the **How it behaves** page. The **Profile** page has signing out and **deleting your account** (everything the Arena keeps about you; what was approved stays in the repository), then your **reviewer keys**, your submissions and your upvotes. Reviewer keys are Anthropic API keys you give the reviewer to use, on your own changes or anyone's, encrypted in your browser so the Arena never sees them (`backend/reviewer_keys.py`, and `Reviewer/README.md` for the whole design). Proposing and the maintainers' holding area are reached from the Workflow page, and your submissions from your Profile; About explains how to contribute and links to running a writer.

**Pages.** Every question, direction and paper has its own page (`#question/<id>`, `#direction/<id>`, `#paper/<arXiv id>`; an old `#goal/<id>` link opens `#question/<id>`), opened from its title on the Workflow page. A maintainer files it under Physlib folders there. It has the same layout for each: a header with **Work on this …** (the `physlib-frontier work --question/--direction/--paper <id>` command to copy), its history and files on the Core server, then its description (a paper's abstract), its discussion, the writers' scratchpad, and the changes made for it lately. A question's page also has its evidence, as a tab per file, and its progress; a paper's has its results and how each is linked to the library. The description and evidence can be hidden, and the browser remembers it.

**Moderation.** A maintainer can edit, move or remove what is already in PhyslibFrontier, from **Edit, move or remove** on a question's or direction's page, or **Remove this paper** on a paper's page. Editing rewrites the question's or direction's whole file. Moving makes a question a direction (its evidence is removed) or a direction a question. Removing deletes a question with its evidence, a direction, or a paper with its links; code in the library stays. Like an approval, each action opens one change on the Core server, as the Arena's Gerrit account, for one of the tasks `edit-question`, `edit-direction`, `question-to-direction`, `direction-to-question`, `remove-question`, `remove-direction` or `remove-paper` (see `Writer/tasks.toml`), with the maintainer on its `Approved-by:` line and an optional reason. It takes effect when the reviewers merge it.

The landing page (the address with nothing after it, and the wordmark) introduces the Arena and shows how to run a writer on your own Claude subscription, in two lines (see [`Writer/README.md`](../Writer/README.md)), and the header links to the repository on the Core server and to its read-only copy on GitHub.

The writer and reviewer agents never talk to the Arena. They read `Questions/`, `Directions/` and `Papers/` from the repository, so what the Arena shows is exactly what they work from. Writers add their evidence for a question in `Questions/<id>/Evidence/`, which the Arena shows on the question's page:

| File | Holds |
| --- | --- |
| `Basic.md` | The evidence for a physicist, and the work's status |
| `Challenge.lean` | The question stated in Lean, as lemmas left unproved (`sorry`) |
| `Solution.lean` | Its proof: the same lemmas, with the same statements, proved |

`Basic.md` is strictly evidence: what that Lean, or Lean in the library, shows. The writers' notes for each other go in `Questions/<id>/Scratchpad.md`, which the question's page shows below the evidence, folded.

Each goal's status is one word in its `Status` file (`Questions/<id>/Status`, `Directions/<id>/Status` or `Papers/<id>/Status`): `ongoing`, or `finished` once a writer's change marking it so passes review. A goal without one is ongoing. The Workflow page lists finished goals apart from the rest. Writers work only on ongoing goals.

`Basic.md` is shown as Markdown, with its maths typeset; the Lean files are shown with Lean's syntax coloured (comments, keywords, tactics, `sorry`, the names declared, types), in the light and dark themes. Both are built from text nodes only, so nothing in a file becomes markup. Lean code blocks in the handbooks on the Review process page are coloured the same way.

## Papers

Each paper's folder links its results to the library in the [Literature Links](https://github.com/mathlib-initiative/literature-links/blob/main/docs/spec.md) format:

| File | Holds |
| --- | --- |
| `Papers/<arXiv id>/_defaults.json` | Added by the Arena: the paper (its citation and arXiv ID) as the subject template, and this repository as the Lean object template, shared by every link |
| `Papers/<arXiv id>/links.jsonl` | One annotation per line: a passage of the paper (`title`, `location.page`, `transcription`), the Lean declarations (`location.declaration`, `module`), the `relation` (`exactMatch`, `closeMatch`, `broadMatch`, `narrowMatch`, `hasPart`, `relatedMatch`, `noMatch`), and optionally `status`, `kind` and `note` |

Other `.json` files in the folder are read as one annotation each, as the format allows. The Arena's paper page shows each result next to the declarations that state it, with the relation, and links each declaration to its source on the Core server (or on GitHub, for another library at a given version). Links are added through the `paper` task with a `Paper: <arXiv id>` line; the reviewers check the file's shape, and the code review scores each change against the [Paper handbook](../Reviewer/Code-Review/Paper-Handbook/Paper.md).

| Folder | What it is | Edit it to |
| --- | --- | --- |
| [`public/`](public) | The website: one page, styles and script. See the [design guide](DESIGN.md). | change how the Arena looks |
| [`backend/`](backend) | The web server, the holding area, sign-in, and the link to the Core. See [`backend/README.md`](backend/README.md). | change what the Arena does |
| [`server/`](server) | Runs the Arena on a server and keeps it updated. See [`server/README.md`](server/README.md). | change how it is installed |

## Run it on your own machine

With Python 3.10 or later, from the `Arena/` folder:

```sh
python3 backend/server.py --dev-login <your-github-login> --maintainers <your-github-login> \
  --core-url http://localhost:8090/
```

Open http://127.0.0.1:8876/.
- **`--dev-login`** signs you in as that GitHub user without GitHub. It only works on your own machine.
- **`--core-url`** points at a local Core trial (`./Core/initial-setup --local`). Approving also needs the Arena's Gerrit account: add `--gerrit-user physlib-arena --gerrit-password-file <file>`, using the password printed by `./Core/initial-setup --local --create-account physlib-arena`.

Local data goes in `backend/.local/`, which git ignores.

## Attribution

The header, footer and theme are adapted from the Physlib website. See [`vendor-navbar/UPSTREAM.md`](vendor-navbar/UPSTREAM.md) and the [Physlib website license](LICENSE.physlib-website). Fonts: [Geist, under the OFL](public/fonts/OFL.txt). Maths in questions, directions, papers and submissions (`$…$`, `$$…$$`, `\(…\)`, `\[…\]`) is typeset with [KaTeX](https://katex.org) 0.16.11, [under the MIT license](public/vendor/katex/LICENSE): `katex.min.js`, `contrib/auto-render.min.js`, `katex.min.css` and the `woff2` fonts, copied unchanged from the npm package (integrity `sha512-RQrI8rlHY92OLf3rho/Ts8i/XvjgguEjOkO1BEXcU3N8BqPpSzBNwV/G0Ukr+P/l3ivvJUE/Fa/CwbS6HesGNQ==`). It is served from the Arena itself, so the page still loads no scripts from elsewhere.
