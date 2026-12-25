# AI code review

The code review scores a change out of 5 against the review handbooks, **one page at a time**. Each page gets its own AI reviewer, which sees only the change, its task, its instructions ([`../prompts/code-review.md`](../prompts/code-review.md)) and that one page. The change passes the code review only if **every** page scores 5. Any page below 5 gives Code-Review −1.

## The handbooks

| Handbook | Used for | Pages |
| --- | --- | --- |
| **Code** | every change that gets a code review | [Physlib's contribution handbook](https://github.com/leanprover-community/physlib/tree/master/docs/ContributionHandbook), minus the pages in `physlib_exclude` in [`reviewer.toml`](../reviewer.toml), plus the pages in [`Code/`](Code) |
| **Evidence** | the `question` task | [`Evidence/Evidence.md`](Evidence/Evidence.md): `Challenge.lean` states what the question asks, `Solution.lean` proves it, `Basic.md` claims only what is shown |
| **Direction** | the `direction` task | [`Direction/Direction.md`](Direction/Direction.md): the change does what the direction asks, consistently, without changing what any result means |
| **Paper** | the `paper` task | [`Paper/Paper.md`](Paper/Paper.md): each link names its result and claims only the relation the statements support |

Each handbook is the `.md` files in its folder, apart from `README.md`. To add a page, add a file. Which task uses which handbook is set in `reviewer.toml` (`[[code_review.handbook]]`, matched against a task's `works_on` in [`Writer/tasks.toml`](../../Writer/tasks.toml)). Changes PhyslibArena opens get no code review: the maintainer's approval is the human review.

**The Code handbook.** Physlib's pages are downloaded with a sparse checkout and refreshed daily. A page in `Code/` with the same file name as a Physlib page replaces it; any other page is added. To leave a Physlib page out, name it in `physlib_exclude`.

| Page in `Code/` | Why |
| --- | --- |
| [`CopyrightAndAuthors.md`](Code/CopyrightAndAuthors.md) | Replaces Physlib's: copyright and authors are always "Physlib Frontier Contributors" |
| [`Task.md`](Code/Task.md) | Added: the change names a task, makes real progress on it, and changes only what the task needs |
| [`Location.md`](Code/Location.md) | Added: each file goes where Physlib would put it, with `PhyslibFrontier/` in place of `Physlib/`; nothing directly in `PhyslibFrontier/` |

## Scores

Each page's reviewer answers whether the page applies to the change, a score, and a list of points:

| Score | Means |
| --- | --- |
| 5 | Follows every rule on the page that applies. The only score that lets a change merge. |
| 4 | One or two small departures, quick to fix |
| 3 | Several departures, or one that matters |
| 2 | Needs real rework to follow the page |
| 1 | Ignores the page, or what it claims is wrong |
| n/a | Nothing on the page applies to the change; counts as a 5 |

Any score below 5 must list every change the author needs to make to reach 5. A score below 5 with no points is asked again, and if it still has none, the page gets no score and a person reviews the change against it, so an author is never blocked without being told what to fix. The scale is fixed in [`app/ai.py`](../app/ai.py).

The review message lists every page's score, grouped by handbook, then the points for each page below 5. Points about a particular line are also posted as line comments.

## The code review's instructions

[`../prompts/code-review.md`](../prompts/code-review.md) is given to every page's reviewer. It only says how to judge: strictly, against the reviewer's own page, and only on what the change adds or modifies. The rules themselves belong in the handbook pages.

## The writers see the same pages

The Writer loads the handbooks with the reviewers' own code ([`app/handbooks.py`](../app/handbooks.py)) and gives its agent exactly the pages its change will be scored against. It also runs this whole review itself before uploading ([`Writer/writer/local_review.py`](../../Writer/writer/local_review.py)), with the same instructions, scoring rule (`page_result` in [`app/ai.py`](../app/ai.py)), model and effort, and uploads only when every page scores 5 and the security check passes. So a change should reach the reviewers already passing; their review stays the one that counts.

## Cost

Each page is a separate model call, so a review costs roughly one call per page. The change is sent with prompt caching: the first page's call stores it, and the other pages, which run in parallel (`max_parallel` in `reviewer.toml`), reuse it at a fraction of the price.
