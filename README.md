# PhyslibFrontier-meta

This is an experimental project related to the conversation here: 

https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F/with/644726317 


More details to come shortly.

## Aim

1. A community effort to set up the best workflow for autoformalizing physics, with the intent of answering physics-related questions (this repo).
2. To use the the outcome to answer physics-related questions (the Physlib arena). 

## Words

- **Goal**: something people propose on PhyslibArena for the writers to work on. A goal is a **question** (a physics result to establish, in `Questions/<id>/`), a **direction** (general guidance, in `Directions/`) or a **paper** (an arXiv paper to link to the library, in `Papers/`).
- **Task**: a kind of work a writer does, listed in [`Writer/tasks.toml`](Writer/tasks.toml): one for each kind of goal (`question`, `direction`, `paper`), plus clean-up, attribution, bumping versions and the like.

## Contribute with your Claude subscription

```sh
uv tool install git+https://github.com/physlib-community/PhyslibFrontier-meta#subdirectory=Writer
physlib-frontier work --loop
```

This runs the writer on your computer: it picks a useful task, makes a change, checks it and uploads it for review, again and again until you press Ctrl-C, and keeps itself up to date. You need uv, git, Docker, [Claude Code](https://claude.com/claude-code) signed in to your subscription, and an account on [frontier.physlib.io](https://frontier.physlib.io/). See [`Writer/README.md`](Writer/README.md).

## Parts to this project 

The project has four parts, plus the behaviour files that describe them. Each has its own README with more detail. The table lists the files you're most likely to want to change, and when you might want to.

| Part | File or folder | When to contribute here |
| --- | --- | --- |
| **[Core](Core)**: the Gerrit server that hosts the code and pending changes | [`project.config`](Core/project.config) | If you want to change who can upload, vote or merge, or which votes a change needs before it merges. |
| | [`gerrit.config`](Core/gerrit.config) | If you want to change the Core's settings (address, GitHub sign-in, ports). |
| | [`server/`](Core/server) | If you want to change how the Core is installed on a server, updated or secured. [`Core/server/README.md`](Core/server/README.md) has the instructions for running it. |
| | [`status/`](Core/status) | If you want the public status page to check or show something new. |
| **[Reviewer](Reviewer)**: the trusted servers that check each change and vote on it | [`CI-scripts/`](Reviewer/CI-scripts) | If you have an automated, deterministic check that you think every change should pass, such as a linter or a style rule a script can decide. |
| | [`prompts/`](Reviewer/prompts): [`code-review.md`](Reviewer/prompts/code-review.md) | If you want to change *how* the AI code reviewer judges a change, such as how strict it is or what it may count against a change. The rules themselves belong in the handbook pages (next rows). |
| | [`handbooks/`](Reviewer/handbooks): [`Code/`](Reviewer/handbooks/Code) | If you have a softer rule about code, one that needs judgement rather than a script, that applies to PhyslibFrontier. A page here with the same name as a Physlib handbook page replaces it, and `physlib_exclude` in `reviewer.toml` leaves Physlib pages out. If the rule applies to Physlib more generally, add it to [Physlib's contribution handbook](https://github.com/leanprover-community/physlib/tree/master/docs/ContributionHandbook) instead, which the Code handbook includes. |
| | [`handbooks/Evidence/`](Reviewer/handbooks/Evidence), [`Direction/`](Reviewer/handbooks/Direction), [`Paper/`](Reviewer/handbooks/Paper) | If you want to change what counts as good evidence for a question, a faithful application of a direction, or a correct link from a paper. Each is used only for its own task. |
| | [`prompts/security-check.md`](Reviewer/prompts/security-check.md) | If you've spotted a way a change could harm a machine that builds it, mislead the reviewers, or make an unproved result look proved, which the security check should block. |
| | [`reviewer.toml`](Reviewer/reviewer.toml) | If you want to change settings every reviewer server shares: vote values, sandbox limits, allowed dependency sources, the AI model, or review limits. |
| | [`app/`](Reviewer/app), [`sandbox/`](Reviewer/sandbox) | If you want to change how the reviewer itself works: finding changes, running CI, calling the AI, voting, or the sandbox that builds changes. |
| | [`server/`](Reviewer/server) | If you want to change how a reviewer server is installed, updated or secured. [`Reviewer/server/README.md`](Reviewer/server/README.md) has the instructions for running one. |
| **[Writer](Writer)**: the AI agent you run on your own computer to make a change | [`tasks.toml`](Writer/tasks.toml) | If you want to propose a new kind of task for the writer, or change which files a task may edit. |
| | [`prompts/`](Writer/prompts) | If you want to change what the agent is told: [`agent.md`](Writer/prompts/agent.md), what every agent is told first (how its change is reviewed, how to work), and [`tasks/`](Writer/prompts/tasks), the instructions for each task, for example [`question.md`](Writer/prompts/tasks/question.md) for working on a question. [`prompts/README.md`](Writer/prompts/README.md) lists them all. |
| | [`writer/`](Writer/writer), [`writer.toml`](Writer/writer.toml) | If you want to change the agent itself: its tools ([`writer/tools/`](Writer/writer/tools), one file each), the programs that can run it ([`writer/agents/`](Writer/writer/agents)), its model, sandbox, or how it checks and uploads a change. |
| **[Arena](Arena)**: the PhyslibArena website, where people submit questions, directions and papers for a maintainer to approve | [`web/`](Arena/web) | If you want to improve the website's pages, layout or styles. See the [design guide](Arena/DESIGN.md) first. |
| | [`backend/`](Arena/backend) | If you want to change how submissions are handled, approved and added to the repository, or how sign-in works. |
| | [`server/`](Arena/server) | If you want to change how the Arena is installed on a server, updated or secured. [`Arena/server/README.md`](Arena/server/README.md) has the instructions for running it. |
| **[Behaviour](Behaviour)**: what each part does, situation by situation, checked by tests | [`Writer.feature`](Behaviour/Writer.feature), [`Reviewer.feature`](Behaviour/Reviewer.feature), [`Core.feature`](Behaviour/Core.feature) | If you think a part should behave differently in some situation. Change the scenario, then the code and its test, in the same pull request. The Arena shows these on its *How it behaves* page. |



## Server layout

```mermaid
flowchart TB
  askers([People with questions or directions])
  keyowners([People adding reviewer keys])
  providers([AI providers])

  subgraph arena["PhyslibArena server"]
    question["Holding area<br/>submitted questions, directions and papers"]
    arenaReviewer["Maintainer<br/>approves or rejects"]
    keystore["Reviewer keys<br/>encrypted in the browser, kept only as ciphertext"]
  end

  author["Author servers × N<br/>anyone can add one, personal AI keys"]

  subgraph core["Core server: hosts code, runs none"]
    changes["Pending changes<br/>refs/changes"]
    main["Main branch<br/>Questions/, Directions/ and Papers/ live here"]
  end

  subgraph reviewer["Trusted reviewer servers × N: identical, each run by a trusted person"]
    sandbox["Sandbox<br/>runs tests, no keys"]
    ai["AI reviewer<br/>code review and security check"]
    keyholder["Key process<br/>decrypts one key per stage, in locked memory"]
    account["Certified reviewer account<br/>the only account that can vote"]
  end

  askers -- "A. submit" --> question
  question -- "B. review" --> arenaReviewer
  arenaReviewer -- "C. approved: the Arena opens a change" --> changes
  main -- "D. read questions, directions and papers" --> author

  keyowners -- "1. add a key (whose changes, reviews a day)" --> keystore
  author -- "2. personal keys" --> providers
  author -- "3. upload change" --> changes
  changes -- "4. fetch" --> sandbox
  sandbox -. "5. results and read-only text" .-> ai
  keystore -- "6. one key per review, still encrypted" --> keyholder
  keyholder -- "6. decrypted only inside it" --> ai
  ai -- "6. review request" --> providers
  sandbox -- "7. CI result" --> account
  ai -- "7. review and security verdicts" --> account
  account -- "8a. Verified (CI)" --> changes
  account -- "8b. Security-Check (AI)" --> changes
  account -- "8c. Code-Review (AI)" --> changes
  changes -- "9. merge when all three pass" --> main
  main -. "10. the Arena shows questions, directions and evidence" .-> arena

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  class author,changes,sandbox,question untrusted
  class ai,keyholder,keystore,account,arenaReviewer trusted
  class keyowners,providers,main,askers neutral
  style core fill:none,stroke:#0F6E56
  style reviewer fill:none,stroke:#5F5E5A,stroke-dasharray:4 4
  style arena fill:none,stroke:#5F5E5A,stroke-dasharray:4 4
```