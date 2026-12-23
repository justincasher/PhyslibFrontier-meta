import { useState } from "react";
import LeanCode from "../../ui/LeanCode.jsx";
import Markdown from "../../ui/Markdown.jsx";
import { EVIDENCE } from "./kinds.js";
import Panel from "./Panel.jsx";

function File({ name, text, base }) {
  if (name.endsWith(".lean")) return <LeanCode>{text}</LeanCode>;   // Lean's `$` is function application, not maths
  return <div className="md evidence-md"><Markdown base={base} math>{text}</Markdown></div>;
}

// A question's evidence: a tab per file, the first there is open.
export default function Evidence({ question }) {
  const { files } = question;
  const [chosen, setChosen] = useState((EVIDENCE.find(({ name }) => files[name]) || EVIDENCE[0]).name);
  const { missing } = EVIDENCE.find(({ name }) => name === chosen);
  return (
    <Panel title="Evidence" titleId="goal-evidence-title" hideKey="goal-evidence-content">
      <div className="evidence-tabs" role="tablist" aria-label="Evidence files">
        {EVIDENCE.map(({ name }) => (
          <button key={name} type="button" role="tab" className={`evidence-tab ${files[name] ? "present" : "absent"}`}
            aria-selected={name === chosen} onClick={() => setChosen(name)}>
            <span className="evidence-dot" />{name}{!files[name] && <span className="evidence-absent">not yet</span>}
          </button>
        ))}
      </div>
      <div className="goal-panel-body" role="tabpanel">
        {files[chosen] ? <File name={chosen} text={files[chosen]} base={`${question.url}/Evidence/`} />
          : <p className="muted evidence-missing">{missing}</p>}
      </div>
    </Panel>
  );
}

// How far a question has got, step by step.
export function EvidenceSteps({ files }) {
  return (
    <Panel title="Progress" titleId="goal-steps-title">
      <ol className="goal-steps">
        {EVIDENCE.map(({ name, step }) => (
          <li key={name} className={files[name] ? "done" : "todo"}>
            <span className="goal-step-mark">{files[name] ? "✓" : ""}</span><span>{step}</span><code>{name}</code>
          </li>
        ))}
        <li className="goal-steps-note">A question can also be answered from the library alone, with Basic.md naming the results.</li>
      </ol>
    </Panel>
  );
}
