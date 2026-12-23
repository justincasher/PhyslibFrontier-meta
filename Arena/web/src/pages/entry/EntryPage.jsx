import { api } from "../../lib/api.js";
import { facets, paperByline, parts } from "../../lib/goals.js";
import { useLoad } from "../../lib/useLoad.js";
import { ExternalLink } from "../../ui/links.jsx";
import Markdown from "../../ui/Markdown.jsx";
import MathText from "../../ui/MathText.jsx";
import Discussion from "./Discussion.jsx";
import EntryHead from "./EntryHead.jsx";
import Evidence, { EvidenceSteps } from "./Evidence.jsx";
import { ENTRY_KINDS } from "./kinds.js";
import Panel from "./Panel.jsx";
import PaperResults from "./PaperResults.jsx";
import RecentWork from "./RecentWork.jsx";

// What a goal says of itself: a paper's abstract and authors, or the text its proposer wrote.
function describe(kind, entry) {
  if (kind === "paper") return { summary: entry.abstract || "", tags: [], reference: null, credit: paperByline(entry) };
  const { body, credit } = parts(entry.text);
  return { ...facets(body), credit };
}

function Description({ kind, entry, summary, reference }) {
  return (
    <Panel title={ENTRY_KINDS[kind].description} titleId="goal-question-title" hideKey="goal-description-content">
      <div className="goal-panel-body">
        <div className="md goal-question">
          {kind === "paper" ? <p><MathText>{summary}</MathText></p> : <Markdown base={`${entry.url}/`} math>{summary}</Markdown>}
        </div>
        {reference && <p className="goal-reference">Reference: <ExternalLink href={reference}>{reference}</ExternalLink></p>}
      </div>
    </Panel>
  );
}

function Scratchpad({ entry }) {
  return (
    <details className="goal-panel goal-scratchpad">
      <summary><span>Scratchpad</span><span className="muted small">the writers' notes for each other</span></summary>
      <div className="goal-panel-body">
        <p className="muted small">What writer agents have done, what they tried, and what to try next. It isn't evidence.</p>
        <div className="md"><Markdown base={`${entry.url}/`} math>{entry.scratchpad}</Markdown></div>
      </div>
    </details>
  );
}

function Entry({ kind, entry }) {
  const { summary, reference, tags, credit } = describe(kind, entry);
  return (
    <>
      <EntryHead kind={kind} entry={entry} credit={credit} tags={tags} />
      <div className="goal-layout">
        <div className="goal-main">
          {summary && <Description kind={kind} entry={entry} summary={summary} reference={reference} />}
          {kind === "question" && <Evidence question={entry} />}
          {kind === "paper" && <PaperResults paper={entry} />}
          <Discussion item={`${kind}/${entry.id}`} />
          {entry.scratchpad && <Scratchpad entry={entry} />}
        </div>
        <aside className="goal-aside">
          {kind === "question" && <EvidenceSteps files={entry.files} />}
          <RecentWork kind={kind} id={entry.id} />
        </aside>
      </div>
    </>
  );
}

// One page for a goal: a question, a direction or a paper (#question/…, #direction/…, #paper/…).
export default function EntryPage({ route }) {
  const kind = route.view;
  const id = route.argument;
  const { data: entry, failed } = useLoad(`${kind}/${id}`, () => api(`/api/${ENTRY_KINDS[kind].api}/${encodeURIComponent(id)}`));
  return (
    <section data-view="entry" aria-labelledby="goal-title">
      <p className="goal-back"><a className="text-button" href={`#${route.origin}`}>{route.origin === "goals" ? "← All goals" : "← Workflow"}</a></p>
      {entry ? <Entry key={`${kind}/${id}`} kind={kind} entry={entry} /> : (
        <p className="muted" role="status">{failed ? "This goal couldn't be loaded. Try opening it again." : "Loading…"}</p>)}
    </section>
  );
}
