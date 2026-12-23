import { Fragment } from "react";
import { ExternalLink, PlaceLink } from "../../ui/links.jsx";
import { Inline } from "../../ui/Markdown.jsx";
import { ruleId } from "./rules.js";

// Links to the rules on this page that test what a command does.
function TestedBy({ feature, rules }) {
  const known = rules.map((name) => [name, feature.rules.findLastIndex((rule) => rule.name === name)]).filter(([, index]) => index >= 0);
  if (!known.length) return null;
  return (
    <p className="muted small tested-by">
      Tested by:{" "}
      {known.map(([name, index], at) => (
        <Fragment key={name}>
          {at > 0 && "; "}
          <PlaceLink href={`#behaviour/${encodeURIComponent(feature.part)}`} place={ruleId(feature.part, name, index)}>{name}</PlaceLink>
        </Fragment>
      ))}
    </p>
  );
}

function CommandTable({ feature }) {
  return (
    <div className="commands-scroll">
      <table className="commands-table">
        <thead><tr><th>Command</th><th>What it does</th><th>When it stops</th></tr></thead>
        <tbody>
          {feature.commands.commands.map((entry) => (
            <tr key={entry.command}>
              <td className="command-cell">
                <code>{entry.command}</code>
                {entry.also && <span className="muted small command-also"><Inline>{entry.also}</Inline></span>}
              </td>
              <td data-label="What it does"><Inline>{entry.does}</Inline><TestedBy feature={feature} rules={entry.rules} /></td>
              <td data-label="When it stops"><Inline>{entry.stops}</Inline></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// A part's commands at a glance (Behaviour/<Part>Commands.toml): what each does and when it stops.
function Commands({ feature }) {
  const { title, intro, notes, edit_url: editUrl } = feature.commands;
  return (
    <details className="behaviour-rule behaviour-commands-box" id={`${feature.part}-commands`}>
      <summary><span className="rule-name">{title}</span><span className="kind-tag rule-part">{feature.part}</span></summary>
      <section className="behaviour-commands">
        <div className="behaviour-commands-head"><h2 className="behaviour-name">{title}</h2><ExternalLink href={editUrl}>Suggest an edit ↗</ExternalLink></div>
        {intro && <p className="behaviour-description"><Inline>{intro}</Inline></p>}
        <CommandTable feature={feature} />
        {notes.map((note) => (
          <div key={note.title} className="commands-note">
            <h3 className="rule-name"><Inline>{note.title}</Inline></h3>
            {note.text.map((paragraph) => <p key={paragraph}><Inline>{paragraph}</Inline></p>)}
            <TestedBy feature={feature} rules={note.rules} />
          </div>
        ))}
      </section>
    </details>
  );
}

// The commands, and where everything is kept, at the end for those who want them.
export default function Reference({ features }) {
  return (
    <section className="behaviour-reference">
      <h2 className="behaviour-stage-title">Reference</h2>
      {features.filter((feature) => feature.commands).map((feature) => <Commands key={feature.part} feature={feature} />)}
      <ul className="behaviour-files">
        {features.map(({ part, what, url, tests_url: testsUrl }) => (
          <li key={part}>
            <strong>The {part}</strong>{what && `, ${what}`}: <ExternalLink href={url}>{part}.feature ↗</ExternalLink> · <ExternalLink href={testsUrl}>its tests ↗</ExternalLink>
          </li>
        ))}
      </ul>
    </section>
  );
}
