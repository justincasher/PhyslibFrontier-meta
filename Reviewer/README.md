# Code for the reviewer servers

A reviewer server watches the Core server for changes, reviews each new patch set and votes on it. Each server is run by a trusted person, with its own Gerrit account and its own API key. Every server runs the same code with the same settings.

| File | What it is |
| --- | --- |
| [`reviewer.toml`](reviewer.toml) | Settings shared by every reviewer server: votes, sandbox limits, allowed dependency sources, the AI model. |
| [`app/`](app) | The reviewer program: finds changes, runs CI, asks the AI, votes. |
| [`server/`](server) | Runs a reviewer server and keeps it updated from `main`. See [`server/README.md`](server/README.md). |
| [`sandbox/`](sandbox) | The image that builds and tests changes. |
| [`CI-scripts/`](CI-scripts) | Extra CI checks. Every executable file here runs after the build. |
| [`prompts/`](prompts) | The AI reviewers' instructions: [`code-review.md`](prompts/code-review.md) for the code review, [`security-check.md`](prompts/security-check.md) for the security check. See [`prompts/README.md`](prompts/README.md). |
| [`handbooks/`](handbooks) | The four review handbooks the code review scores a change against: Code, Evidence, Direction and Paper. See [`handbooks/README.md`](handbooks/README.md). |
| [`../Behaviour/Reviewer.feature`](../Behaviour/Reviewer.feature) | What the reviewer does, situation by situation, in plain language: what a change may touch, claims, merging and keeping up with `main`, reviewer keys, one model per change. Every line is checked by [`tests/test_behaviour.py`](tests/test_behaviour.py). |

## Review process

Each reviewer server repeats this process for every pending change.
The security check comes first and reads the change only as text, so none of a change's code runs until it has passed.
CI and the code review return either a go-ahead or feedback on what needs to change.
The security check returns only a verdict, with no feedback.

```mermaid
flowchart TB
  find["Find a commit<br/>pending change on the Core server"]

  subgraph securityReview["AI security check: reads the change as text, runs nothing"]
    sec["Look for security flaws<br/>and anything dangerous"]
  end

  secOK{"Safe?"}
  secBlock["Block<br/>verdict only, no feedback<br/>the change is never built"]

  update["Update the sandbox<br/>with the code in the commit"]

  subgraph ci["CI: the change's code runs here, in the sandbox"]
    build["Build the project<br/>no warnings, no sorry"]
    scripts["Run every script in ./CI-scripts<br/>on the changed files"]
  end

  ciOK{"CI passes?"}
  ciFb["Feedback<br/>what failed and needs to change"]

  subgraph codeReview["AI code review: one reviewer per handbook page"]
    pages["Score the change out of 5 against each page<br/>of the Code handbook, and of the Evidence,<br/>Direction or Paper handbook for its task"]
  end

  crOK{"Every page<br/>scores 5?"}
  crGo["Go-ahead"]
  crFb["Feedback<br/>each page's score, and what it needs to reach 5"]

  find --> sec --> secOK
  secOK -- no --> secBlock
  secOK -- yes --> update --> build --> scripts --> ciOK
  ciOK -- no --> ciFb
  ciOK -- yes --> pages --> crOK
  crOK -- yes --> crGo
  crOK -- no --> crFb

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  classDef go fill:#E1F5EE,stroke:#0F6E56,color:#085041,stroke-width:2px
  classDef stop fill:#FAECE7,stroke:#993C1D,color:#712B13,stroke-width:2px
  class update,build,scripts untrusted
  class pages,sec trusted
  class find,ciOK,crOK,secOK neutral
  class crGo go
  class ciFb,crFb,secBlock stop
  style ci fill:none,stroke:#993C1D,stroke-dasharray:4 4
  style codeReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
  style securityReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
```

## What a review does

Every `poll_seconds`, the reviewer asks Gerrit for open changes on `main` that aren't work in progress. It reviews each patch set it hasn't reviewed yet, oldest first, one at a time.

