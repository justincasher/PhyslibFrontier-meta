// What each kind of goal's page says and has.
export const ENTRY_KINDS = {
  question: {
    tag: "Question", api: "questions", description: "Description", moderate: "Edit, move or remove",
    work: "Put your writer on this question. Run this where the writer is installed: it makes one step of progress on this question, checks it and uploads it.",
  },
  direction: {
    tag: "Direction", api: "directions", description: "Description", moderate: "Edit, move or remove",
    work: "Put your writer on this direction. Run this where the writer is installed: it brings one part of the library in line with this direction, checks it and uploads it. Every writer also reads it, whatever it works on.",
  },
  paper: {
    tag: "Paper", api: "papers", description: "Abstract", moderate: "Remove this paper",
    work: "Put your writer on this paper. Run this where the writer is installed: it links some of the paper's results to the library, checks it and uploads it.",
  },
};

// A question's evidence, in the order it is made.
export const EVIDENCE = [
  { name: "Basic.md", step: "Evidence written", missing: "No evidence is written yet." },
  { name: "Challenge.lean", step: "Stated in Lean", missing: "The question isn't stated in Lean yet." },
  { name: "Solution.lean", step: "Proved in Lean", missing: "The challenge isn't proved yet." },
];

// How far a question has got: the words, and the name of their colour.
export function questionProgress(files) {
  if (files["Solution.lean"]) return ["Solved", "solved"];
  if (files["Challenge.lean"]) return ["Challenge stated", "stated"];
  if (files["Basic.md"]) return ["Evidence written", "evidence"];
  return ["Not started", "open"];
}
