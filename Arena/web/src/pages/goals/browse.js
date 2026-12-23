// The goals as the Goals page lists them, whatever stage a writer is at.
import { facets } from "../../lib/goals.js";
import { goalsWithWork, matcher } from "../workflow/board.js";

export const STAGES = ["Not started yet", "Ongoing", "Being worked on", "Under review", "Finished"];
export const NO_FILTERS = { query: "", kind: "", stage: "", tag: "", discussed: false };

function goalStage({ live, status }) {
  if (!live || status === "Finished") return status;
  return ["in_review", "approved"].includes(live.status) ? "Under review" : "Being worked on";
}

// Every goal with its summary, tags, votes and comments: the finished ones last, the most upvoted first.
export function listGoals(data) {
  const { votes, comments = {}, folders = {} } = data.votes;
  return goalsWithWork(data).map((goal) => {
    const { summary, tags } = goal.kind === "paper" ? { summary: goal.text, tags: [] } : facets(goal.text);
    const all = [...new Set([...(folders[goal.item] || []), ...tags])];
    return {
      ...goal, summary: summary.replace(/\s+/g, " "), tags: all, stage: goalStage(goal), comments: comments[goal.item] || 0,
      votes: votes[goal.item] || 0, open: !goal.live && goal.status !== "Finished", search: `${goal.search} ${all.join(" ").toLowerCase()}`,
    };
  }).sort((a, b) => (a.status === "Finished") - (b.status === "Finished") || b.votes - a.votes || b.latest - a.latest);
}

export function filterGoals(goals, { query, kind, stage, tag, discussed }) {
  const matches = matcher(query);
  return goals.filter((goal) => (!kind || goal.kind === kind) && (!stage || goal.stage === stage) && (!tag || goal.tags.includes(tag))
    && (!discussed || goal.comments > 0) && matches(goal.search));
}
