// Sorts the goals and changes into the Workflow page's stages. Everything comes from the
// repository, Gerrit and the reviewer, never set by hand.
import { GENERAL_TASKS, LIVE, changeGoal, isHousekeeping, isReleasedClaim, sentBackReason } from "../../lib/changes.js";
import { DAY, ago, now, plural } from "../../lib/format.js";
import { KIND_WORDS, creditFacts, paperByline, parts } from "../../lib/goals.js";

const newestFirst = (a, b) => b.updated - a.updated;
const NOT_STARTED = "Not started yet";

// A goal nobody has touched, added in the last 30 days, hasn't started; the rest are ongoing.
function goalStatus({ entry, byline, started }, changes) {
  if (entry.status === "finished") return "Finished";
  const proposed = Date.parse(/\d{4}-\d{2}-\d{2}/.exec(byline)?.[0] || "") / 1000;
  const untouched = !started && changes.every(isReleasedClaim);
  return untouched && proposed > now() - 30 * DAY ? NOT_STARTED : "Ongoing";
}

// The goals as they come from the API, in one shape.
function describeGoals({ directions, questions, papers }) {
  const written = (kind, entry, started) => {
    const { body, credit } = parts(entry.text || "");
    return { kind, entry, started, text: body, byline: creditFacts(credit).join(" · ") };
  };
  return [
    ...directions.map((entry) => written("direction", entry, false)),
    ...questions.map((entry) => written("question", entry, Object.values(entry.evidence || {}).some(Boolean))),
    ...papers.map((entry) => ({ kind: "paper", entry, started: Boolean(entry.links), text: entry.abstract || "", byline: paperByline(entry) })),
  ];
}

// Every goal, each with its changes over the last 30 days: whether one is in flight, and what merged.
export function goalsWithWork(data) {
  const byGoal = Map.groupBy(data.activity.changes.filter((change) => !isHousekeeping(change)), changeGoal);
  return describeGoals(data).map((goal) => {
    const item = `${goal.kind}/${goal.entry.id}`;
    const changes = byGoal.get(item) || [];
    return {
      kind: goal.kind, entry: goal.entry, item, title: goal.entry.title,
      status: goalStatus(goal, changes),
      live: changes.find((change) => LIVE.has(change.status)),
      text: goal.text,
      merged: changes.filter((change) => change.status === "merged").sort(newestFirst),
      latest: Math.max(0, ...changes.map((change) => change.updated)),
      search: [goal.entry.title, goal.byline, goal.text, ...changes.map((change) => `${change.subject} ${change.author || ""}`)].join(" ").toLowerCase(),
    };
  });
}

// Goals being added or changed aren't writers' work: they show among the goals waiting, as proposed.
function proposals({ changes, submissions }, maintainer) {
  const adding = changes.filter((change) => LIVE.has(change.status) && isHousekeeping(change)).map((change) => ({
    merged: [], key: `change-${change.number}`, kind: change.task.replace(/^.*-/, ""), tag: change.kind,
    title: change.subject.replace(/^[A-Z][a-z]+ [a-z]+:\s*/, ""), href: change.url, external: true,
    detail: `${change.status === "sent_back"
      ? `approved, but ${sentBackReason(change).replace(/\.$/, "").toLowerCase()}; a maintainer decides what happens next`
      : "approved, being added"} · ${ago(change.updated)}`,
    search: change.subject.toLowerCase(),
  }));
  const held = submissions.filter((submission) => submission.status === "pending").map((submission) => ({
    merged: [], key: submission.id, kind: submission.kind, tag: `Proposed ${(KIND_WORDS[submission.kind] || "goal").toLowerCase()}`,
    title: submission.title || `from @${submission.author}`, href: maintainer ? "#maintainer" : undefined,
    detail: `by @${submission.author} · waiting for a maintainer · ${ago(submission.created_at)}`,
    search: `${submission.title || ""} ${submission.author}`.toLowerCase(),
  }));
  return [...adding, ...held];
}

// How far a question has got: stated in Lean (Challenge.lean), and answered (Solution.lean).
function questionProgress({ evidence = {} }) {
  if (evidence["Solution.lean"]) return "Answer proved in Lean";
  return evidence["Challenge.lean"] ? "Stated in Lean, not answered yet" : "";
}

