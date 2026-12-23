import { useEffect, useMemo, useState } from "react";
import { arrive, goTo } from "../../lib/anchors.js";
import { api } from "../../lib/api.js";
import { useLoad } from "../../lib/useLoad.js";
import { metaFolder } from "../../site/links.js";
import Icon from "../../ui/Icon.jsx";
import { ExternalLink, PlaceLink } from "../../ui/links.jsx";
import Reference from "./Reference.jsx";
import Rule from "./Rule.jsx";
import { countScenarios, searchStages, stagesWithRules } from "./rules.js";

const FLOW = ["waiting", "working", "review", "merged"];   // the main flow, shown with arrows
// Where a change goes from a stage that isn't the next step of the main flow.
const STAGE_NOTE = { sentback: "Then back to being worked on", around: "At every stage" };

function Stages({ stages }) {
  const flowsOn = (index) => {
    const next = FLOW[FLOW.indexOf(stages[index].key) + 1];
    return FLOW.includes(stages[index].key) && next && stages[index + 1]?.key === next;
  };
  return (
    <nav className="behaviour-stages" aria-label="Stages of a change">
      {stages.map(({ key, name, rules }, index) => (
        <PlaceLink key={key} href="#behaviour" place={`stage-${key}`} className={`behaviour-stage stage-${key}${flowsOn(index) ? " flows-on" : ""}`}>
          <span className="behaviour-stage-number">{index + 1}</span>
          <span className="behaviour-stage-name">{name}</span>
          <span className="behaviour-stage-count">{countScenarios(rules)} situations</span>
          {STAGE_NOTE[key] && <span className="behaviour-stage-note">{STAGE_NOTE[key]}</span>}
        </PlaceLink>
      ))}
    </nav>
  );
}

function Search({ query, onQuery, count, allOpen, onToggleAll }) {
  return (
    <div className="behaviour-search">
      <label className="behaviour-search-box">
        <Icon name="search" /><span className="sr-only">Search situations</span>
        <input type="search" id="behaviour-search" placeholder="Search situations, for example claim, revision or Status" autoComplete="off"
          value={query} onChange={(event) => onQuery(event.target.value)} />
      </label>
      <p className="muted small" aria-live="polite">{count}</p>
      <button type="button" className="text-button" onClick={onToggleAll}>{allOpen ? "Close all" : "Open all"}</button>
    </div>
  );
}

function Behaviour({ data }) {
  const stages = useMemo(() => stagesWithRules(data), [data]);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(() => new Set());
  const found = useMemo(() => searchStages(stages, query), [stages, query]);
  const shown = found.flatMap((stage) => stage.rules);
  const allOpen = shown.every((rule) => open.has(rule.id));
  const total = countScenarios(stages.flatMap((stage) => stage.rules));

  const setAll = (rules, on) => setOpen((now) => {
    const next = new Set(now);
    for (const { id } of rules) (on ? next.add(id) : next.delete(id));
    return next;
  });
  // A search opens what it finds.
  const search = (text) => {
    setQuery(text);
    if (text.trim()) setAll(searchStages(stages, text).flatMap((stage) => stage.rules), true);
  };
  return (
    <>
      <Stages stages={stages} />
      <Search query={query} onQuery={search} allOpen={allOpen} onToggleAll={() => setAll(shown, !allOpen)}
        count={query.trim() ? `${countScenarios(shown)} of ${total} situations match` : `${total} situations`} />
      <div aria-live="polite">
        {found.map((stage) => (
          <section key={stage.key} id={`stage-${stage.key}`} className={`behaviour-stage-section stage-${stage.key}`}>
            <h2 className="behaviour-stage-title">{stage.name}</h2>
            {stage.about && <p className="behaviour-stage-about">{stage.about}</p>}
            {stage.rules.map((rule) => <Rule key={rule.id} rule={rule} open={open.has(rule.id)} onToggle={(id, on) => setAll([{ id }], on)} />)}
          </section>
        ))}
        <Reference features={data.features} />
      </div>
    </>
  );
}

// What the system does in each situation, from the behaviour files, following a change from start
// to finish. #behaviour/<rule id> opens that rule.
export default function BehaviourPage({ route }) {
  const { data } = useLoad("behaviour", () => api("/api/behaviour"));
  const ready = Boolean(data);
  useEffect(() => {
    if (!ready) return;
    if (route.argument && document.getElementById(route.argument)) goTo(route.argument);
    else arrive();
  }, [ready, route]);
  return (
    <section data-view="behaviour" aria-labelledby="behaviour-title">
      <p className="goal-back"><a className="text-button" href="#technical">← Technical details</a></p>
      <h1 id="behaviour-title" className="view-title">How it behaves</h1>
      <p className="view-lead">What the writers, the reviewer and the Core do in each situation, following a change from start to finish. Every situation is also a test, run against the real code on every pull request, so this is what the system actually does.</p>
      {data && !data.available && <p className="notice">The behaviour files can't be shown here right now. They are in <ExternalLink href={metaFolder("Behaviour")}>the PhyslibFrontier-meta repository</ExternalLink>.</p>}
      {data?.available && <Behaviour data={data} />}
      <h2 className="section-title">Suggest a change to how it behaves</h2>
      <ol className="suggest-steps">
        <li><strong>Find the scenario</strong> above, and use <em>Suggest an edit</em>. GitHub opens the feature file in its editor and turns your edit into a pull request. A new situation is a new scenario under the rule it belongs to.</li>
        <li><strong>The code and its test change with it</strong>, in the same pull request. A step with nothing behind it fails, so a scenario can't say one thing while the code does another.</li>
        <li><strong>Once merged</strong>, the servers and every writer behave the new way within minutes, and this page shows it.</li>
      </ol>
    </section>
  );
}
