import assert from "node:assert/strict";
import { test } from "node:test";
import { reviewStage, sentBackReason } from "../../lib/changes.js";
import { choose, searchWork, sortWork, writersAtWork } from "./board.js";

const NOW = Math.floor(Date.now() / 1000);
const change = (number, status, extra = {}) => ({
  number, status, subject: `Change ${number}`, task: "question", url: "u", author: "Ada", updated: NOW - number, created: NOW - 100,
  events: [{ kind: "upload", at: NOW, text: "" }], ...extra,
});
const question = (id, extra = {}) => ({ id, title: `Question ${id}`, text: `# ${id}\n\nText`, status: "ongoing", evidence: {}, ...extra });

const data = {
  votes: { votes: { "question/b": 5 }, mine: {} }, directions: [], papers: [],
  questions: [question("a"), question("b"), question("held"), question("done", { status: "finished" })],
  activity: {
    changes: [
      change(1, "working", { claim: { kind: "goal", item: "held" } }), change(2, "in_review", { question: "gone" }),
      change(3, "merged", { task: "bump" }), change(4, "merged", { task: "bump", updated: NOW - 20 * 86400 }),
      change(5, "in_review", { task: "add-question", subject: "Add question: New" }),
    ],
    submissions: [{ id: "s", kind: "paper", author: "bo", status: "pending", title: null, created_at: NOW }],
  },
};

test("every goal and change is in its stage", () => {
  const work = sortWork(data, false);
  assert.deepEqual(work.waiting.map((item) => item.key), ["question/b", "question/a", "clean-up", "attribution", "bump", "change-5", "s"]);
  assert.deepEqual([work.working, work.review, work.merged].map((column) => column.map(({ number }) => number)), [[1], [2], [3]]);
  assert.deepEqual(work.finished.map((goal) => goal.key), ["question/done"]);
  assert.equal(work.waiting.find((item) => item.key === "bump").merged.length, 2);
});

test("only maintainers get a link to where proposals are decided", () => {
  const held = (maintainer) => sortWork(data, maintainer).waiting.at(-1).href;
  assert.deepEqual([held(false), held(true)], [undefined, "#maintainer"]);
});

test("searching needs every word, in every stage", () => {
  const work = sortWork(data, false);
  assert.deepEqual(searchWork(work, "QUESTION b text").waiting.map((item) => item.key), ["question/b"]);
  const { waiting, working, review, merged } = searchWork(work, "question held ada");   // by its goal's title, and its writer
  assert.deepEqual([waiting, working, review, merged].map((list) => list.length), [0, 1, 0, 0]);
  assert.equal(searchWork(work, "").merged.length, 1);
});

test("the kind, and the order asked for", () => {
  const { waiting } = sortWork(data, false);
  assert.equal(choose(waiting, "task").length, 3);
  assert.deepEqual(choose(waiting, "task", "title").map((item) => item.key), ["attribution", "clean-up", "bump"]);
  assert.equal(choose(waiting, "", "votes")[0].key, "question/b");
});

test("who is working, in words", () => {
  const working = [change(1, "working", { question: "a" }), change(2, "working", { question: "b" }), change(3, "working", { paper: "p", author: "Bo" })];
  assert.equal(writersAtWork(working), "2 writers at work");
  assert.equal(writersAtWork([]), "No writer at work right now");
});

test("how far a review has got", () => {
  const review = (text) => change(1, "in_review", { progress: { started: NOW, text } });
  assert.deepEqual(["", "Next: the build", "Next: the code review"].map((text) => reviewStage(review(text)).words), ["In the security check", "Being built", "Being reviewed"]);
  assert.deepEqual(reviewStage(change(1, "in_review")), { words: "Waiting for the reviewer", since: NOW - 1 });
  const back = change(1, "sent_back", { status_text: "Sent back", events: [{ kind: "sent_back", detail: "Votes. Code review: 2 pages below 5. More." }] });
  assert.equal(sentBackReason(back), "Code review: 2 pages below 5.");
});