function goalDetail(goal) {
  if (goal.status === NOT_STARTED) return NOT_STARTED;
  if (goal.kind === "question") return questionProgress(goal.entry);
  return goal.kind === "paper" && goal.entry.links ? `${plural(goal.entry.links, "result")} linked` : "";
}

const goalRow = (goal) => ({
  key: goal.item, item: goal.item, kind: goal.kind, tag: KIND_WORDS[goal.kind], title: goal.title, href: `#${goal.item}`,
  detail: goalDetail(goal), merged: goal.merged, search: goal.search,
  command: goal.status === "Finished" ? null : `physlib-frontier work --${goal.kind} ${goal.entry.id}`,
});

// Waiting for work: goals with nothing in flight, the recently active first; then the general
// tasks, the goals not started yet, and the ones only proposed.
function waitingRows(goals, votes, merged, activity, maintainer) {
  const kinds = ["direction", "question", "paper"];
  const order = (a, b) => b.latest - a.latest || (votes[b.item] || 0) - (votes[a.item] || 0) || kinds.indexOf(a.kind) - kinds.indexOf(b.kind);
  const waiting = goals.filter((goal) => goal.status !== "Finished" && !goal.live).sort(order);
  const isNew = (goal) => goal.status === NOT_STARTED;
  const tasks = GENERAL_TASKS.map((task) => ({
    key: task.task, kind: "task", tag: "General task", title: task.title, detail: task.text, search: `${task.title} ${task.text}`.toLowerCase(),
    merged: merged.filter((change) => change.task === task.task), command: `physlib-frontier work --task ${task.task}`,
  }));
  return [...waiting.filter((goal) => !isNew(goal)).map(goalRow), ...tasks, ...waiting.filter(isNew).map(goalRow), ...proposals(activity, maintainer)]
    .map((row) => ({ ...row, votes: votes[row.item] || 0 }));
}

export function sortWork(data, maintainer) {
  const goals = goalsWithWork(data);
  const work = data.activity.changes.filter((change) => !isHousekeeping(change)).sort(newestFirst);
  const merged = work.filter((change) => change.status === "merged");
  return {
    titles: Object.fromEntries(goals.map((goal) => [goal.item, goal.title])),
    waiting: waitingRows(goals, data.votes.votes, merged, data.activity, maintainer),
    working: work.filter((change) => change.status === "working" || change.status === "sent_back"),
    review: work.filter((change) => change.status === "in_review" || change.status === "approved"),
    merged: merged.filter((change) => change.updated > now() - 7 * DAY),
    lastMerged: merged[0]?.updated,
    finished: goals.filter((goal) => goal.status === "Finished").map((goal) => ({ ...goalRow(goal), votes: data.votes.votes[goal.item] || 0 })),
  };
}

// The orders to choose from. Rows come as "Most active" has them.
export const ORDERS = [
  { name: "active", label: "Most active", compare: () => 0 },
  { name: "votes", label: "Most votes", compare: (a, b) => b.votes - a.votes },
  { name: "title", label: "A to Z", compare: (a, b) => a.title.localeCompare(b.title) },
];

// Whether a text (in lower case) has every word searched for.
export function matcher(query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return (text) => words.every((word) => text.includes(word));
}

// The work that matches a search, in every stage.
export function searchWork(work, query) {
  const matches = matcher(query);
  const rows = (list) => list.filter((row) => matches(row.search));
  const changes = (list) => list.filter((change) => matches(
    [change.number, change.subject, change.author, work.titles[changeGoal(change)]].join(" ").toLowerCase()));
  return { ...work, waiting: rows(work.waiting), finished: rows(work.finished), working: changes(work.working), review: changes(work.review), merged: changes(work.merged) };
}

// The rows of one kind (or any, for ""), in the order asked for.
export function choose(rows, kind, order = "active") {
  return rows.filter((row) => !kind || row.kind === kind)
    .sort(ORDERS.find(({ name }) => name === order).compare);
}

export function writersAtWork(working) {
  const writers = new Set(working.map((change) => change.author)).size;
  return writers ? `${plural(writers, "writer")} at work` : "No writer at work right now";
}
