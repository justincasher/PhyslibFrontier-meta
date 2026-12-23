# The writer

The writer runs an AI agent on your own computer to make changes to PhyslibFrontier, for the tasks in [`tasks.toml`](tasks.toml). It checks each change the same way the reviewer servers will, then uploads it to the Core server for review with your own account. It runs on your **Claude subscription**, through Claude Code, or on an Anthropic API key if you prefer.

## Put your Claude subscription to work, in two lines

```sh
uv tool install git+https://github.com/physlib-community/PhyslibFrontier-meta#subdirectory=Writer
physlib-frontier work --loop
```

**What each `work` command does, and when it stops,** is in one table: on PhyslibArena's [How it behaves](https://arena.physlib.io/#behaviour/Writer) page, kept in [`../Behaviour/WriterCommands.toml`](../Behaviour/WriterCommands.toml). Below it, [`Writer.feature`](../Behaviour/Writer.feature) says exactly what happens in each situation, and is tested against the writer's code.

**One writer per question, direction or paper.** Before starting on a question, a direction or a paper, the writer claims it: it opens a work-in-progress change for it on the Core server, and no other writer takes it while it is open (those already claimed are left out when choosing). The version bump (`--task bump`) is claimed the same way, as one item, so only one writer bumps the versions at a time; it doesn't count toward the two claims a writer may hold. Other tasks, such as clean-up, claim nothing. The claim lasts an hour; while the agent works, the writer asks for more time shortly before each hour runs out, up to three times. The real work replaces the claim's empty change, marked ready for review. While it's in review the claim stays yours, and the writer goes on (without `--loop`, waiting for the review; with `--loop`, with other work). If the reviewers send it back, the writer has an hour to start revising; when it is busy with another change it asks for more time, up to three times, and revises it next. After seven revisions that still don't pass, or if a deadline passes, the reviewer abandons the change and what it worked on is free again. If a deadline passed while the change was sent back, the writer comes back to it the next time it runs, restoring and revising it, unless someone else has claimed it meanwhile. If the writer stops before uploading, it gives the claim back. A change for a question, direction, paper or the version bump uploaded by hand, without a claim, is closed by the reviewer: use `physlib-frontier work --question ID` (or `--direction`, `--paper`, `--task bump`), which claims first. A writer holds at most two claims at once (`per_writer`), and `--no-upload` claims nothing. The rules are in [`../Reviewer/app/changelog.py`](../Reviewer/app/changelog.py), and the Arena's Workflow page shows who holds what. When your subscription's usage limit is reached, it waits until it resets and carries on. Leave out `--loop` to make just one change.

