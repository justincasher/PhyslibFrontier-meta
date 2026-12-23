import { api } from "../../lib/api.js";

// Every goal and change, as the Goals and Workflow pages show them. Both load it as "workflow".
export async function loadWork() {
  const [activity, questions, directions, papers, votes] = await Promise.all(
    ["activity", "questions", "directions", "papers", "votes"].map((name) => api(`/api/${name}`)));
  return {
    activity, votes, questions: questions.questions, directions: directions.directions, papers: papers.papers,
    error: questions.error || directions.error || papers.error || activity.error,
  };
}
