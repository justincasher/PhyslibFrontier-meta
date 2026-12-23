import { useMemo } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { useLoad } from "../../lib/useLoad.js";
import { useSticky } from "../../lib/useSticky.js";
import When from "../../ui/When.jsx";
import { sortWork, writersAtWork } from "./board.js";
import { Merged, Reviewing, Waiting, Working } from "./stages.jsx";

const REFRESH = 30_000;
const STAGES = [["waiting", "Waiting for work", Waiting], ["working", "Being worked on", Working],
                ["review", "Under review", Reviewing], ["merged", "Merged this week", Merged]];

async function loadWork() {
  const [activity, questions, directions, papers, votes] = await Promise.all(
    ["activity", "questions", "directions", "papers", "votes"].map((name) => api(`/api/${name}`)));
  return {
    activity, votes, questions: questions.questions, directions: directions.directions, papers: papers.papers,
    error: questions.error || directions.error || papers.error || activity.error,
  };
}

// The title with what to do here beside it, and how things stand in one line.
function Heading({ work, maintainer }) {
  return (
    <header className="workflow-head">
      <h1 id="progress-title" className="page-title-editorial">Workflow</h1>
      <p className="workflow-status" role="status">
        {work && <>{writersAtWork(work.working)}{work.lastMerged && <> · last merged <When at={work.lastMerged} /></>}</>}
      </p>
      <p className="workflow-actions">
        <a className="button primary" href="#submit">Propose a goal</a>
        <a className="button button--secondary" href="#writer">Run a writer</a>
        {maintainer && <a className="button button--secondary" href="#review">Approve proposals</a>}
      </p>
    </header>
  );
}

// Every goal and change, by stage: how many are in each, and a table of the chosen one. It updates while it is open.
export default function WorkflowPage() {
  const { state } = useArena();
  const maintainer = Boolean(state.user?.maintainer);
  const { data, reload } = useLoad("workflow", loadWork, { every: REFRESH });
  const work = useMemo(() => data && sortWork(data, maintainer), [data, maintainer]);
  const [chosen, setChosen] = useSticky("workflow.stage", "waiting");
  const Stage = STAGES.find(([name]) => name === chosen)[2];
  return (
    <section data-view="workflow" className="progress" aria-labelledby="progress-title">
      <Heading work={work} maintainer={maintainer} />
      {data?.error && <p className="notice">{data.error}</p>}
      <div className="stages" role="group" aria-label="Stage">
        {STAGES.map(([name, label]) => (
          <button key={name} type="button" className={`stage-${name}`} aria-pressed={chosen === name} onClick={() => setChosen(name)}>
            <span className="stage-count">{work ? work[name].length : "–"}</span> <span>{label}</span>
          </button>
        ))}
      </div>
      <div className={`stage stage-${chosen}`}><Stage work={work} votes={data?.votes} onVoted={reload} /></div>
    </section>
  );
}