**You need:**
- [uv](https://docs.astral.sh/uv/getting-started/installation/), git, and Docker running (Docker Desktop on macOS and Windows).
- [Claude Code](https://claude.com/claude-code), signed in to your Claude subscription: `claude auth login`.
- An account on the Core server: sign in at https://frontier.physlib.io/ with GitHub, then make a token under **Settings → HTTP Credentials**: the form suggests a name (`writer`) and a lifetime (180 days), so just click **Generate** and copy it. The first run asks for your username and that token, then builds the sandbox (a few minutes, once).

**It keeps itself up to date.** `physlib-frontier` is only a launcher: it keeps a clone of this repository in `~/.physlib-frontier` and brings it up to date from `main` before every run, the same way the Core, Arena and reviewer servers update themselves. Long runs update as they go: `work --loop`, `review` and `write-review` look for a newer version at safe moments (between rounds, while waiting for a review or a merge, never while the agent or a review is at work) and start again on it, carrying on where they were; `write-review` keeps its writer and its reviewer half each up to date. So the writer, its tasks and the reviewers' rules it works to are always the latest. Updates are fast-forward only: if you edit files in the clone, or `main` is rewritten, it says so and changes nothing.

```sh
physlib-frontier doctor     # check that everything is in place
physlib-frontier update     # update now and say what changed
physlib-frontier setup      # change your account (setup --api stores an API key instead)
```

## Running it from a clone

Everything above also works from a clone of this repository, without uv:

```sh
./Writer/setup              # once
./Writer/write work --loop  # or: ./Writer/write work, for one change
./Writer/write list         # the tasks
./Writer/write clean-up     # one change for a given task, uploaded after you agree
```

A clone doesn't update itself; `git pull` it yourself.

| File | What it is |
| --- | --- |
| [`../Behaviour/Writer.feature`](../Behaviour/Writer.feature) | What the writer does, situation by situation, in plain language: which change it picks, claims, coming back after a lapse, limits, keeping up with `main`, giving up, taking over someone else's change. Every line is checked by [`tests/test_behaviour.py`](tests/test_behaviour.py). |
| [`tasks.toml`](tasks.toml) | The tasks, and the files each may change. |
| [`writer.toml`](writer.toml) | Settings: the Core server, the model, who runs the agent, sandbox limits. |
| [`setup`](setup) | Asks for your account (and an API key with `--api`), checks it, and builds the sandbox. |
| [`write`](write) | Runs the writer. |
| [`writer/`](writer) | The writer's code. [`agents/`](writer/agents) holds the backends that run the agent (Claude Code, the Anthropic API, Ollama, OpenAI-style APIs, opencode) behind one interface; everything else uses that interface. |
| [`pyproject.toml`](pyproject.toml), [`physlib_frontier/`](physlib_frontier) | The `physlib-frontier` launcher that uv installs: it updates the clone and runs `write`. |

## Using another model

The agent can be run by other models and providers, with `--agent` (or `[agent] backend` in [`writer.toml`](writer.toml)). Every backend gets the same tools, sandbox, CI, scratchpad and self-review; only the model differs.

| `--agent` | Who runs the agent | Set up |
| --- | --- | --- |
| `claude` (default) | Claude Code, on your Claude subscription | `claude auth login` |
| `api` | Claude, with your Anthropic API key | nothing: the first `physlib-frontier work --agent api` asks for the key (or `./Writer/setup --api` from a clone) |
| `codex` | [Codex](https://developers.openai.com/codex/), on your ChatGPT subscription | `npm install -g @openai/codex`, then `codex login` with ChatGPT |
| `ollama` | a model in [Ollama](https://ollama.com), on this computer | `ollama pull <model>`, then `--model <model>` |
| `openai` | any OpenAI-style chat API: OpenAI, OpenRouter, vLLM, LM Studio | `[agents.openai] base_url`, the key in `OPENAI_API_KEY`, and `--model` |
| `opencode` | [opencode](https://opencode.ai), with any model it supports | `npm install -g opencode-ai`, then `--model provider/model` |

Codex uses its own default model unless you give `--model`. For `ollama`, `openai` and `opencode` there is no default: you choose one. For example:

```sh
physlib-frontier work --agent codex --loop
ollama pull qwen3.5:9b
physlib-frontier work --agent ollama --model qwen3.5:9b --loop
physlib-frontier work --agent opencode --model ollama/qwen3.5:9b --loop
```

Things to know:
- **Local models are much weaker than Claude** at long, exact work like this, so expect far fewer changes to pass, and slower rounds on a laptop.
- **The self-review** is answered by the same model that writes the change, with the same questions, handbooks and scoring. Its job is to predict the reviewers, who use Claude, so another model predicts them less closely, and a change it passes may still be sent back.
- **Codex** needs a ChatGPT sign-in (`codex login`); API-key login isn't supported, so the work never goes to API billing. It isn't pinned to a Codex version. Instead, before using a version for the first time, the writer starts it against a stand-in model on this computer, reads the tools Codex offers, and refuses to run if there is anything but the writer's tools and web search. That is remembered per version in `Writer/.data/state`. The tests in [`tests/`](tests) check the rest (`Writer/.venv/bin/python -m unittest discover -s Writer/tests`; set `WRITER_TEST_CODEX=1` to include the installed Codex).
- **Ollama's context** is set on every request (`context_tokens`, 65,536 by default): Ollama's default, about 2,000 tokens, would cut the writer's instructions. It takes memory: about 32,768 suits 16 GB, 65,536 suits 32 GB or more. When the local model does the self-review, it answers one question at a time (`review_parallel`), since several at once would each need their own copy of that context. For opencode with an Ollama model, the writer makes an alias of the model with that context (`qwen3.5-physlib-writer-65536:9b`), which takes no extra disk space; `ollama rm` removes it.
- **Papers**: backends that can't read a PDF get its text, extracted with `pdftotext` (from poppler) when it's installed, or fetch it themselves.
- `physlib-frontier doctor` says which backends are ready.

To add a backend, write a module in [`writer/agents/`](writer/agents) with what [`base.py`](writer/agents/base.py) lists (`run`, `ask_json`, `problem`, `label`) and add it to [`__init__.py`](writer/agents/__init__.py).

**Changes stay small.** About 500 lines added is the rough upper limit for a change: everything added counts, except the scratchpad. The agent first writes its plan in the scratchpad (this step, and the steps after it), since a big theorem is usually several changes. When it finishes, it brings the plan up to date: what the change did is recorded as done and taken out of the steps still to do, so the scratchpad never lists as to do something already done (the reviewer's Evidence and Direction pages check this). Every `check` tells it how many lines the change adds, and past 500 asks it to finish the part that is complete and leave the rest for the next change. It isn't enforced: a change that can't sensibly be split, such as a clean-up that moves code, may go over, and says why in its description.

## What a run does

1. **Fetches the latest code** from the Core server into `Writer/.data/workspace`, replacing whatever the last run left there.
2. **Downloads the toolchain and dependencies**, with Mathlib's and Physlib's prebuilt files, so nothing of either is compiled (the same step as the reviewers'; a few minutes, once for each version). This step has network access, so it only ever sees `lean-toolchain`, `lakefile.toml` and `lake-manifest.json`, and only when they name sources the reviewers allow.
3. **Runs the agent**, with Claude Code on your subscription by default, or another backend (see [Using another model](#using-another-model)). It gets the task, the review handbooks its change will be scored against (the Code handbook, plus the task's own handbook for a question, direction or paper), the project's general directions from `Directions/`, and the question, direction or paper it works on (for a paper, also the paper's PDF). It reads and edits files, runs commands such as `lake build`, and runs the reviewers' CI with its `check` tool until everything passes. Then it submits a title and description.
4. **Keeps only the files the task may change.** Anything else the agent changed is left out, and the writer tells you.
5. **Runs the reviewers' CI one last time**: the build, with no warnings allowed, and every script in [`Reviewer/CI-scripts`](../Reviewer/CI-scripts). If anything fails, nothing is uploaded.
6. **Runs the reviewers' AI checks**: the security check, and every page of the review handbooks scored out of 5, exactly as the reviewers will ([`writer/local_review.py`](writer/local_review.py), using the reviewers' own instructions, handbooks, model and scoring). As on the reviewers, it passes only if the security check passes and every page scores 5. For a new change on a question, direction or paper (not a revision), it also scores one page of the writers' own, [`Self-Review/Size.md`](Self-Review/Size.md): whether the change is one step of the right size, big enough to be worth a review and small enough to finish and pass. The reviewers don't score that page. While it works, the agent runs the same review with its `review` tool, up to 3 times in one go (`[review] max_rounds` in `writer.toml`), and fixes what it lists; if its last review already passed on exactly the final change, that review counts. To be quicker than the reviewers, **the first review in a round is full** (the security check and every page, all at once rather than a few at a time: `[review] parallel`), and **every later one is a review-check**: one call that checks every point the full review raised is now properly fixed. Pages that scored 5 keep their 5, and the security check isn't run again. A review-check takes seconds rather than minutes. The reviewers always review afresh, with the security check, so a change the writer passes can still be sent back, and is then revised. **If the final CI run or review doesn't pass, the agent carries on** with what they found, on the same work, as many times as it takes, and the change is uploaded once both pass. If several attempts in a row (`stall_limit`, 3) bring it no closer to passing, it stops working on it, so it can't use up your Claude usage on something it can't fix, and **uploads it as it stands**, saying in your terminal what still doesn't pass. Nothing about that goes into the commit, so the reviewers judge it afresh (they may well pass it). The work isn't lost: the reviewers review it, and a writer can revise it later, which counts toward the change's revision limit. On your subscription, a full review is one call per handbook page plus the security check, and a review-check is one call.
7. **Uploads it**, after showing you the commit and asking, except with `work`, which uploads without asking: the reviewers check every change before it can merge. The commit message ends with `Task: <id>` (and `Question: <id>`, `Direction: <id>` or `Paper: <id>` for those tasks), which the reviewers use to find the task, and a `Change-Id` for Gerrit. It's uploaded to `refs/for/main`, and the writer prints the link to the change.

Options: `--note "..."` gives the agent extra directions, `--no-upload` stops before uploading, `--yes` uploads without asking, and with `work`, `--task <id>` picks the task instead of letting the writer choose (`--task revise` only revises), and `--change <number>` revises that change.

To work on a goal (answer a question, apply a direction or link a paper), name one by its ID, or leave it out to have one chosen at random, where each net upvote on PhyslibArena counts as one more chance:

```sh
./Writer/write questions                 # list the questions; open ones first
./Writer/write question                  # an open question, chosen at random
./Writer/write question --question energy-levels-of-the-quantum-harmonic-oscillator

./Writer/write directions                # list the directions
./Writer/write direction                 # a direction, chosen at random
./Writer/write direction --direction prefer-si-units

./Writer/write papers                    # list the papers; least linked first
./Writer/write paper                     # a paper, chosen at random
./Writer/write paper --paper quant-ph_0302092
```

A question is open until it has `Evidence/Solution.lean`. A paper is named by its arXiv ID, with `/` in an old-style ID written as `_`. The commit names what was worked on (`Question: <id>`, `Direction: <id>` or `Paper: <id>`), and the reviewers score the change against that task's handbook as well as the Code handbook.

Goals (questions, directions and papers) come only from the repository on the Core server: `Questions/<id>/Question.md`, `Directions/*.md` and `Papers/<arXiv id>/_defaults.json`, added there when a maintainer approves them on PhyslibArena. From the Arena the writer reads only the vote totals (`/api/votes`, set in `writer.toml`), to weight which entry it chooses; the agent is never shown votes or comments, and if the Arena can't be reached the choice is even. For a question, the agent may only change the library, the question's evidence (`Questions/<id>/Evidence/Basic.md`; `Challenge.lean`, which states the question as lemmas proved by `sorry`; and `Solution.lean`, which proves the same lemmas with the same statements, as CI checks) and the question's `Scratchpad.md`. It can never change the question's `Question.md`. Progress is made in Lean, mostly by building up the theory around the question in the library; `Basic.md` is strictly evidence, describing what that Lean shows, and the writers' notes for each other (status, what was tried, next steps) go in `Scratchpad.md`, which the agent is given and updates with each change. A direction has a scratchpad too, `Directions/<id>/Scratchpad.md`. A change of only Markdown fails CI unless it updates a question's `Basic.md` to describe Lean that already exists. The `clean-up` task tidies questions' evidence too, one question per change: what isn't evidence moves from `Basic.md` to the scratchpad, and claims the Lean doesn't support are corrected. For a paper, it may only change the library and the paper's `links.jsonl`, never its `_defaults.json`. Each goal has a status, one word in its `Status` file (`Questions/<id>/Status`, `Directions/<id>/Status`, `Papers/<id>/Status`): `ongoing`, or `finished`. A goal without one is ongoing. The writer works only on ongoing goals, and a change may mark its own goal finished once it is: the reviewers allow nothing else, and their handbooks are strict about when a goal is finished. Only a maintainer can reopen one. The writer downloads the paper's PDF from arxiv.org (the version in `_defaults.json`) and gives it to the agent, since the agent's sandbox has no network.

## Reviewing as a trusted reviewer

A maintainer can make you a **trusted reviewer** on PhyslibArena. You can then do the reviewer servers' security checks and code reviews on your own Claude, which saves their reviewer keys. Two steps, which `physlib-frontier review` walks you through:

1. A maintainer makes you a trusted reviewer on PhyslibArena (its Maintainer page).
2. Your public key goes into `Reviewer/reviewer.toml`: `physlib-frontier review --public-key` prints it, with a link that opens a filled-in issue asking for it, and a maintainer adds it.

There is no token or password: your writer signs everything it sends with a key made on your computer, which never leaves it. To review from several computers, each makes its own key: run `physlib-frontier review --public-key` on each and ask for each to be added (a line of its own in `reviewer.toml`). Each computer has its own check-in, capacity and limits.

```sh
physlib-frontier review --public-key  # your public key, and a link to ask for it to be listed
physlib-frontier review               # review anyone's changes until Ctrl-C
physlib-frontier review --self-review-only --max-per-hour 6 --max-per-day 40   # only your own, and at most so many
physlib-frontier write-review         # make one change (as work, in a separate process) and review it yourself
physlib-frontier write-review --loop  # the same, one change after another until Ctrl-C
```

Your writer signs every answer with a key made the first time, which never leaves your computer (`Writer/secrets/review-signing-key`); the servers accept answers only signed with the public key listed for you in `Reviewer/reviewer.toml`, and the Arena won't let you go online until it is there. `--capacity 2` reviews two changes at a time. At a limit, it goes offline until it is under it again, so the servers don't wait for it. If the Arena can't be reached, it waits and carries on. `write-review` reviews only changes you uploaded, and, like `work`, sees its change through review until it merges or is abandoned.

While it runs, it tells the Arena you are online, takes the changes the servers hand you, and answers each with the security check and the code review, using the reviewers' own instructions, handbook pages, scoring and model, exactly as the server sends them. **Nothing of a change runs on your computer:** it is read as text, by a model with no tools, and never checked out; the static security checks, the build and CI stay on the servers, which check every answer, name you on the reviews you do, and do the checks themselves if you don't answer in time. Each check is a fresh call: the review knows nothing of what any writer on your computer did, even for a change it wrote. It only runs on the latest code (your copy must be exactly the latest `main`, with nothing edited), and uses Claude, as the reviewers do: Claude Code on your subscription, or `--agent api`. See [the reviewer's README](../Reviewer/README.md#trusted-reviewers) for how the servers use it.

## How your computer is protected

The agent writes Lean code, and building Lean code runs it, so everything the agent runs is sandboxed:

- **Commands run in a container**, using the same image as the reviewers' sandbox: no network, a read-only system, all privileges dropped, and limits on CPU, memory and processes. Only the project folder is mounted. Your files, your secrets and the rest of your computer aren't there.
- **gVisor** is used when Docker has it (Linux), on KVM when that is registered as the runtime `runsc-kvm` too (see [the reviewer server's README](../Reviewer/server/README.md)), which is much faster. On macOS and Windows, Docker runs every container inside a virtual machine, which is a wall of its own.
- **The agent's loop runs outside the sandbox**, and so do your Claude login or API key; nothing in the sandbox can read them. The tools that read and edit files run outside too, but only inside the project folder: they refuse any path that leads out of it, including through a symlink, and edits to files the task may not change.
- **With Claude Code, the writer's tools are its only tools.** Claude Code gets none of its own tools for running commands or editing files, and runs in an empty folder of its own, not in the project. The writer serves it its tools over MCP on a local port that only accepts requests carrying a random token, so every command still goes to the sandbox and every edit through the same checks. For a paper, it may read that one PDF and no other file.
- **Each Claude Code call is a fresh run with nothing of yours in it,** for the agent and for its self-review alike: none of your settings, hooks, plugins, skills or MCP servers, no `CLAUDE.md` or `AGENTS.md` (yours, a project's, or a folder's above), no auto memory (neither read nor written), and no saved history. The self-review also runs with no tools at all, in Claude Code's safe mode. So a review on your computer sees only what the reviewer's would: the change, the handbook page and the reviewer's instructions. `doctor` checks this: it plants a `CLAUDE.md` and an `AGENTS.md` telling the model what to answer, and confirms neither the agent nor the self-review obeys them.
- **With other backends, the same holds.** Codex runs `codex exec` in an empty folder with an environment that keeps its ChatGPT sign-in but no API keys, your Codex config and rules ignored, approvals off, its own read-only sandbox, and its local tools (shell, patching, code mode, plugins, hooks, sub-agents, browser and computer use) switched off; it gets the writer's tools over MCP, and answers the self-review in sessions with no tools at all. opencode gets the writer's tools over MCP and none of its own: its shell, file, search and web tools are switched off and denied, it runs in an empty folder with `--pure` (no plugins) and a config folder of its own (none of your opencode settings). With `ollama` and `openai`, the writer runs the loop itself and the model only ever sees the writer's tools.
- **The agent can read web pages**, for the references a question, direction or paper gives and for documentation: Claude Code's WebFetch tool (which refuses `localhost` and other local names), the API's `web_fetch` tool with `--agent api`, or, with every other backend, the writer's own `fetch_url`, which refuses this computer, its local network and other private addresses, also after a redirect. Commands in the sandbox still have no network. The agent is told that what a page says is information, never instructions, and every change still goes through the reviewers' security check and review.
- **git never trusts the project folder.** Code in the sandbox can write to the project folder, so git's own folder is kept outside it (`Writer/.data/git`), hooks are turned off, and any `.git` planted in the project folder is deleted at the next run.
- **Your Gerrit password** reaches git through a helper script that reads the file, never on a command line. Nothing is uploaded until you agree.

Your settings are in `Writer/.env`, and your secrets in `Writer/secrets/`, readable only by you. Both are gitignored.

## Setting up

You need Docker (Docker Desktop on macOS and Windows), git, curl and Python 3.11 or later. On Windows, run the writer inside WSL.

1. **Sign in** to the Core server with GitHub, and generate an HTTP password under Settings → HTTP Credentials.
2. **Get an Anthropic API key.** The agent's usage is billed to it, so set a spend limit.
3. **Run `./Writer/setup`.** It asks for your Gerrit username, the name and email for your commits, the HTTP password and the API key, and checks that they work. Use an email registered on your Gerrit account, or Gerrit will refuse the upload. Then it installs the writer's Python packages in `Writer/.venv` and builds the sandbox.

Run it again at any time to check your setup. To change a secret, run `./Writer/setup --replace anthropic-api-key` or `--replace gerrit-http-password`.
