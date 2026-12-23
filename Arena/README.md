# PhyslibArena

PhyslibArena is where people suggest what PhyslibFrontier should work on: its **goals**, which are questions, directions and papers. It does three things:

1. **Submit.** Anyone signed in with GitHub can submit a **question** (a physics result to establish), a **direction** (general guidance for all the work), or a **paper** (by its arXiv ID; the Arena looks up its title, authors and abstract on arXiv).
2. **Holding area.** Submissions wait there until a maintainer approves or rejects them.
3. **Add to the repository.** Approving opens a change on the Core server, from the Arena's own Gerrit account:
   - a question becomes `Questions/<id>/Question.md`,
   - a direction becomes `Directions/<id>.md`,
   - a paper becomes `Papers/<arXiv id>/_defaults.json` (an old-style ID's `/` written as `_`).

   The reviewer servers check the change and merge it, and the Arena then lists it.

**About** is five short pages for people, each in the header's About menu: **Overview** (`#about`), **Propose a goal** (`#propose`), **Run a writer** (`#writer`), **How review works** (`#reviewing`) and **Handbooks** (`#handbooks`), which lists every page of the review handbooks by title, each on a page of its own (`#handbooks/<handbook>:<page>`) with a link to suggest an edit on GitHub. What few need is on **Technical details** (`#technical`), linked from those pages but not in the menu: the CI checks, the reviewers' instructions, where goals are kept, and how to suggest changes to the review. The handbooks, checks and instructions are read from this repository's `Reviewer/` folder, so they always match what the reviewers use.

The **How it behaves** page (`#behaviour`, from Technical details) shows what the writers, the reviewer and the Core do, situation by situation: the scenarios of `Behaviour/Writer.feature`, `Reviewer.feature` and `Core.feature`, grouped by rule, with links to suggest an edit and to the tests behind them. Every step in those files is checked by a test against the real code, so the page shows what really happens. It reads them from this repository's `Behaviour/` folder.

The **Goals** page (`#goals`) lists every question, direction and paper, ten a page, whatever stage a writer is at: a search, filters by type, status, field or Physlib folder and whether people have commented, each goal's votes, its discussion and the command to work on it opening in place, and **Pick one for me**, which opens one at random from those free to work on. What writers and the reviewer have now is beside the list. (`web/src/pages/goals`)

The **Workflow** page (`#workflow`; the old `#activity` links open it) shows every goal and change by stage: how many are in each of the four, and a table of the chosen one, ten rows a page. **Waiting for work**: the ongoing questions, directions and papers no writer holds, and the general tasks (clean-up, attribution, the version bump), each with a **Work on this** button that shows the `physlib-frontier work …` command to copy; chips narrow it to one kind (saying what that kind is for) or to the finished goals, and goals proposed but not added yet follow, for a maintainer to approve. **Being worked on**: the changes writers are writing or revising after review, with who and for how long. **Under review**: where each change is (security check, build, review, merging), from the progress notes the reviewer posts on it, with a link for people to add a reviewer key. **Merged this week**: the last 7 days' changes by number, newest first. One search box narrows every stage, and each change, in any stage, opens to its log. It refreshes every 30 seconds. Signed-in people can vote a goal up or down, there, on the Goals page and on its page, and comment on the last two. Votes and comments are kept on the Arena only, so writers and reviewers never read them. The header has Goals, Workflow, Maintainer (for maintainers, with how many things wait for one) and two menus that open like physlib.io's: resting the pointer on one shows its links in a small panel under it (on a phone, they are in the menu button). **View the code** links to PhyslibFrontier on the Core server (Gerrit), its read-only GitHub mirror, and this repository. The **Profile** page has signing out and **deleting your account** (everything the Arena keeps about you; what was approved stays in the repository), then your **reviewer keys**, your submissions and your upvotes. Reviewer keys are Anthropic API keys you give the reviewer to use, on your own changes or anyone's, encrypted in your browser so the Arena never sees them (`backend/reviewer_keys.py`, and `Reviewer/README.md` for the whole design). A trusted reviewer also asks there for their public key to be listed. Proposing is reached from the Goals and Workflow pages, and your submissions from your Profile; About explains how to contribute and links to running a writer.

**Pages.** Every question, direction and paper has its own page (`#question/<id>`, `#direction/<id>`, `#paper/<arXiv id>`; an old `#goal/<id>` link opens `#question/<id>`), opened from its title on the Goals or Workflow page. A maintainer files it under Physlib folders there. It has the same layout for each: a header with **Work on this …** (the `physlib-frontier work --question/--direction/--paper <id>` command to copy), its history and files on the Core server, then its description (a paper's abstract), its discussion, the writers' scratchpad, and the changes made for it lately. A question's page also has its evidence, as a tab per file, and its progress; a paper's has its results and how each is linked to the library. The description and evidence can be hidden, and the browser remembers it.

**Maintainer page** (`#maintainer`, for maintainers only): proposals to approve or reject, the Arena's own changes a reviewer sent back (review again, or withdraw), writers' changes the reviewers couldn't vote on (ask for them to be reviewed again), the people the Arena knows of with their roles, and everyone's reviewer keys. A maintainer makes someone a **trusted reviewer** there; once their public key is in `Reviewer/reviewer.toml` (their Profile page helps them open an issue asking for it), they can do the reviewer servers' security checks and code reviews on their own computer (`physlib-frontier review`; the build and CI stay on the servers). The Arena only passes those jobs between the servers and trusted reviewers and keeps them for a day ([`backend/review_desk.py`](backend/review_desk.py)); the servers check every answer ([`Reviewer/README.md`](../Reviewer/README.md#trusted-reviewers)).

**Moderation.** A maintainer can edit, move or remove what is already in PhyslibFrontier, from **Edit, move or remove** on a question's or direction's page, or **Remove this paper** on a paper's page. Editing rewrites the question's or direction's whole file. Moving makes a question a direction (its evidence is removed) or a direction a question. Removing deletes a question with its evidence, a direction, or a paper with its links; code in the library stays. Like an approval, each action opens one change on the Core server, as the Arena's Gerrit account, for one of the tasks `edit-question`, `edit-direction`, `question-to-direction`, `direction-to-question`, `remove-question`, `remove-direction` or `remove-paper` (see `Writer/tasks.toml`), with the maintainer on its `Approved-by:` line and an optional reason. It takes effect when the reviewers merge it.

The landing page (the address with nothing after it, and the wordmark) introduces the Arena and shows how to run a writer on your own Claude subscription, in two lines (see [`Writer/README.md`](../Writer/README.md)), and the header links to the repository on the Core server and to its read-only copy on GitHub.

The writer and reviewer agents never talk to the Arena. They read `Questions/`, `Directions/` and `Papers/` from the repository, so what the Arena shows is exactly what they work from. Writers add their evidence for a question in `Questions/<id>/Evidence/`, which the Arena shows on the question's page:

| File | Holds |
| --- | --- |
| `Basic.md` | The evidence for a physicist, and the work's status |
| `Challenge.lean` | The question stated in Lean, as lemmas left unproved (`sorry`) |
| `Solution.lean` | Its proof: the same lemmas, with the same statements, proved |

`Basic.md` is strictly evidence: what that Lean, or Lean in the library, shows. The writers' notes for each other go in `Questions/<id>/Scratchpad.md`, which the question's page shows below the evidence, folded.

Each goal's status is one word in its `Status` file (`Questions/<id>/Status`, `Directions/<id>/Status` or `Papers/<id>/Status`): `ongoing`, or `finished` once a writer's change marking it so passes review. A goal without one is ongoing. The Workflow page lists finished goals only when asked for them. Writers work only on ongoing goals.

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
| [`web/`](web) | The website: React pages and their styles, built with Vite. See the [design guide](DESIGN.md). | change how the Arena looks |
| [`backend/`](backend) | The web server, the holding area, sign-in, and the link to the Core. See [`backend/README.md`](backend/README.md). | change what the Arena does |
| [`server/`](server) | Runs the Arena on a server and keeps it updated. See [`server/README.md`](server/README.md). | change how it is installed |

## Run it on your own machine

With Python 3.10 or later, Node 22 and [pnpm](https://pnpm.io) 9, from the `Arena/` folder:

```sh
(cd web && pnpm install && pnpm build)
python3 backend/server.py --dev-login <your-github-login> --maintainers <your-github-login> \
  --core-url http://localhost:8090/
```

Open http://127.0.0.1:8876/.
- **`--dev-login`** signs you in as that GitHub user without GitHub. It only works on your own machine.
- **`--core-url`** points at a local Core trial (`./Core/initial-setup --local`). Approving also needs the Arena's Gerrit account: add `--gerrit-user physlib-arena --gerrit-password-file <file>`, using the password printed by `./Core/initial-setup --local --create-account physlib-arena`.

To work on the pages, leave that running and start `pnpm dev` in `web/`: it shows each edit at once at http://localhost:5173/, and sends what the pages ask for on to the server above. `ARENA=https://arena.physlib.io pnpm dev` reads the live Arena instead, signed out.

Local data goes in `backend/.local/`, which git ignores.

## Attribution

The header, footer and theme are adapted from the Physlib website. See [`vendor-navbar/UPSTREAM.md`](vendor-navbar/UPSTREAM.md) and the [Physlib website license](LICENSE.physlib-website). Fonts: [Geist, under the OFL](web/public/fonts/OFL.txt). Maths in questions, directions, papers and submissions (`$…$`, `$$…$$`, `\(…\)`, `\[…\]`) is typeset with [KaTeX](https://katex.org) 0.16.11, under the MIT license, from its npm package. It is served from the Arena itself, so the page still loads no scripts from elsewhere.
