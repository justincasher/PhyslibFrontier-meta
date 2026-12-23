import assert from "node:assert/strict";
import { test } from "node:test";
import { NO_FILTERS, filterGoals, listGoals } from "./browse.js";

const now = Math.floor(Date.now() / 1000);
const question = (id, text = "Text", extra = {}) => ({ id, title: `Question ${id}`, text: `# ${id}\n\n${text}`, status: "ongoing", evidence: {}, ...extra });
const change = (id, status) => ({ number: 1, status, subject: "A change", task: "question", question: id, updated: now, events: [{ kind: "upload" }] });
const goals = listGoals({
  votes: { votes: { "question/b": 3, "question/done": 9 }, comments: { "question/a": 2 }, folders: { "question/b": ["relativity"] } },
  directions: [], papers: [],
  questions: [question("a", "Ice\n\nSubfield: hep-th"), question("b"), question("c"), question("d"), question("done", "", { status: "finished" })],
  activity: { changes: [change("c", "working"), change("d", "in_review")], submissions: [] },
});
const ids = (filters) => filterGoals(goals, { ...NO_FILTERS, ...filters }).map(({ entry }) => entry.id);

test("goals: the most upvoted first, the finished ones last, each with its stage", () => {
  assert.equal(goals[0].entry.id, "b");
  assert.equal(goals.at(-1).entry.id, "done");
  assert.deepEqual(goals.filter(({ open }) => open).map(({ entry }) => entry.id).sort(), ["a", "b"]);
  assert.deepEqual([ids({ stage: "Being worked on" }), ids({ stage: "Under review" }), ids({ stage: "Finished" })], [["c"], ["d"], ["done"]]);
});

test("goals are found by field or folder, comments, and every word", () => {
  assert.deepEqual([ids({ tag: "relativity" }), ids({ tag: "hep-th" }), ids({ discussed: true })], [["b"], ["a"], ["a"]]);
  assert.deepEqual([ids({ query: "ice question" }), ids({ query: "ice relativity" }), ids({ kind: "paper" })], [["a"], [], []]);
});
