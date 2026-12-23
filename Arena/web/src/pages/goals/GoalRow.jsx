import { useState } from "react";
import { plural } from "../../lib/format.js";
import { KIND_WORDS } from "../../lib/goals.js";
import { Inline } from "../../ui/Markdown.jsx";
import MathText from "../../ui/MathText.jsx";
import Discussion from "../entry/Discussion.jsx";
import { VoteControl, WorkButton, WorkCommand } from "../workflow/cells.jsx";

// A goal in the list: its votes, what it asks, and under it its discussion or the command to work on it.
export default function GoalRow({ goal, votes, onChange }) {
  const [shown, setShown] = useState(null);
  const toggle = (what) => () => setShown(shown === what ? null : what);
  return (
    <article className="goal-row">
      <VoteControl item={goal.item} title={goal.title} votes={votes} onVoted={onChange} />
      <div>
        <h2><a href={`#${goal.item}`}><MathText>{goal.title}</MathText></a></h2>
        <p className="goal-row-summary"><Inline base={`${goal.entry.url}/`} math>{goal.summary}</Inline></p>
        <p className="goal-row-facts">
          <span>{[KIND_WORDS[goal.kind], goal.stage, ...goal.tags].join(" · ")}</span>
          <button type="button" className="text-button" aria-expanded={shown === "talk"} onClick={toggle("talk")}>{goal.comments ? plural(goal.comments, "comment") : "Discuss"}</button>
          {goal.open && <WorkButton row={goal} open={shown === "work"} toggle={toggle("work")} />}
        </p>
        {shown === "talk" && <Discussion item={goal.item} onChanged={onChange} />}
        {shown === "work" && <WorkCommand command={`physlib-frontier work --${goal.kind} ${goal.entry.id}`} />}
      </div>
    </article>
  );
}
