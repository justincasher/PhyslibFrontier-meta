# Code for the core server

The Core server is a [Gerrit](https://www.gerritcodereview.com/) server. It hosts the `PhyslibFrontier` project and its pending changes, but never runs any submitted code.

| File | What it is |
| --- | --- |
| [`gerrit.config`](gerrit.config) | Server settings: address, GitHub sign-in, ports. |
| [`project.config`](project.config) | Who may upload, vote and merge, and the votes a change needs. |
| [`setup/`](setup) | Applies the two files above to Gerrit. Run by [`server/setup`](server/setup). |
| [`setup/theme/`](setup/theme) | PhyslibFrontier's look for Gerrit: [`physlib-frontier.js`](setup/theme/physlib-frontier.js) sets the Physlib colours and fonts, the "Physlib FRONTIER" wordmark and the "experimental" notice, and suggests a name and a 180-day lifetime in the HTTP Credentials token form; [`fonts/`](setup/theme/fonts) holds the Geist fonts it uses (SIL Open Font License). |
| [`server/`](server) | Runs the Core on a server and keeps it updated from `main`. [`server/README.md`](server/README.md) has the instructions. |
| [`initial-setup`](initial-setup) | A local trial of the Core on your own machine. |
| [`status/`](status) | The public status page. |
| [`../Behaviour/Core.feature`](../Behaviour/Core.feature) | What the Core does, situation by situation, in plain language: who may do what, when a change can merge, and the status page. Every line is checked by [`tests/test_behaviour.py`](tests/test_behaviour.py). |

## How it works

Steps A and B happen when [`server/setup`](server/setup) runs: on the first install, and again whenever a commit to this repository's `main` changes these files. Steps 1–7 happen for every change.

```mermaid
flowchart TB
  source(["Import source<br/>GitHub mirror or existing Gerrit"])
  setup["./Core/server/setup<br/>reads gerrit.config and project.config"]
  github(["GitHub<br/>sign-in"])
  authors(["Authors<br/>anyone signed in with GitHub"])
  reviewers(["Trusted reviewer servers<br/>members of Certified Reviewers"])
  readers(["Anyone<br/>no sign-in needed"])
  mirror(["GitHub mirror<br/>read-only copy"])

  subgraph core["Core server: Gerrit behind HTTPS, runs no submitted code"]
    access["Access rules from project.config<br/>no direct pushes to main"]
    changes["Pending changes<br/>refs/changes"]
    votes["Votes<br/>Verified · Security-Check · Code-Review"]
    rules{"All three at max<br/>and none at min?"}
    main["main branch"]
  end

  source -- "A. full history, first run only" --> setup
  setup -- "A. import branches and tags" --> main
  setup -- "B. apply settings" --> access

  github -. "1. confirms who people are" .-> core
  authors -- "2. upload a change,<br/>or update or build on someone else's" --> changes
  changes -- "3. fetch the change" --> reviewers
  reviewers -- "4. vote<br/>Certified Reviewers only" --> votes
  votes --> rules
  rules -- "no: stays pending,<br/>a new upload resets the votes" --> changes
  rules -- "5. yes: the reviewer that cast<br/>the final vote submits" --> main
  main -- "6. push every merge" --> mirror
  main -- "7. read and clone" --> readers

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  class authors,changes untrusted
  class reviewers,votes,access trusted
  class source,setup,github,readers,mirror,rules,main neutral
  style core fill:none,stroke:#0F6E56
```

Any signed-in user can upload a change, upload a new version of someone else's change, or build a new change on top of one. A new version resets the votes and is reviewed again from scratch, so unresolved comments don't block merging.

## Set up the server

[`server/README.md`](server/README.md) explains how to run the Core on a server with one script, and how the server then updates itself from this repository's `main` branch. The Arena is set up separately, on the same machine or another. To change how the Core behaves, edit `gerrit.config` or `project.config` through a pull request; the server applies the change within about five minutes of it merging.

## Try it on your own machine

```sh
./Core/initial-setup --local
```

This runs the Core at http://localhost:8090 with the same configuration code as the server. It uses Gerrit's development sign-in, where anyone can sign in as any account, and never pushes to GitHub. `--local --from gerrit` works too. To stop it, run `docker compose -p physlib-core-local down`. Add `-v` to also delete its data.

## Status page

`https://frontier.physlib.io/status` shows whether the server is healthy. It refreshes every minute.

| Check | Needs attention when |
| --- | --- |
| Gerrit | it doesn't answer |
| Disk | less than 10% of the disk is free |
| HTTPS certificate | it expires within 14 days (Caddy normally renews it 30 days before) |
| GitHub mirror | the mirror's `main` has differed from Gerrit's for over 15 minutes |
| Review queue | a change has waited over an hour for a reviewer server's vote |
| Core updates | the last update failed or was refused, or none has run for 30 minutes (on the server only) |
| Arena | the Arena doesn't answer (when `ARENA_URL` is set) |
| Arena updates | the same as Core updates, for the Arena's server (when `ARENA_URL` is set) |

The page also lists when each reviewer server last voted and the most recent merges. It shows nothing that isn't already public in Gerrit.

A page on the server can't tell you the server is down. For that, point a free uptime monitor (such as UptimeRobot) at `https://frontier.physlib.io/status/health`. That address returns 200 when every check passes and 503 otherwise. `/status/json` gives the same data as JSON.

In a local trial the page is at http://localhost:8091/status.

The status page also shows changes created and merged during the last 30 UTC
calendar days (including the current partial day). The `pipeline` object in
`/status/json` contains the daily counts, last successful collection time, missing
timestamp counts and an error indicator. Creation uses Gerrit's `created` field;
merges use `submitted` on merged changes, never the last update time. On a failed
refresh the previous statistics are retained and marked stale.

Open and recent change queries follow Gerrit's pagination marker. Collection is
bounded; a known incomplete query is reported as a failure, not a partial total.
Offset pagination is not an atomic snapshot, so concurrent changes can still affect
counts. Run the unit tests from the repository root with
`python -m unittest discover -s Core/status`.

## What the setup does

- **Runs** Gerrit 3.15.0 from the official image. On the server, [Caddy](https://caddyserver.com/) provides HTTPS in front of it (see [`server/`](server)). Git goes over HTTPS; Gerrit's SSH port (29418) is only published on a local run, not on the server.
- **Signs in with GitHub** using the [OAuth plugin](https://github.com/davido/gerrit-oauth-provider) v3.15.0. The plugin download is checked against a fixed checksum.
- **Creates the groups** that `project.config` names, and writes `project.config` to the project exactly as it is in this repository.
- **Mirrors to GitHub** (when `MIRROR_PUSH_TOKEN` is set): every change merged in Gerrit is pushed to [PhyslibFrontier_mirror](https://github.com/physlib-community/PhyslibFrontier_mirror), so GitHub becomes a read-only copy. Only branches and tags are pushed. Use a fine-grained token with "Contents: read and write" on that one repository.
- **Lets `project.config` switch off Gerrit's default rule** that unresolved comments block merging. Gerrit marks that rule as not changeable by projects, so the setup lifts that mark, for this one rule only.
- **Turns off** installing plugins through the web interface, since the Core server shouldn't take code from anyone.
- **Keeps an admin login for automation.** The built-in `admin` account gets a random HTTP password, stored only in the `physlib-core_setup-state` Docker volume. Setup uses it for later runs and for `--grant-admin`.
- **Restarts Gerrit only when needed**, that is when a file Gerrit reads at startup changed. `project.config` changes apply without a restart.

On the server, all data lives in Docker volumes whose names start with `physlib-core_` (see `docker volume ls`). Gerrit stores the code, every change, vote and comment, the accounts and the groups as git repositories in `physlib-core_git`.

### Pipeline statistics

The status service collects public Gerrit changes independently of the health
checks. It queries all open changes plus changes updated in the last 30 days;
historical measurements use 30 UTC calendar days, including the partial current
day. No submitted Lean code is executed. The existing health endpoints retain
their meaning; a failed statistics refresh does not change the health verdict.

- **Backlog:** current open changes, including older changes. WIP is separate;
  negative labels take precedence over positive labels; all three positive
  labels are required for approval. Open age measures time since creation.
- **Daily activity:** creation and merge timestamps; abandonment counts are
  observed Gerrit abandonment events (including changes later restored).
- **Durations:** nearest-rank p50 and p90, with sample counts. First-review time
  measures creation to first tagged reviewer message for changes created in
  the window; merge time measures creation to submission for changes merged in
  the window. Unobserved events are not treated as zero.
- **Review outcomes:** explicit tagged reviewer votes in the window, grouped
  by change, patch set and label, with negative votes taking precedence.
  Missing votes are excluded. First-patch approval is the fraction of decisive
  observed patch-1 outcomes with all three positive votes and no negative
  votes; partial outcomes are reported separately. A review message without a
  vote counts towards observed reviewed patch sets, not a pass or failure.
- **Task outcomes:** merges and observed abandonment events grouped by the
  current commit's recognised Task trailer. Missing or unrecognised tasks
  are grouped as other_or_unknown. These are counts, not success rates.
- **Participation:** distinct observed public owner IDs for changes created
  in the window and reviewer IDs on tagged messages in the window. These
  are accounts, not people or running agents; no account IDs are exported.

All estimates are conditional on publicly visible records and available fields.
Review labels are not independent scientific correctness measures. The
dashboard flags missing fields, stale snapshots and unavailable statistics.
The CSV at `/status/pipeline.csv` provides daily counts with collection time,
staleness and missing-field indicators. The JSON endpoint includes full
aggregate sample counts and data gaps, not raw review text.

Historical review fields and tag formats should be checked against the running
Gerrit before relying on these metrics. No writer-side resource usage, model
cost, exact stage durations or Lean declaration counts are inferred.

### Configured Lean toolchain

The status page displays the configured Lean version from `lean-toolchain`
at the current immutable Gerrit main revision. The JSON snapshot records
its collection time and revision for provenance. Mathlib and Physlib pins
are not collected or displayed. This is not a measurement of installed
worker software.

### Library and scientific observatory

A separate collector reads anonymous Gerrit main with a bounded shallow bare Git
fetch (256 commits). It does not check out files or execute Lean, hooks, package
scripts or submodules. It samples up to six first-parent revisions at weekly
boundaries over the last 30 days. It checks main every ten minutes and reuses an
unchanged snapshot for up to an hour. Collection errors retain the last snapshot.
Questions are read from `Questions/<id>/Question.md`, and in past revisions from
`Goals/<id>/Goal.md`, their name before questions were called questions. Past
changes for the `goal` task count as the `question` task.

- Counts cover regular Lean files beneath PhyslibFrontier/, excluding question
  evidence and the root aggregator. Lines include blanks and comments.
  Declaration and import counts are lexical approximations, not elaborated
  declarations. Attributes, macros and multiline imports can be missed.
- Subjects are top-level source directories, not a curated physics taxonomy.
  Import counts measure files with direct local imports.
- Added and removed lines and modified files count observed first-parent diffs
  within retained 30-day history; shallow history may limit coverage.
- Question states measure presence of merged evidence files, not proof verification.
  Literature counts measure parseable annotation objects, including noMatch,
  not the fraction of a paper formalised.
- The observatory JSON object includes revision, history and coverage flags.
  Exact declaration counts, completion times, dependency graphs, curated
  coverage and computational telemetry require further work.

File, byte and history limits bound analysis. Source collection runs in a
separate thread and cannot alter the health verdict.

Only aggregate account counts are displayed; no contributor leaderboard is published. Active author accounts count recognised writer tasks created within the window.

Rejection categories use only the current reviewer's structured CI failure
headings and handbook score tables. Unrecognised negative votes are
unclassified; repeated category occurrences on a patch set are collapsed.
Code and CI outcomes are also grouped by task. Directory-level contribution
counts use the current patch-set file list of changes created in the window;
one change can touch several directories. Missing file lists are counted.

The source CSV at /status/observatory.csv exports revision-linked history and
coverage flags. Local import counts are lexical, not elaborated declaration dependencies. Question solution-file transitions are observed from consecutive first-parent trees;
elapsed time uses commit timestamps and requires both creation and completion to be observed. Baseline questions
are left-censored, and restored evidence can create another transition.

The dashboard separates recognised writer, Arena and unknown tasks. Headline
review rates, first-patch approval and failure classifications describe only
recognised writer tasks. Arena submissions can receive CI and code-review
approval without a build. Backlog stages distinguish security blocks, CI
rejections, code review rejections and incomplete current-patch reviews;
they are observations, not worker liveness. Question completion follows the
Writer convention (Solution.lean exists); all-three-file completeness is
reported separately. Approved papers have a _defaults.json file. Literature
annotations are broken down by explicitly recorded relation; unspecified
relations are not inferred from defaults. Library size is descriptive, not a
success target. No contributor rankings or files-without-imports metric.
