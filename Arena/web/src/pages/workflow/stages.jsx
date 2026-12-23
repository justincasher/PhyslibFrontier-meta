// The Workflow page's four stages: what each one's table shows.
import { changeGoal, kindLabel, reviewStage, sentBackReason } from "../../lib/changes.js";
import { duration } from "../../lib/format.js";
import { useSticky } from "../../lib/useSticky.js";
import Icon from "../../ui/Icon.jsx";
import Picker from "../../ui/Picker.jsx";
import When from "../../ui/When.jsx";
import { ORDERS, choose } from "./board.js";
import { ChangeLink, ChangeLog, Title, VoteControl, WorkButton, WorkCommand } from "./cells.jsx";
import StageTable from "./StageTable.jsx";

const KINDS = [
  ["", "All", ""],
  ["direction", "Directions", "Established physics that we think will be generally useful."],
  ["question", "Questions", "What physicists want to know the answer to, open or established, with evidence for the answer in Lean."],
  ["paper", "Papers", "Research papers: get their results into the library, and establish that they are correct."],
  ["task", "General tasks", "Keep the whole library in good shape: clean-ups, attribution, and newer versions of Physlib, Mathlib and Lean."],
  ["finished", "Finished", "A change marking the goal finished passed review, so writers no longer work on it."],
];
const byNumber = (change) => change.number;

const waitingColumns = (votes, onVoted) => [
  { head: "Goal", name: "main", cell: (row) => <Title href={row.href} external={row.external} title={row.title}>{row.detail}</Title> },
  { head: "Type", name: "type", cell: (row) => row.tag },
  { head: "Merged in 30 days", name: "merged", cell: ({ merged }) => (merged.length
    ? <>{merged.length}<span className="phone-only"> merged</span> · <When at={merged[0].updated} /></> : <span className="cell-none">None</span>) },
  { head: "Votes", name: "votes", cell: (row) => row.item && <VoteControl item={row.item} title={row.title} votes={votes} onVoted={onVoted} /> },
  { head: "Work on this", name: "action", hidden: true, cell: (row, state) => row.command && <WorkButton row={row} {...state} /> },
];

// Goals and tasks waiting for work, narrowed by kind and by a search. Finished goals are here too, on asking.
export function Waiting({ work, votes, onVoted }) {
  const [kind, setKind] = useSticky("waiting.kind", "");
  const [query, setQuery] = useSticky("waiting.query", "");
  const [order, setOrder] = useSticky("waiting.order", "active");
  const id = `waiting|${kind}|${query}|${order}`;
  const tools = (
    <>
      <div className="work-filter" role="group" aria-label="Show only">
        {KINDS.map(([value, label]) => <button key={value} type="button" className="filter-chip" aria-pressed={kind === value} onClick={() => setKind(value)}>{label}</button>)}
      </div>
      <form className="progress-search" role="search" aria-label="Search the goals and tasks waiting for work" onSubmit={(event) => event.preventDefault()}>
        <Icon name="search" />
        <input type="search" maxLength={200} placeholder="Search" aria-label="Search goals and tasks" value={query} onChange={(event) => setQuery(event.target.value)} />
      </form>
      <Picker label="Order" options={ORDERS} value={order} onChange={setOrder} />
    </>
  );
  return (
    <StageTable id={`waiting|${kind}|${query}|${order}`} label="Waiting for work" columns={waitingColumns(votes, onVoted)} rowKey={(row) => row.key}
      rows={work && choose(kind === "finished" ? work.finished : work.waiting, kind === "finished" ? "" : kind, query, order)}
      details={(row) => <WorkCommand command={row.command} />} tools={tools} note={KINDS.find(([value]) => value === kind)[2]}
      empty={kind === "finished" && !work?.finished.length ? "No goal is finished yet." : "Nothing here matches."} />
  );
}

// The goal a change is for, with the change under it; or the change alone, when its goal isn't listed.
function changeColumns(titles, about) {
  const main = (change) => {
    const goal = changeGoal(change);
    if (!titles[goal]) return <><ChangeLink change={change} className="stage-title" /><span className="stage-detail">{about(change)}</span></>;
    return <Title href={`#${goal}`} title={titles[goal]}>{about(change, true)}</Title>;
  };
  return [
    { head: "Goal", name: "main", cell: main },
    { head: "Type", name: "type", cell: kindLabel },
    { head: "Writer", name: "writer", cell: (change) => change.author || "A writer" },
  ];
}

const Status = ({ children }) => <span className="stage-status">{children}</span>;

export function Working({ work }) {
  const revising = (change) => change.status === "sent_back";
  const columns = [
    ...changeColumns(work?.titles, (change) => revising(change) && sentBackReason(change)),
    { head: "Now", name: "now", cell: (change) => <Status>{revising(change) ? "Revising after review" : "Writing"}</Status> },
    { head: "For", name: "time", cell: (change) => duration(revising(change) ? change.updated : change.created) },
  ];
  return (
    <StageTable id="working" label="Being worked on" columns={columns} rows={work?.working} rowKey={byNumber}
      tools={<p className="stage-about">Changes that writers are writing, or revising after review.</p>}
      empty="No writer is working right now. When one starts on a goal, it shows here." />
  );
}

export function Reviewing({ work }) {
  const columns = [
    ...changeColumns(work?.titles, (change, titled) => titled && <ChangeLink change={change} />),
    { head: "Now", name: "now", cell: (change) => <Status>{reviewStage(change).words}</Status> },
    { head: "For", name: "time", cell: (change) => duration(reviewStage(change).since) },
  ];
  const about = (
    <p className="stage-about">
      A security check, a build and an AI review, before it merges. <a href="#reviewing">How changes are reviewed</a>
      {" "}· <a href="#mine/reviewer-keys">Help review with your API key</a>
    </p>
  );
  return (
    <StageTable id="review" label="Under review" columns={columns} rows={work?.review} rowKey={byNumber} tools={about} empty="Nothing is being reviewed right now." />
  );
}

export function Merged({ work }) {
  const goalOf = (change) => {
    const goal = changeGoal(change);
    return work.titles[goal] ? <a href={`#${goal}`} title={work.titles[goal]}>{work.titles[goal]}</a> : kindLabel(change);
  };
  const columns = [
    { head: "Change", name: "main", cell: (change) => <ChangeLink change={change} className="stage-title" /> },
    { head: "Goal", name: "goal", cell: goalOf },
    { head: "Writer", name: "writer", cell: (change) => change.author || "someone" },
    { head: "Merged", name: "time", cell: (change) => <When at={change.updated} /> },
    { head: "Its log", name: "action", hidden: true, cell: (change, { open, toggle }) => (
      <button type="button" className="text-button work-on-button" aria-expanded={open} aria-label={`Log of change ${change.number}`} onClick={toggle}>Log</button>) },
  ];
  return (
    <StageTable id="merged" label="Merged this week" columns={columns} rows={work?.merged} rowKey={byNumber}
      tools={<p className="stage-about">What went into the library in the last 7 days, newest first.</p>}
      details={(change) => <ChangeLog change={change} />} empty="Nothing merged in the last 7 days." />
  );
}
