# The writer

The writer runs an AI agent on your computer to make changes to PhyslibFrontier. It checks each change the way the reviewer servers will, then uploads it to the Core server for review under your account.

## Quick start

```sh
uv tool install git+https://github.com/physlib-community/PhyslibFrontier-meta#subdirectory=Writer
physlib-frontier work --loop
```

You need:
- [uv](https://docs.astral.sh/uv/getting-started/installation/), git, and Docker running (Docker Desktop on macOS and Windows). On Windows, run everything inside WSL.
- An agent: [Claude Code](https://claude.com/claude-code) signed in to your Claude subscription (`claude auth login`), or [Codex](https://developers.openai.com/codex/) signed in with ChatGPT (`codex login`). Other options are under [Choosing the agent](#choosing-the-agent).
- An account on the Core server: sign in at https://frontier.physlib.io/ with GitHub, then click **Generate** under **Settings → HTTP Credentials** and copy the token.

The first run asks for your Gerrit username and that token, then builds the sandbox (a few minutes, once). Leave out `--loop` to make one change.

```sh
physlib-frontier work                          # choose a useful task, make one change, see it through review
physlib-frontier work --question ID            # work on one question (or --direction ID, --paper ID, --task bump)
physlib-frontier questions                     # list the questions (also: directions, papers, list for the tasks)
physlib-frontier doctor                        # check that everything is in place
physlib-frontier update                        # update now and say what changed
physlib-frontier setup                         # change your account
```

Other `work` options:
- `--note "..."`: extra directions for the agent.
- `--no-upload`: stop before uploading.
- `--task ID`: choose the task (`--task revise` only revises a change that was sent back).
- `--change N`: revise change N.

What each command does, and when it stops, is on PhyslibArena's [How it behaves](https://arena.physlib.io/#behaviour/Writer) page ([`WriterCommands.toml`](../Behaviour/WriterCommands.toml)). Every situation is spelled out in [`Writer.feature`](../Behaviour/Writer.feature), which is tested against the code.

**It keeps itself up to date.** `physlib-frontier` is only a launcher. It keeps a clone of this repository in `~/.physlib-frontier` and fast-forwards it to `main` before every run. Long runs (`work --loop`, `review`, `write-review`) also update at safe moments and carry on where they were. If you edit the clone, it stops updating and says so.

It is tested on Linux, macOS and Windows (WSL) on every change.

## Choosing the agent

With no `--agent`, the writer uses the first of these that is ready:
1. Claude Code.
2. Codex.
3. A stored Anthropic API key.

When it isn't Claude Code, it says why. With none ready, it stops before setting anything up and gives the command for each option.

| `--agent` | Runs the agent with | Set up |
| --- | --- | --- |
| `claude` | Claude Code, on your Claude subscription | `claude auth login` |
| `codex` | Codex, on your ChatGPT subscription | `npm install -g @openai/codex`, then `codex login` with ChatGPT |
| `api` | Claude, on your Anthropic API key | the first `physlib-frontier work --agent api` asks for the key |
| `ollama` | a model in [Ollama](https://ollama.com) on this computer | `ollama pull <model>`, then `--model <model>` |
| `openai` | any OpenAI-style API (OpenAI, OpenRouter, vLLM, LM Studio) | the key in `OPENAI_API_KEY`, `[agents.openai] base_url`, and `--model` |
| `opencode` | [opencode](https://opencode.ai), with any model it supports | `npm install -g opencode-ai`, then `--model provider/model` |

Every agent gets the same tools, sandbox, CI and self-review; only the model differs. Things to know:
- **Local models are much weaker than Claude** at this work: expect far fewer changes to pass.
- **The self-review uses the same model as the writing.** The reviewers use Claude (or OpenAI's model), so another model predicts them less closely.
- **Codex** accepts only a ChatGPT sign-in, never an API key. Before using a new Codex version, the writer checks it offers no tools but the writer's own.
- **Ollama's context** is set on every request (`context_tokens`, 65,536 by default; about 32,768 suits 16 GB of memory).
- `physlib-frontier doctor` says which agents are ready.

The settings are in [`writer.toml`](writer.toml). To add an agent, write a module in [`writer/agents/`](writer/agents) with what [`base.py`](writer/agents/base.py) lists, and add it to [`__init__.py`](writer/agents/__init__.py).

## What a run does

1. **Claims what it works on.** For a question, direction, paper or the version bump, it opens a work-in-progress change first, so no other writer takes the same one (see below).
2. **Fetches the latest code** from the Core server, and downloads the toolchain and the dependencies' prebuilt files (once for each version).
3. **Runs the agent.** The agent gets the task, the review handbooks its change will be scored against, and the question, direction or paper it works on (with the paper's PDF). It edits files and runs commands such as `lake build` in the sandbox until the change builds, then uses two tools, in this order, until each passes:
   - `review`: the reviewers' AI checks, until every handbook page scores 5. It builds the change first, and doesn't review (or count) a change that doesn't build. Reviewing first means the slow full CI runs once, after the review's fixes, rather than before and after them.
   - `CI-check`: the reviewers' CI. While the agent fixes things, it runs again only the scripts that failed in its last full run, with the security checks and the build; `CI-check(full=true)` runs everything.
4. **Keeps only the files the task may change.**
5. **Runs the reviewers' CI and AI checks itself.** CI is the build, with no warnings allowed, and every script in [`Reviewer/CI-scripts`](../Reviewer/CI-scripts). The AI checks ([`local_review.py`](writer/local_review.py)) are the security check and a score out of 5 for every handbook page, with the reviewers' own instructions and scoring. A change passes only if every page scores 5. A new change is also scored against [`Self-Review/Size.md`](Self-Review/Size.md), on whether it is one step of the right size.
6. **Sends the agent back** with what failed, until the change passes. If 3 tries in a row (`stall_limit`) bring it no closer, it uploads the change as it stands, so the work isn't lost.
7. **Uploads it** and prints the link. The commit ends with `Task: <id>` (and `Question:`, `Direction:` or `Paper:`), which the reviewers use.

To be quick:
- The first AI review in a round is full, with every call at once.
- Later reviews only check that each point raised is fixed.
- CI isn't run again on files that already passed.

The reviewers always review afresh, so a change the writer passes can still be sent back. It is then revised.

The output is numbered steps, `[12 · 3:45] …`, with the time since the round began:
- `writer:` the writer's own actions.
- `agent:` what the agent says.
- `tool(…):` the agent's tool calls.

**Changes stay small:** about 500 added lines at most, not counting the scratchpad. The agent writes its plan in the scratchpad first and updates it as it goes. A change that can't sensibly be split may go over, and says why.

## Claims: one writer per goal

- **A claim lasts an hour.** While the agent works, the writer asks for more time before each hour runs out, up to three times.
- **The change's own work replaces the claim.** The claim then stays yours while the change is in review.
- **If the reviewers send the change back,** the writer has an hour to start revising, with more time if it's busy. After seven revisions that don't pass, or a missed deadline, the reviewer abandons the change and the goal is free again.
- **A writer holds at most two claims.** The version bump doesn't count toward them, and only one writer can hold it.
- **A goal's change must start as a claim.** One uploaded without a claim is closed: use `work --question ID` (or `--direction`, `--paper`, `--task bump`).
- **If the writer stops before uploading,** it gives the claim back. `--no-upload` claims nothing.

The rules are in [`changelog.py`](../Reviewer/app/changelog.py), and the Arena's Workflow page shows who holds what.

## Goals, and what a change may touch

Questions (`Questions/<id>/`), directions (`Directions/<id>.md`) and papers (`Papers/<arXiv id>/`) come from the repository on the Core server. A maintainer adds them there after approving them on PhyslibArena.
- **Choosing at random:** leave out the ID and one is chosen at random, each net upvote on the Arena counting as one more chance. The agent never sees votes or comments.
- **A question:** the agent may change the library, the question's evidence (`Evidence/Basic.md`, `Challenge.lean`, `Solution.lean`) and its `Scratchpad.md`, never `Question.md`. `Basic.md` only describes what the Lean shows; notes for other writers go in the scratchpad. A question is open until it has `Evidence/Solution.lean`.
- **A paper:** the library and the paper's `links.jsonl`. The writer downloads the paper's PDF for the agent, since the sandbox has no network.
- **A goal is `ongoing` or `finished`,** as its `Status` file says. Writers work only on ongoing goals, and a change may mark its own goal finished. Only a maintainer can reopen one.

## Reviewing as a trusted reviewer

A maintainer can make you a trusted reviewer. You then do the reviewer servers' AI checks (the security check and the code review) on your own computer, which saves their reviewer keys.

```sh
physlib-frontier review --public-key   # your public key, with a link to ask for it to be added
physlib-frontier review                # review changes until Ctrl-C
physlib-frontier review --self-review-only --max-per-hour 6 --max-per-day 40
physlib-frontier write-review --loop   # write changes, and review only your own
```

- **Setting up:** a maintainer makes you a trusted reviewer on the Arena's Maintainer page and adds your public key to `Reviewer/reviewer.toml`. `review` walks you through both steps.
- **Signing:** every answer is signed with a key that never leaves your computer. To review from several computers, add a key for each.
- **The model:** reviews run on the reviewer servers' own model for how you run it. That's Claude with Claude Code or `--agent api`, or OpenAI's model (`[ai.openai]`, at the same efforts) with Codex (`--agent codex`).
- **Version:** reviewing runs only on exactly the latest `main`, with nothing edited.
- **Nothing of a change runs on your computer.** A model with no tools reads it as text. The build and CI stay on the servers, which check every answer, name you on the review, and do the checks themselves if you don't answer in time.

More in [the reviewer's README](../Reviewer/README.md#trusted-reviewers).

## How your computer is protected

Building Lean code runs it, so everything the agent runs is sandboxed:

- **Commands run in a container** with no network, a read-only system, no privileges and resource limits, using the reviewers' sandbox image. Only the project folder is mounted. On Linux it uses gVisor when Docker has it; on macOS and Windows, Docker's virtual machine is a further wall.
- **Your logins and keys stay outside the sandbox,** with the agent's loop and its file tools. The file tools refuse any path outside the project folder, symlinks included, and edits to files the task may not change.
- **The agent has only the writer's tools,** served to it over a local, token-protected port. Claude Code, Codex and opencode run in an empty folder with their own tools switched off.
- **Each call is fresh,** with none of your settings, hooks, plugins, memory, history or `CLAUDE.md`/`AGENTS.md`. The self-review has no tools at all. `doctor` checks this.
- **The agent can read web pages,** but never this computer or your local network, and commands in the sandbox still have no network. What a page says is treated as information, never instructions.
- **git never trusts the project folder.** Its own folder is kept outside, hooks are off, and a planted `.git` is deleted.
- **Your settings and secrets** are in `Writer/.env` and `Writer/secrets/`, readable only by you, and gitignored. Your Gerrit password never appears on a command line.

## Running from a clone

Everything works from a clone of this repository too, with `./Writer/write` in place of `physlib-frontier`. A clone doesn't update itself.

```sh
./Writer/setup              # once: your account, then the sandbox (--api also stores an API key)
./Writer/write work --loop
./Writer/write doctor
```

| File | What it is |
| --- | --- |
| [`prompts/`](prompts) | Everything the agent is told: [`agent.md`](prompts/agent.md) first, then its task's instructions in [`tasks/`](prompts/tasks). See [`prompts/README.md`](prompts/README.md). |
| [`tasks.toml`](tasks.toml) | The tasks, the files each may change, and its prompt. |
| [`writer.toml`](writer.toml) | Settings: the Core server, the models, the agent, sandbox limits. |
| [`setup`](setup), [`write`](write) | Set up; run the writer. |
| [`writer/`](writer) | The code: [`tools/`](writer/tools) holds the agent's tools, one file each, [`agents/`](writer/agents) one module per program that can run it. |
| [`Self-Review/`](Self-Review) | The writers' own review page, which only their self-review scores. |
| [`physlib_frontier/`](physlib_frontier) | The `physlib-frontier` launcher. |
| [`tests/`](tests) | The tests: `python -m unittest discover -s tests`, from `Writer/`. |
