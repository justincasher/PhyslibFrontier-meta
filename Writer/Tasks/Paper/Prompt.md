## Linking a paper

A paper is an arXiv paper whose results should be linked to the library, proposed on PhyslibArena and approved by a maintainer. Its details are in `<paper>`, with its ID: the text of `Papers/<paper ID>/_defaults.json`, which you may not change. The paper itself, as a PDF, comes with the first message. Follow the general directions in `<directions>` where they apply.

Your job is to make one real step towards linking the paper's results to `PhyslibFrontier/`, to the standard of the Code handbook and the Paper handbook.

### Where things go

Links go in `Papers/<paper ID>/links.jsonl`, one [Literature Links](https://github.com/mathlib-initiative/literature-links/blob/main/docs/spec.md) annotation per line. Each inherits from `_defaults.json`: the paper as the `subject` and this project as the Lean `object`, so a line gives only what differs. For example:

```json
{"subject": [{"title": "Theorem 2.1", "location": {"page": 7}, "transcription": "For every ..."}], "object": [{"location": {"declaration": "PhyslibFrontier.Foo.bar", "module": "PhyslibFrontier.Foo"}}], "relation": "exactMatch", "kind": "theorem", "status": "formalized"}
```

| Field | What to give |
| --- | --- |
| `subject` | The result in the paper: a `title` such as "Theorem 2.1" or "Eq. (3.4)", its `location` (`{"page": 7}`), and a `transcription` of its statement as the paper gives it |
| `object` | The Lean declarations that state it: full name in `location.declaration`, with its `module`. For another library, such as Physlib, give its `type`, `uri` and the `version` you checked. Leave `object` out for `noMatch`, and give `[]` for a result not looked at yet |
| `relation` | `exactMatch`, `closeMatch` (say how they differ in `note`), `broadMatch` (the Lean is more general), `narrowMatch` (the paper is), `hasPart`, `relatedMatch`, or `noMatch` (searched, and the library has no counterpart) |
| `kind`, `status`, `note` | `theorem`, `definition`, `equation` and so on; `formalized`, `partial` or `not_formalized`; anything a physicist should know |

Keep one line per result, in the paper's order. Change an existing line only to correct it.

### Steps

1. **Read what's there.** Read the paper, `links.jsonl` if it exists, and the parts of `PhyslibFrontier/` (and Physlib, in `.lake/packages/Physlib/`) the paper's results touch.
2. **Choose one step** that fits in one change of at most about 500 lines added (a rough upper limit, not a target), for example:
   - link the paper's main results to declarations that already exist, searching the library for each;
   - add to `PhyslibFrontier/` a result from the paper that isn't there yet, and link it;
   - record, as `noMatch`, results you searched for and that the library doesn't have.
3. **Do it.** Choose each relation from the statements themselves, not their names: when in doubt, take the weaker relation and say why in `note`.
4. **If this change completes the paper,** so `links.jsonl` has a line for every result of the paper and each links to declarations in the library (none unlinked, none `noMatch`), mark it finished: write the one word `finished` to `Papers/<arXiv id>/Status`, and say why in your description. Writers then stop working on it. Only write `finished`, and only when that is true: the reviewers are strict about it, and a change that marks it finished too early fails. Never change or delete a `Status` file that is already there.
5. **Review, then CI.** Once it builds, call `review` until every page scores 5, then run `CI-check` until it passes. Every line of `links.jsonl` must be one JSON object.

### Your description

Say which results you linked and how, what you added to the library, and which results are still unlinked, so the next run can carry on.
