import { useMemo, useRef } from "react";
import { plural } from "../../lib/format.js";
import { useLoad } from "../../lib/useLoad.js";
import { useSticky } from "../../lib/useSticky.js";
import Pages from "../../ui/Pages.jsx";
import Picker from "../../ui/Picker.jsx";
import SearchBox from "../../ui/SearchBox.jsx";
import { loadWork } from "../workflow/loadWork.js";
import { NO_FILTERS, STAGES, filterGoals, listGoals } from "./browse.js";
import GoalRow from "./GoalRow.jsx";

const ROWS = 10;
const KINDS = [{ name: "", label: "All types" }, { name: "question", label: "Questions" }, { name: "direction", label: "Directions" }, { name: "paper", label: "Papers" }];
const STATUSES = [{ name: "", label: "All statuses" }, ...STAGES.map((stage) => ({ name: stage, label: stage }))];

function Filters({ goals, filters, onChange }) {
  const tags = [...new Set(goals.flatMap((goal) => goal.tags))].sort();
  const fields = [{ name: "", label: "All fields" }, ...tags.map((tag) => ({ name: tag, label: tag }))];
  const set = (name) => (value) => onChange({ ...filters, [name]: value });
  const filtered = Object.keys(NO_FILTERS).some((name) => filters[name] !== NO_FILTERS[name]);
  return (
    <div className="goals-filters">
      <SearchBox label="Search goals" value={filters.query} onChange={set("query")} />
      <Picker label="Goal type" options={KINDS} value={filters.kind} onChange={set("kind")} />
      <Picker label="Status" options={STATUSES} value={filters.stage} onChange={set("stage")} />
      {tags.length > 0 && <Picker label="Field or Physlib folder" options={fields} value={tags.includes(filters.tag) ? filters.tag : ""} onChange={set("tag")} />}
      <label><input type="checkbox" checked={filters.discussed} onChange={(event) => set("discussed")(event.target.checked)} /> With comments</label>
      {filtered && <button type="button" className="text-button" onClick={() => onChange(NO_FILTERS)}>Clear filters</button>}
    </div>
  );
}

// The goals writers and the reviewer have now, beside the list.
function Activity({ goals }) {
  return (
    <aside className="goals-activity" aria-labelledby="activity-title">
      <h2 id="activity-title">Being worked on now</h2>
      {["Being worked on", "Under review"].map((stage) => {
        const active = goals.filter((goal) => goal.stage === stage);
        return (
          <div key={stage}>
            <h3>{stage} <span>{active.length}</span></h3>
            <ul>{active.map((goal) => <li key={goal.item}><a href={`#${goal.item}`}>{goal.title}</a></li>)}</ul>
          </div>
        );
      })}
      <p><a href="#workflow">See the whole workflow</a></p>
    </aside>
  );
}

// Every goal, to browse by its physics, whichever stage a writer is at. It can suggest one to work on.
export default function GoalsPage() {
  const { data, reload } = useLoad("workflow", loadWork);
  const goals = useMemo(() => (data ? listGoals(data) : []), [data]);
  const [filters, setFilters] = useSticky("goals.filters", NO_FILTERS);
  const [asked, setPage] = useSticky(`goals.page.${JSON.stringify(filters)}`, 1);
  const list = useRef(null);
  const found = filterGoals(goals, filters);
  const count = Math.ceil(found.length / ROWS);
  const page = Math.max(1, Math.min(asked, count));
  const open = found.filter((goal) => goal.open);
  const turnTo = (to) => {
    setPage(to);
    list.current.scrollIntoView({ block: "start" });
  };
  // Only a suggestion: a writer claims a goal by starting on it.
  const pick = () => {
    const goal = open[Math.floor(Math.random() * open.length)];
    window.location.hash = goal.item;
  };
  return (
    <section data-view="goals" aria-labelledby="goals-title">
      <header className="workflow-head goals-head">
        <h1 id="goals-title" className="page-title-editorial">Goals</h1>
        <p className="workflow-actions">
          <a className="button primary" href="#submit">Suggest a goal</a>
          <button type="button" className="button button--secondary" disabled={!open.length} onClick={pick}>Pick one for me</button>
        </p>
      </header>
      {data?.error && <p className="notice">{data.error}</p>}
      <div className="goals-layout">
        <div className="goals-list" ref={list}>
          <Filters goals={goals} filters={filters} onChange={setFilters} />
          <p className="goals-count" role="status">{!data ? "Loading goals…" : found.length ? plural(found.length, "goal") : "No matching goals"}</p>
          {found.slice((page - 1) * ROWS, page * ROWS).map((goal) => <GoalRow key={goal.item} goal={goal} votes={data.votes} onChange={reload} />)}
          <Pages label="Goals: pages" page={page} count={count} onChange={turnTo} />
        </div>
        {data && <Activity goals={goals} />}
      </div>
    </section>
  );
}