0. **Task permissions.** The commit must name a task from [`Writer/tasks.toml`](../Writer/tasks.toml) (`Task: <id>`), and every file the change touches must be one that task may change. The reviewer checks this itself, before anything else, so an author can't widen a task by naming it. Otherwise it votes Verified −1 and stops.
1. **Security check.** Before anything else, the AI security check reads the commit message, the list of changed files and the diff, as text, with no tools. The diff and file list run from where the change leaves `main`, so they include any unmerged changes it's stacked on. The change's text can't open or close the sections the AI's instructions are written in. None of the change's code runs. If the check blocks the change, or can't give a verdict, the review stops there: the change is never built. The check's reasoning is kept in the reviewer's logs and never posted.
2. **Dependencies.** The change's `lean-toolchain`, `lakefile.toml` and `lake-manifest.json` must only name sources allowed in `reviewer.toml`, the toolchain must be a released Lean version (like `v4.36.0`, not a `pr-release` or nightly build), every package in `lake-manifest.json` must be pinned to a commit already merged to its repository's default branch (checked with GitHub before any download, so unreviewed branches and fork commits are refused), and `lakefile.lean` isn't allowed, since it can run code. The toolchain and packages are then downloaded in a sandbox with network access. Only those three files are present there, never the change's Lean code. The step fetches Mathlib's prebuilt files and Physlib's (from Physlib's own cache, `lake-cache.physlib.io`, as Physlib's `lake exe get_cache` does), so it takes a few minutes and nothing of Physlib is compiled; if Physlib's prebuilt files are missing for that version, it builds Physlib from source instead, which takes far longer. PhyslibFrontier doesn't depend on PhyslibAlpha, the second library in Physlib's repository: CI's `55-no-physlib-alpha` refuses any import of it. A download is reused by every change with the same three files and the same download command.
3. **CI.** First the **static security checks**, [`CI-scripts/05-static-security`](CI-scripts/05-static-security): deterministic checks on the change's text, in plain Python with no model, before anything of it runs. They block code that runs while Lean compiles or imports (`#eval`, `run_cmd`, `initialize`, `elab`, metaprogramming), `IO` and the file system, `unsafe`, `implemented_by` and `extern`, a new `axiom`, `native_decide` and weakened checking, anything naming Lean's build output, build settings and toolchain changes outside the version bump, files other than Lean, Markdown, the bibliography, a paper's data and the build files (executables, symbolic links, binaries), invisible and lookalike characters, encoded strings, raw HTML, odd links and secrets. They match anywhere in a Lean file, comments included: strict rather than clever. CI scripts whose names start with `0` run before the build, and if one fails, nothing is built. Then the build, the first time any of the change's code runs. The build runs in the sandbox with no network, and fails on any warning, including `sorry`. If it passes, every script in [`CI-scripts`](CI-scripts) runs in name order, each on only the files the change adds or modifies: the copyright header, then Physlib's style, module documentation and root import checks, a check that each file is in one of Physlib's areas, a ban on `theorem`, Physlib's Lean linter, and the question evidence check. All the scripts run even if one fails, up to `script_parallel` (12, so all of them) at once, and the end of each failing script's output is posted. Each step gets a fresh container, so nothing a step starts can outlive it. The build gets its own copy of the packages, except those listed in `read_only_packages` (Mathlib, most of the 8.3 GB), which it sees read-only straight from the download instead: no change can alter them, and not copying them saves about 30 s a review. The scripts see the packages read-only, as downloaded, rather than the build's copy, which the change's code could have written to; the question evidence check also has Lean's kernel check the whole library again before it trusts what the build compiled.

   **The build starts from `main`'s.** While there is nothing to review and `main` has moved on, the reviewer builds `main` in the same sandbox and keeps its build output (only from merged code, never from a change's build). A change's build starts from a copy of it, so Lean recompiles only the modules the change touches and those that import them, instead of the whole library. Only for a dependency set already downloaded for a change it reviewed.
   Then, only once CI passes, the **code review** scores the change out of 5 against each page of the review handbooks separately, with one AI reviewer per page, and passes only if every page scores 5. Every change gets the **Code** handbook (Physlib's contribution handbook, minus an exclusion list, with PhyslibFrontier's own pages); a question, direction or paper change also gets the **Evidence**, **Direction** or **Paper** handbook. See [`handbooks/README.md`](handbooks/README.md). Each reviewer also gets the change's task. A change names its task with a `Task: <id>` line in its commit message, where `<id>` is a task in [`Writer/tasks.toml`](../Writer/tasks.toml), such as `Task: clean-up`.
