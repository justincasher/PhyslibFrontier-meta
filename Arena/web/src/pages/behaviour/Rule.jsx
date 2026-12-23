import { useEffect, useRef, useState } from "react";
import { plural } from "../../lib/format.js";
import { ExternalLink } from "../../ui/links.jsx";

function Steps({ steps }) {
  return (
    <ol className="steps">
      {steps.map(({ keyword, text }, index) => (
        <li key={index} className={`step step-${keyword.toLowerCase()}`}><span className="step-keyword">{keyword}</span><span className="step-text">{text}</span></li>
      ))}
    </ol>
  );
}

function ShareRule({ id }) {
  const usual = "Copy a link to this rule";
  const [words, setWords] = useState(usual);
  const timer = useRef(0);
  useEffect(() => () => clearTimeout(timer.current), []);
  const share = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${window.location.pathname}#behaviour/${id}`);
      setWords("Link copied");
    } catch {
      window.history.replaceState(null, "", `#behaviour/${id}`);
      setWords("The address bar has the link");
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setWords(usual), 2500);
  };
  return <button type="button" className="text-button" onClick={share}>{words}</button>;
}

// A rule, as a row that opens to its situations.
export default function Rule({ rule, open, onToggle }) {
  return (
    <details className="behaviour-rule" id={rule.id} open={open} onToggle={(event) => onToggle(rule.id, event.currentTarget.open)}>
      <summary>
        <span className="rule-name">{rule.name}</span>
        <span className="kind-tag rule-part">{rule.part}</span>
        <span className="rule-count">{plural(rule.scenarios.length, "situation")}</span>
      </summary>
      <div className="behaviour-rule-body">
        {rule.description && <p className="behaviour-description">{rule.description}</p>}
        {rule.background.length > 0 && (
          <div className="behaviour-background"><p className="behaviour-label">In every situation below</p><Steps steps={rule.background} /></div>
        )}
        <ul className="scenario-list">
          {rule.scenarios.map((scenario) => (
            <li key={scenario.name} className="scenario"><p className="scenario-name">{scenario.name}</p><Steps steps={scenario.steps} /></li>
          ))}
        </ul>
        <p className="behaviour-rule-tools">
          <ShareRule id={rule.id} />
          <ExternalLink href={rule.editUrl}>Suggest an edit to {rule.part}.feature ↗</ExternalLink>
        </p>
      </div>
    </details>
  );
}
