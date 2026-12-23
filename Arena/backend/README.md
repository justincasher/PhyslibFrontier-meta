# The Arena's server

A small Python web server using only the standard library (Python 3.10 or later).

| File | What it does |
| --- | --- |
| [`server.py`](server.py) | The web server: pages, the API below, and its command-line options. |
| [`submissions.py`](submissions.py) | The holding area: submitted questions, directions and papers, in SQLite. |
| [`core.py`](core.py) | The link to the Core: reads `Questions/`, `Directions/` and `Papers/` from a clone of the repository, and opens a change when a submission is approved. |
| [`reviewing.py`](reviewing.py) | The Review process page: the reviewers' handbooks, instructions and CI checks, read from the `Reviewer/` folder of the same checkout (`--reviewer-dir`; mounted read-only on a server), with Physlib's handbook pages downloaded as the reviewers do. |
| [`behaviour.py`](behaviour.py) | The How it behaves page: the feature files of the `Behaviour/` folder of the same checkout (next to `--reviewer-dir`, or `--behaviour-dir`; mounted read-only on a server), parsed into rules, scenarios and steps. |
| [`activity.py`](activity.py) | The Activity dashboard: reads the last 30 days of changes from the Core (at most every 20 seconds) and gives each a status, its votes, its log (claims, uploads, the reviewer's progress and verdicts), its claim's state and deadline, and what the reviewer is doing on it, read with `Reviewer/app/changelog.py` and the `[claims]` settings of `Reviewer/reviewer.toml` (`--reviewer-dir`). |
| [`papers.py`](papers.py) | Reads a paper's Literature Links files, applies its `_defaults.json`, and shapes the links for the page. |
| [`arxiv.py`](arxiv.py) | Looks a submitted paper up on arXiv's API, and writes its `_defaults.json`. |
| [`reviewer_keys.py`](reviewer_keys.py) | Reviewer keys: Anthropic or OpenAI API keys people add on their Profile page for the reviewer to use, stored only as the ciphertext their browser made (`../web/src/keys/reviewer-key-encrypt.js`), in `reviewer-keys.sqlite3`. Chooses a key for each review a reviewer server asks for (of the providers it names), counts it against the key's daily limit, and records how the key did. The reviewer servers and their public keys are listed in `Reviewer/reviewer-keys/servers.json` (`--reviewer-dir`). |
| [`github_auth.py`](github_auth.py) | "Sign in with GitHub": OAuth with PKCE, sessions stored only as hashes. It keeps no GitHub tokens. |

## API

| Path | Who | Returns or does |
| --- | --- | --- |
| `GET /api/state` | anyone | whether submissions are open, and who is signed in |
| `GET /api/questions`, `GET /api/questions/<id>` | anyone | approved questions, and one question with its evidence files |
| `GET /api/directions` | anyone | approved directions |
| `GET /api/reviewing` | anyone | the review handbooks with every page's text and GitHub links, the CI checks, the reviewers' instructions |
| `GET /api/activity` | anyone | the last 30 days of changes (status, votes, log, claim, review progress) and submissions; a pending or rejected submission's title is shown only to maintainers and its author |
| `GET /api/papers`, `GET /api/papers/<id>` | anyone | papers with counts of their links, and one paper with every link |
| `POST /api/submissions` | signed in | submit `{kind: "question" \| "direction", title, text}`, or `{kind: "paper", arxiv, text?}` |
| `GET /api/submissions/mine` | signed in | your submissions and their status |
| `GET /api/submissions/pending` | maintainers | the holding area |
| `POST /api/submissions/decide` | maintainers | `{id, decision: "approve" \| "reject", note}`; approving opens a change |
| `GET /api/reviewer-keys/setup` | anyone | the reviewer servers' public encryption keys, the wording to agree to, the limits |
| `GET /api/reviewer-keys/mine` | signed in | your reviewer keys: scope, daily limit, paused, state, reviews today and in all (never the ciphertext) |
| `POST /api/reviewer-keys` | signed in | add `{id, scope: "own" \| "anyone", daily_limit, hint, consent, consent_version, ciphertexts: {server: base64}}` |
| `POST /api/reviewer-keys/update`, `/delete` | signed in | `{id, daily_limit?, paused?, retry?}`, or `{id}` to delete; only your own keys |
| `POST /api/reviewer-keys/lease` | reviewer servers | `{change, owner}`: one key for reviewing that change, as ciphertext (its owner's own first, else one open to anyone), counted against its daily limit |
| `POST /api/reviewer-keys/report` | reviewer servers | `{id, state, message, used}`: how a key did; `used: false` gives back the review it counted |
| `POST /api/account/delete` | signed in | `{confirm: <your login>}`: deletes your reviewer keys, votes, comments and submissions, takes your name off decisions you made as a maintainer, and ends all your sign-ins; what was approved stays in the repository |
| `/auth/github/start`, `/callback`, `/logout` | anyone | sign-in |

Reviewer servers prove who they are with a bearer token (and `X-Reviewer: <id>`), checked against the SHA-256 in `servers.json`; their two paths skip the sign-in and `Origin` checks. Every other `POST` must be JSON and come from the Arena's own address (`Origin` check). Each person can have at most five submissions waiting.

## Modes

| Options | Mode |
| --- | --- |
| (none) | Local trial, read-only. |
| `--dev-login NAME` | Local trial, signed in as `NAME`. Refused on anything but this machine. |
| `--public-origin URL --public-read-only` | Public, read-only: shows questions, directions and papers, takes no submissions. |
| `--public-origin URL --github-client-id-file F --github-client-secret-file F` | Public, with GitHub sign-in and submissions. |

Other options:
- **The Core:** `--core-url` (its public address, used for links), `--core-api-url` (how the Arena reaches it, if different), `--project`, `--branch`.
- **Approving:** `--gerrit-user` and `--gerrit-password-file` (the Arena's Gerrit account; without it, approving is off).
- **Maintainers:** `--maintainers login1,login2`.
- **Data:** `--data-dir`, which holds the SQLite files and the repository clone.
