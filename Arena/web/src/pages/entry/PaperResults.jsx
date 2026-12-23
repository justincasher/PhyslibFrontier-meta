import { plural } from "../../lib/format.js";
import { ExternalLink } from "../../ui/links.jsx";
import Panel from "./Panel.jsx";

// How a result can relate to the Lean that states it: its colour, and how it is counted.
const RELATIONS = {
  exactMatch: ["rel-exact", "exact"], closeMatch: ["rel-close", "close"], broadMatch: ["rel-broad", "more general"],
  narrowMatch: ["rel-narrow", "less general"], relatedMatch: ["rel-related", "related"], hasPart: ["rel-part", "in part"],
  isCitedBy: ["rel-related", "cited"], noMatch: ["rel-none", "not formalized"], unlinked: ["rel-unlinked", "not yet linked"],
};
const relationOf = (result) => (result.object.length ? result.relation || "linked" : "unlinked");
const capital = (word) => word[0].toUpperCase() + word.slice(1);

function summary(results) {
  if (!results.length) return "No results have been linked yet.";
  const counts = {};
  for (const relation of results.map(relationOf)) counts[relation] = (counts[relation] || 0) + 1;
  const words = Object.entries(counts).map(([relation, n]) => `${n} ${RELATIONS[relation]?.[1] || relation}`);
  return `${plural(results.length, "result")}: ${words.join(", ")}.`;
}

// The Lean a result is linked to: a declaration, or a module.
function LeanEnd({ end }) {
  const name = <code>{end.declaration || end.module || end.title || "PhyslibFrontier"}</code>;
  return (
    <div className="lean-end">
      {end.link ? <ExternalLink href={end.link}>{name}</ExternalLink> : name}
      {end.declaration && end.module && <span className="muted"> in {end.module}</span>}
      {end.junk.map((junk) => <p key={junk} className="muted small">Junk value: {junk}</p>)}
    </div>
  );
}

function Result({ result }) {
  const relation = relationOf(result);
  const subject = result.subject[0] || {};
  const heading = [subject.title || capital(result.kind || "result"), subject.page && `page ${subject.page}`].filter(Boolean).join(" · ");
  const statement = result.subject.map((end) => end.transcription).filter(Boolean).join("\n\n");
  const words = relation === "unlinked" ? "Not yet linked" : result.relation_text || "Linked";
  return (
    <li className="link">
      <div className="link-side link-paper">
        <p className="link-heading">{heading}</p>
        {statement && <pre className="link-statement">{statement}</pre>}
      </div>
      <div className="link-relation">
        <span className={`relation ${RELATIONS[relation]?.[0] || "rel-related"}`}>{words}</span>
        {result.status && <span className="status">{result.status.replaceAll("_", " ")}</span>}
      </div>
      <div className="link-side link-lean">
        {result.object.map((end, index) => (relation === "noMatch"
          // A checked absence: the object is the library that was searched, not a result in it.
          ? <p key={index} className="searched">Searched {end.declaration || end.module || "PhyslibFrontier"}; no counterpart found.</p>
          : <LeanEnd key={index} end={end} />))}
      </div>
      {result.note && <p className="link-note muted">{result.note}</p>}
    </li>
  );
}

// A paper's results: each one, and how it is linked to the library.
export default function PaperResults({ paper }) {
  return (
    <Panel title="Results" titleId="entry-results-title">
      <div className="goal-panel-body">
        <p className="muted">{summary(paper.links)}</p>
        {paper.problems.length > 0 && <p className="notice">Some link files couldn't be read: {paper.problems.join("; ")}</p>}
        <ol className="link-list">{paper.links.map((result, index) => <Result key={index} result={result} />)}</ol>
      </div>
    </Panel>
  );
}
