// What the cells of the Workflow page's tables hold.
import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { eventIcon } from "../../lib/changes.js";
import Icon from "../../ui/Icon.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import When from "../../ui/When.jsx";

// A row's title, linked to its page if it has one, with a line of detail under it.
export function Title({ href, external, title, children }) {
  const Link = external ? ExternalLink : "a";
  return (
    <>
      {href ? <Link className="stage-title" href={href} title={title}>{title}</Link> : <span className="stage-title">{title}</span>}
      {children && <span className="stage-detail" title={typeof children === "string" ? children : undefined}>{children}</span>}
    </>
  );
}

// A change as its number and title, linked to it on the Core.
export function ChangeLink({ change, className }) {
  return (
    <ExternalLink className={className} href={change.url} title={change.subject}>
      <span className="change-number">#{change.number}</span> {change.subject}
    </ExternalLink>
  );
}

export function VoteControl({ item, title, votes, onVoted }) {
  const { state, setNotice, askToSignIn } = useArena();
  const mine = votes.mine[item] || 0;
  const vote = async (value) => {
    if (!state.user) return askToSignIn();
    try {
      await api("/api/votes", { item, value: mine === value ? 0 : value });
      await onVoted();
    } catch (error) {
      setNotice(error.message);
    }
  };
  const button = (value, words, mark) => (
    <button type="button" className="row-vote-button" title={words} aria-label={`${words} ${title}`} aria-pressed={mine === value}
      onClick={() => vote(value)}>{mark}</button>
  );
  return (
    <div className="row-vote" role="group" aria-label={`Vote on ${title}`}>
      {button(1, "Upvote", "▲")}
      <span className="row-vote-score">{votes.votes[item] || 0}</span>
      {button(-1, "Downvote", "▼")}
    </div>
  );
}

// "Work on this": opens the command that runs a writer on one goal or task, under its row.
export function WorkButton({ row, open, toggle }) {
  return <button type="button" className="text-button work-on-button" aria-expanded={open} aria-label={`Work on this: ${row.title}`} onClick={toggle}>Work on this</button>;
}

export function WorkCommand({ command }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
    } catch {
      setCopied(false);   // the command is shown, to select and copy
    }
  };
  return (
    <div className="work-on-panel">
      <p><code>{command}</code> <button type="button" className="text-button" onClick={copy}>{copied ? "Copied" : "Copy"}</button></p>
      <p className="work-on-note">
        Run it in a terminal on your computer. Haven't set up a writer yet?
        See <a href="#writer">the two-line setup</a>.
      </p>
    </div>
  );
}

// One line of a change's log: when, what, and what the message said.
function LogEntry({ event }) {
  const detail = event.detail !== event.text ? event.detail : "";
  return (
    <li className={`event event-${event.kind}`}>
      <span className="log-badge"><Icon name={eventIcon(event)} /></span>
      <When at={event.at} /><span>{event.text}</span>
      {detail && <p className="event-detail">{detail.length > 600 ? `${detail.slice(0, 600)}…` : detail}</p>}
    </li>
  );
}

export function ChangeLog({ change }) {
  return <ol className="activity-feed">{change.events.map((event, index) => <LogEntry key={index} event={event} />)}</ol>;
}
