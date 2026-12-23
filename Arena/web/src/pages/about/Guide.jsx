import { useEffect } from "react";
import { arrive } from "../../lib/anchors.js";

// A page of About: one short page, in a column. `next` is what to do after reading it.
export default function Guide({ view, title, lead, next, children }) {
  useEffect(arrive, []);
  return (
    <section data-view={view} className="guide-page" aria-labelledby="guide-title">
      <h1 id="guide-title" className="view-title">{title}</h1>
      <p className="view-lead">{lead}</p>
      {children}
      {next && <p className="guide-next">{next}</p>}
    </section>
  );
}

export function Section({ title, id, children }) {
  return (
    <section className="guide-section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <div className="guide-text">{children}</div>
    </section>
  );
}

// Steps in order, joined by a line. Each is { name, text }, with an `href` if it has a page.
export function Steps({ steps, label }) {
  return (
    <ol className="step-line" aria-label={label}>
      {steps.map(({ name, text, href }) => (
        <li key={name}><strong>{href ? <a href={href}>{name}</a> : name}</strong><span>{text}</span></li>
      ))}
    </ol>
  );
}

// Short facts, each a name and what it means.
export function Facts({ facts }) {
  return <dl className="guide-facts">{facts.map(([name, text]) => <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}</dl>;
}
