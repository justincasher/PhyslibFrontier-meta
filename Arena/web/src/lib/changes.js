// What a change on the Core server is for, how far it has got, and how to say so.
import { KIND_WORDS } from "./goals.js";

export const LIVE = new Set(["working", "in_review", "sent_back", "approved"]);
const REVIEWING = ["In the security check", "Being built", "Being reviewed", "Merging"];

// The symbol of each stage a change goes through, and of each kind of event in its log.
const STAGE_ICONS = { holding: "inbox", working: "pencil", in_review: "clock", sent_back: "return", approved: "check",
                      merged: "merge", abandoned: "x" };
const EVENT_ICONS = { submitted: "plus", approved: "check", upload: "upload", review: "check", sent_back: "return",
                      merged: "merge", abandoned: "x", claim: "flag", progress: "search" };
export const stageIcon = (status) => STAGE_ICONS[status] || "dot";
export const eventIcon = (event) => event.icon || EVENT_ICONS[event.kind] || "dot";

// The tasks any writer can pick up at any time, which aren't for one goal (Writer/tasks.toml).
export const GENERAL_TASKS = [
  { task: "clean-up", title: "Clean up", text: "Bring code in the library up to the standard of the Physlib handbook: simpler, shorter, clearer; and tidy questions' evidence." },
  { task: "attribution", title: "Attribution", text: "Find where work is badly attributed to the existing literature, and improve it." },
  { task: "bump", title: "Version bump", text: "Move the library to more recent versions of Physlib, Mathlib and Lean." },
];
const TASK_WORDS = { "clean-up": "Clean-up", attribution: "Attribution", bump: "Version bump" };

// The goal a change is for, as "question/<id>", "direction/<id>" or "paper/<id>". (Claims from
// before questions were renamed call a question a "goal".)
export function changeGoal(change) {
  for (const kind of ["question", "direction", "paper"]) if (change[kind]) return `${kind}/${change[kind]}`;
  if (!change.claim?.item) return null;
  return `${change.claim.kind === "goal" ? "question" : change.claim.kind}/${change.claim.item}`;
}

// A change the Arena itself made: adding, editing, moving or removing a goal a maintainer decided on.
export function isHousekeeping(change) {
  return /^(add|edit|remove)-|-to-/.test(change.task || "");
}

// A claim let go before anything was uploaded: it holds no work.
export function isReleasedClaim(change) {
  return change.status === "abandoned" && !change.events.some((event) => event.kind === "upload");
}

// What a change is for, in a word or two: the kind of goal, the task, or the Arena's own change.
export function kindLabel(change) {
  if (isHousekeeping(change)) return change.kind;
  const kind = (changeGoal(change) || "").split("/")[0];
  return KIND_WORDS[kind] || TASK_WORDS[change.task] || change.kind || "Change";
}

// Which of REVIEWING a change has reached (0 to 3). Under review, that is from the reviewer's latest
// note, which names what comes next.
function changeStep(change) {
  if (change.status === "approved" || change.status === "merged") return 3;
  if (change.status !== "in_review" || !change.progress) return 0;
  const note = change.progress.text || "";
  if (/Next: the code review/.test(note)) return 2;
  return /Next: (downloading the dependencies|the build)/.test(note) ? 1 : 0;
}

// Why a change was sent back, in one sentence from the reviewer's verdict.
export function sentBackReason(change) {
  const verdict = change.events.findLast((event) => event.kind === "sent_back");
  const reason = /Security check: (?:blocked|failed)[^.]*\.|`[^`]+` failed[^.]*\.|CI: failed[^.]*\.|Code review: [^.]*\./
    .exec(verdict?.detail || "");
  return reason ? reason[0] : change.status_text;
}

// What is happening to a change under review, and since when.
export function reviewStage(change) {
  if (change.status !== "approved" && !change.progress) return { words: "Waiting for the reviewer", since: change.updated };
  return { words: REVIEWING[changeStep(change)], since: change.status === "approved" ? change.updated : change.progress.started };
}
