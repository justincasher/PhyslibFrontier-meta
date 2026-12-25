# What the writer's agent is told

Every prompt the agent gets, in one place. The writer puts them together, with the task's question, direction or
paper, its scratchpad, the review handbooks and any review feedback, in `system_prompt` in
[`../writer/agent.py`](../writer/agent.py).

| File | When the agent gets it |
| --- | --- |
| [`agent.md`](agent.md) | Always, first: how its change is reviewed, how to work, and what it may and mayn't do. |
| [`reading-references.md`](reading-references.md) | Always: reading web pages for the references a goal gives. |
| [`tasks/`](tasks) | The instructions for its task, one file each, named by `prompt` in [`../tasks.toml`](../tasks.toml): [`question.md`](tasks/question.md), [`direction.md`](tasks/direction.md), [`paper.md`](tasks/paper.md), [`clean-up.md`](tasks/clean-up.md), [`bump.md`](tasks/bump.md), [`attribution.md`](tasks/attribution.md). |
| [`tasks/revise.md`](tasks/revise.md) | Added when it revises a change the reviewers sent back, or brings one up to date with `main`. |
| [`carrying-on.md`](carrying-on.md) | Added when it goes back to its own change because the writer's checks found something. |
| [`review-check.md`](review-check.md) | Not the agent's: what the model checking the agent's fixes is told, for a review after the first ([`../writer/local_review.py`](../writer/local_review.py)). |

The agent's tools, and what each one's description tells it, are in [`../writer/tools/`](../writer/tools), one file
each. The pages its change is scored against are the reviewers' handbooks
([`../../Reviewer/handbooks/`](../../Reviewer/handbooks)), and the writers' own [`../Self-Review/`](../Self-Review).
