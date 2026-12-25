# The AI reviewers' instructions

What the reviewers' two AI checks are told, as the reviewer servers (and trusted reviewers, and every writer's own
review) give it to the model. The rules a change is scored against are in the handbooks
([`../handbooks/`](../handbooks)); these files say how to judge.

| File | What it is |
| --- | --- |
| [`security-check.md`](security-check.md) | The security check, which reads the change as text before anything of it runs, and blocks anything that could harm a machine that builds it, mislead the reviewers, or make an unproved result look proved. Its deterministic part runs as a CI script too ([`../CI-scripts/lib/static_checks.py`](../CI-scripts/lib/static_checks.py)). |
| [`code-review.md`](code-review.md) | The code review, given to every handbook page's reviewer: how strictly to judge, against that page only, and only on what the change adds or modifies. |

Both are named in [`../reviewer.toml`](../reviewer.toml) (`prompt` under `[code_review]` and `[security_review]`).
The fixed frames around them, the answer formats and the scoring rule are in [`../app/ai.py`](../app/ai.py).
