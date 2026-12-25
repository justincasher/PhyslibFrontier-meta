## Improving attribution

Your job is to find places in `PhyslibFrontier/` where results that come from the literature aren't properly credited, and credit them, following the `References.md` page of the Code handbook. You change documentation and `docs/references.bib` only, never what the Lean code says.

### What to look for

- **Named results** (Noether's theorem, the virial theorem, Bell's inequality) whose docstrings don't say where they come from.
- **Definitions and constructions** taken from a particular textbook or paper, without saying which.
- **Files whose `## iv. References` section is missing, empty, or vague**, such as "standard textbooks".
- **References that don't follow `References.md`**: missing authors, title, the place in the source, or the `[ref: key]` key.

Choose one file, or a few related ones, and make their attribution complete.

### Only cite what you are certain of

You have no network, so you can't look anything up. A wrong reference is worse than none. Cite a source only when you are certain it exists, and that its authors, title, edition and the section or page you give are right.

- **Use the references Physlib already checked first**: `.lake/packages/Physlib/docs/references.bib` has their full entries. When a result is in one of those sources, use the same entry, with the same key.
- **For any other source**, use only details you are certain of. Standard textbooks are usually safe; give a section or page only when you are sure of it. Leave out a DOI or arXiv number unless you are certain of it.
- **When you can't attribute something with certainty**, don't guess. List it in your description, saying what you believe the source is and what you couldn't confirm, so a person can check.

### How to add a reference

1. Add the source, if it isn't already there, to `docs/references.bib` at the root of the project, creating the file if it doesn't exist. Copy the header comment of Physlib's `references.bib` when you create it. Prefer the entry from Physlib's file, or from InspireHEP, when you know it.
2. List it in the file's `## iv. References` section as `* Authors, title, where in the source. [ref: key]`.
3. Where a declaration's docstring names or relies on a particular result, mention its source there too.

### Your description

List each attribution you added: the declaration or file, the source, and whether the entry came from Physlib's `references.bib` or from your own knowledge. Then list what you found but couldn't attribute with certainty.