4. **Votes**, in one review message:

   | Label | Pass | Fail |
   | --- | --- | --- |
   | Verified | +1, CI passed | −1, with the failing output |
   | Code-Review | +1, every handbook page scored 5 | −1, with every page's score, what each page below 5 needs changed, and line comments |
   | Security-Check | +1, passed | −1, no reason given, and the review stops |

   Any −1, from any reviewer server, blocks the change until a new patch set is uploaded. The vote values are set in `reviewer.toml`. If the AI declines to review, or the change is too large for it, that label gets no vote, and the message says a person needs to look.
5. **Submit.** If the votes now allow the change to merge, the reviewer submits it. It also checks every poll for approved changes that haven't merged (Gerrit may not have been ready when it voted) and submits them.

**Progress on the change's log.** As it goes, the reviewer notes on the change where it is, as messages that email no one: when it starts on a patch set, when the security check passes (saying whether the dependencies need downloading), and when CI passes, then its verdict. PhyslibArena's Workflow page shows them live. The rules for reading this log are in [`app/changelog.py`](app/changelog.py), which the writers and the Arena load too.

**Claims.** One writer works on a goal (a question, a direction or a paper) at a time (the `question`, `direction` and `paper` tasks; other tasks claim nothing). A writer claims one before starting on it by opening a work-in-progress change for it (which the reviewer doesn't review); the real work later replaces it as a new patch set, marked ready for review. The reviewer keeps the claims, with the `[claims]` settings in `reviewer.toml`:

- It refuses a change for a question, direction or paper (Verified −1) while someone else has an older open change for the same one, claimed or not.
- It abandons a claimed change, freeing what it works on, when the writer hasn't opened it for review within `hours` (1) of claiming it or of starting to revise it, plus `hours` for each request for more time (at most `more_time`, 3); when the writer hasn't started revising within `hours` of a review that sent it back (again plus `hours` for each request for more time, which a writer busy with another change makes); and when it has been sent back after `revisions` (3) revisions. A writer holds at most `per_writer` (2) claims at once.
- When a change has passed review but Gerrit can't merge it, because `main` moved on, it says so on the change, once per patch set, naming the conflicting files (a `conflict` message). The change's writer then brings it up to date as a new patch set, which is reviewed in full again; for a claim, the writer has `hours` to start, as after a review that sent it back. Patch sets made after a change first passed review are updates: they don't count toward `revisions` or the patch-set limit, but a change gets at most `updates` (4). A change that has had them all and still can't merge, or is sent back, is abandoned.
- A verdict that sends a claimed change back says until when its writer may start revising.
- When it abandons a change because a deadline passed while it was sent back, it says so, and the writer may come back to it later: `physlib-frontier work` restores it and carries on, provided no one else has an open change for what it works on by then.
- It closes a change for a question, direction or paper that didn't start as a claim, the first time it sees it, saying how to claim instead. Changes it had already reviewed before this rule (opened by hand, or before claims existed) stay open and aren't held to the deadlines.

**Changes left behind.** A writer that can't get its change to pass on its own computer uploads it anyway, without saying so, and the reviewers judge it as usual. A change the reviewers sent back stays open, and writers revise it, at most 3 times; once its 4th patch set is sent back, the reviewer abandons it (a claimed change, once its 3rd revision is sent back): `physlib-frontier work` revises changes with Code-Review or Verified −1 before starting new work (never one the security check blocked). A change for a question, direction or paper is only revised by its own writer, under the claim rules above. Once a day, the reviewer abandons changes it has reviewed that have had no activity for `abandon_after_days` (14) in `reviewer.toml`, with a message saying how to restore them, so the queue shows only live work. A change still waiting for its first review is never abandoned.

**Goals: questions, directions and papers.** A change for the `question` task must name its question with a `Question: <id>` line, a change for the `direction` task its direction with a `Direction: <id>` line, and a change for the `paper` task its paper with a `Paper: <arXiv id>` line; otherwise it gets Verified −1. The reviewer reads that question, direction or paper from `Questions/<id>/Question.md`, `Directions/<id>.md` or `Papers/<id>/_defaults.json` in the repository, as it is on `main` where the change starts, never from the change itself, so a change can't rewrite what it is judged against. The code review checks the change against it, with the [Evidence handbook](handbooks/Evidence/Evidence.md) for questions, the [Direction handbook](handbooks/Direction/Direction.md) for directions, and the [Paper handbook](handbooks/Paper/Paper.md) for papers. A paper's `links.jsonl` must also be one JSON object per line, which the reviewer checks itself, before the security check (Verified −1 otherwise). The reviewer never contacts PhyslibArena. A new change that still uses the old names for questions (`Task: goal`, a `Goal:` line, or files under `Goals/`) gets Verified −1, with a message asking its writer to update (`git pull`); past changes with the old names are still read as questions, for claims and history.

**Changes from PhyslibArena.** When a maintainer approves a question, a direction or a paper on PhyslibArena, the Arena opens a change adding `Questions/<id>/Question.md`, `Directions/<id>.md` or `Papers/<arXiv id>/_defaults.json`, for the task `add-question`, `add-direction` or `add-paper`. The reviewer accepts those tasks only from the Arena's Gerrit account (`[arena] account` in `reviewer.toml`), only when they add exactly one file (a Markdown file that starts with a `# Title` line, or for a paper one JSON object), and only when the commit names the approving maintainer (`Approved-by:`). It runs the security check, then votes Verified +1 and Code-Review +1 without a build or code review: the maintainer's approval is the human review.

A maintainer can also edit, move or remove questions, directions and papers on PhyslibArena, with the tasks `edit-question`, `edit-direction`, `question-to-direction`, `direction-to-question`, `remove-question`, `remove-direction` and `remove-paper`. The same rules apply (the Arena's account, `Approved-by:`, only the files the task allows), and each task's `arena_action` says what the change must do: an edit rewrites one existing file, a removal only deletes files, and a move adds one new file and deletes the old ones. A renamed file counts as its old path deleted and its new path added, so the task must allow both.

If a review crashes, for example because the network fails, the reviewer tries again on the next pass. After `max_attempts` it gives up and says so on the change.

**Reviewer keys.** The reviewer has no API key of its own: it reviews only with the Anthropic or OpenAI API keys people add on their PhyslibArena Profile page, and with none available, changes wait. People add a key for the reviewer to use: on their own changes only, or on anyone's, up to a number of reviews a day they choose. They can pause or delete it at any time, and see whether it works, how many reviews it has done, and which changes it reviewed: the server names the change and patch set when it asks the Arena for a key, and the Arena keeps the latest 100 uses of each key for its owner. A review ends by naming its model and who contributed the key: "AI reviewer: claude-opus-5-5 (Anthropic), on a key from @alice" if the owner chose to be named (a box they tick when adding the key, or later), otherwise "…, on a contributed key". A key that failed before the model answered isn't credited. The Arena's Workflow page shows the same credit, only on reviews that voted, so no one but a reviewer server can claim it.
- **Encryption:** the browser encrypts the key before it is sent ([`Arena/web/src/keys/reviewer-key-encrypt.js`](../Arena/web/src/keys/reviewer-key-encrypt.js)), to this server's public encryption key. It uses X25519 and ML-KEM-768 together, in the X-Wing construction, then AES-256-GCM, with the key's id, owner, scope and provider as associated data. So the Arena stores only ciphertext it can't read, and can't change whom a key reviews for or pass one provider's key off as another's. (Keys added before OpenAI keys were taken use a first format without the provider, and are read as Anthropic keys.)
- **Choosing a key:** for each review the reviewer asks the Arena for one key ([`app/reviewer_keys.py`](app/reviewer_keys.py)). It gets the change author's own key if they have one free, else one at random among those open to anyone. The author is whoever uploaded the patch set, not the change's owner: anyone may upload a patch set onto an open change, and that mustn't spend the owner's key. The reviewer checks a key marked "only my changes" belongs to that author before using it.
- **One model per change:** an Anthropic key is used with the Claude model in `[ai]` (`reviewer.toml`), an OpenAI key with the model in `[ai.openai]`: OpenAI's model in the same tier as the Claude one, with the same prompts, efforts and scoring. Each review that used a key ends with a line naming its model, such as `AI reviewer: gpt-6.2-sol (OpenAI)`. For later patch sets the reviewer reads its own first such line and asks the Arena only for keys of that provider, also when it switches keys part way through a review. So a change is held to one model's bar from its first review to its last, and with no key of that provider free, it waits. Reviews from before models were named were all Claude's.
- **Using a key:** the reviewer's main process never holds an API key. Each stage of a review (the security check, the code review) runs in a short-lived process ([`app/keyholder.py`](app/keyholder.py)), which:
  1. turns off core dumps, stops other processes reading its memory, and locks its memory into RAM, so nothing can reach swap;
  2. then reads the private key, decrypts the one key, checks it with a free call, makes the calls, and returns only the results.
  It refuses to decrypt a key if it can't protect it: the container needs its `memlock` limit (`compose.yaml`). Reviewer keys then turn off on that server, and changes wait, until that's fixed. When it exits, the operating system takes back its memory.
- **Reviewing again, when a maintainer asks:** a change the reviewers couldn't vote on (they gave up, or a handbook page couldn't be scored) is listed on PhyslibArena's Maintainer page, where a maintainer can ask for it to be reviewed again. Each round, the server reads those requests from the Arena (with its server token) and forgets as reviewed only a patch set it gave no verdict on itself, so the loop reviews it afresh; it notes on the change who asked. The Arena can ask for a review, never decide one.
- **When the provider fails otherwise:** a refusal the reviewer doesn't recognise as the key's (or an outage) isn't counted against the change: the key rests for an hour, and the change is tried again after 10, 20, 30... minutes on another key, giving up with a message only after `max_provider_errors` (4) such failures. What the provider said goes to the server's log. Spend and usage limits set on an Anthropic workspace count as out of credit.
- **When a key fails:** if a key fails during a review (refused by its provider, out of credit, rate limited), the reviewer reports it to the Arena, for the key's owner to see, and goes on with another key; if there is none, the change waits. A review that ends up not using its key is given back.
- **Setting a server up:** each server makes its encryption key pair, and a token it shows the Arena, the first time it starts, in its data volume (`reviewer-keys/`, readable by the reviewer only). It then prints the entry to add to [`reviewer-keys/servers.json`](reviewer-keys/servers.json); reviewer keys stay off on that server until the entry is merged.
- **Limits:** someone with root on the reviewer server could read a key from memory while a review runs. So could someone who takes over the reviewer's container, since it can start containers through Docker. The page asks people to use a key in its own Anthropic workspace or OpenAI project with a spend limit, which caps what any misuse could cost them.

Everything the reviewer remembers is in the `physlib-reviewer_data` Docker volume: what it has reviewed, the full CI logs of each review in `logs/`, and the security review's reasons for blocking.

## Trusted reviewers

A maintainer can make someone a **trusted reviewer**, on PhyslibArena's Maintainer page. While their writer runs `physlib-frontier review` (or `write-review`, which also writes), it is online on the Arena, and a reviewer server hands them a change's two AI checks, the security check and the code review, instead of doing them on a reviewer key ([`app/desk.py`](app/desk.py), the Arena's [`review_desk.py`](../Arena/backend/review_desk.py), the writer's [`writer/review.py`](../Writer/writer/review.py)).

| Step | Where |
| --- | --- |
| What a change may touch, and its other text checks | The server |
| The AI security check and the code review | The trusted reviewer's computer, reading the change as text |
| The static security checks, the build and CI | The server, in the sandbox, only if the trusted reviewer's security check passed and their code review didn't send the change back (then the server votes at once, and the next patch set is built and checked) |
| The votes, and merging | The server, naming the trusted reviewer |

- **Only text leaves the server.** A job carries the change exactly as the server describes it for its own AI checks, and the prompts and handbook pages it would use itself. The trusted reviewer's model gets it on standard input, with no tools (Claude Code in its safe mode, the API, or Codex with its tools switched off); nothing of the change is checked out, built or run on their computer.
- **The servers' own models.** A trusted reviewer does the checks with Claude (Claude Code or their Anthropic API key) or with OpenAI's model through Codex on their ChatGPT subscription: in either case the model this server would use for that provider (`[ai]` or `[ai.openai]`), at the same efforts. The signed answer says which, and the server refuses any other backend or model. Unlike reviews on reviewer keys, a trusted reviewer's review doesn't tie a change to one provider: it can go to a trusted reviewer whichever provider reviewed it before, and later reviews on keys aren't held to the provider a trusted reviewer used.
- **Every answer is signed.** A trusted reviewer's writer signs each answer with its own Ed25519 key, which never leaves their computer (`Writer/secrets/review-signing-key`), and the server accepts an answer only if it is signed by the public key listed for that reviewer in `reviewers` under `[desk]` in `reviewer.toml`. That list changes only by a merged change, so PhyslibArena can't make an answer count. The writer signs its requests to the Arena with the same key, so there is no token or password: the Arena accepts a trusted reviewer's request only signed with the key listed for them, made within two minutes, and only once. A maintainer adds someone with the line their `physlib-frontier review --public-key` prints, which also gives a link that opens an issue asking for it (their Arena Profile page makes the same issue); the Arena won't let a trusted reviewer go online until their key is there. Someone reviewing from several computers has a line, and a key, for each; the server and the Arena accept any of them, and removing one line stops only that computer. Removing all their lines, or their trust on the Arena, stops them at once.
- **Only an exact, current answer counts.** The job's fingerprint covers the change, its patch set, the prompts and the pages; the signed answer must carry the server's own fingerprint and its own *review version*, a hash of `app/ai.py`, `app/desk.py`, the two prompts and reviewer.toml's `[ai]`, `[code_review]` and `[security_review]`. The writer refuses a job whose prompts aren't its own copy's, or with more than 80 handbook pages, and refuses to review at all unless its copy is exactly the latest `main`, with nothing edited (checked again every 30 minutes). Answers are checked strictly (`desk.check_result`). If the change gets a new patch set during the wait, the answer isn't used.
- **The review names who did it, and when:** its last line reads, for example, `AI reviewer: claude-opus-5-5 (Anthropic), on the computer of trusted reviewer @alice with Claude Code, finished 2026-12-22 14:05 UTC`, or `AI reviewer: gpt-6.2-sol (OpenAI), on the computer of trusted reviewer @alice with Codex on their ChatGPT subscription, …`.
- **No one waits long.** The server hands a change off only while a trusted reviewer with its review version is online with room for it (a check-in every 30 seconds, lapsing after 90). It then waits up to `take_seconds` (2 minutes) for someone to take it and `answer_seconds` (15 minutes) for the answer (`[desk]` in `reviewer.toml`), and otherwise, or if anything is wrong, does both checks itself on a reviewer key. If the Arena can't be reached, no one is online.
- **Only their own changes, if they like:** a trusted reviewer can review only changes they uploaded themselves (`--self-review-only`, and always with `write-review`); the Arena then tells the server they're available only for those. `allow_own_changes = false` under `[desk]` makes the server refuse a trusted reviewer's answer for their own change.
- **A failed hand-off isn't repeated:** that patch set is reviewed on the server for the next 30 minutes.
- **The writer and the reviewer never share anything,** even on one person's computer: each check is a fresh model call with nothing from the writer, and `write-review` writes in a separate process.
- **What can't be checked:** that a trusted reviewer ran unmodified code. The version and fingerprint catch an out-of-date or mismatched reviewer, not a deliberately altered one; that is why only people a maintainer trusts can do it, and why a maintainer can remove that trust at once (which ends the jobs they hold). The static security checks still run on the server either way.

## Writing CI scripts

See [`CI-scripts/README.md`](CI-scripts/README.md) for what each script checks and how to write a new one.

## Run a reviewer server

[`server/README.md`](server/README.md) explains how to set one up. Once it's running, it updates itself from this repository's `main` branch, so every reviewer server runs the same code with the same settings.
