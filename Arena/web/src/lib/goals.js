// The goals (questions, directions and papers) and the text the repository keeps for them.
import { authorList } from "./format.js";

export const KIND_WORDS = { direction: "Direction", question: "Question", paper: "Paper" };
export const kindName = (submission) => KIND_WORDS[submission.kind] || submission.kind;

// The Physlib folders a goal can be filed under.
export const FOLDERS = [
  "classical mechanics", "electromagnetism", "relativity", "quantum mechanics", "quantum field theory",
  "particle physics", "statistical mechanics", "thermodynamics", "condensed matter", "quantum information",
  "cosmology", "classical field theory",
];

// The repository's files start with "# Title" and end with a credit line after "---". Split
// them into the description and the credit, with the credit's Markdown links reduced to their
// text. Only who proposed it, and when, is shown: not which maintainer approved it.
export function parts(text) {
  const withoutTitle = text.replace(/^# .*\n+/, "");
  const cut = withoutTitle.lastIndexOf("\n---\n");
  if (cut < 0) return { body: withoutTitle.trim(), credit: "" };
  const credit = withoutTitle.slice(cut + 5).trim().replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\s*Approved by @[\w-]+\.?/g, "").trim();
  return { body: withoutTitle.slice(0, cut).trim(), credit };
}

// "Proposed by @name on PhyslibArena, 2026-12-12." as the two short facts a row has room for.
export function creditFacts(credit) {
  const who = /@[\w-]+/.exec(credit || "");
  const when = /\d{4}-\d{2}-\d{2}/.exec(credit || "");
  return [who && `proposed by ${who[0]}`, when && when[0]].filter(Boolean);
}

// The subfields, Physlib folders and reference a proposer chose are lines of the text
// ("Subfield: hep-th, gr-qc"); they are shown apart from it.
export function facets(body) {
  const tags = [];
  let reference = null;
  const kept = (body || "").split("\n").filter((line) => {
    const link = /^Reference:\s*(https:\/\/\S+)$/.exec(line.trim());
    if (link) {
      reference = link[1];
      return false;
    }
    const match = /^(Subfield|Physlib folder):\s*(.+)$/.exec(line.trim());
    if (match) tags.push(...match[2].split(",").map((tag) => tag.trim()).filter(Boolean));
    return !match;
  });
  return { summary: kept.join("\n").trim(), tags, reference };
}

export function paperByline(paper) {
  return [authorList(paper.authors), paper.year, `arXiv:${paper.arxiv}${paper.version || ""}`].filter(Boolean).join(" · ");
}
