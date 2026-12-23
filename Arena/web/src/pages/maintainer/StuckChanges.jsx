import { useState } from "react";
import { sentBackReason } from "../../lib/changes.js";
import { ago } from "../../lib/format.js";
import Item, { EmptyItem } from "../../ui/Item.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import Part from "./Part.jsx";

const Message = ({ change }) => <ExternalLink href={change.url}>Read the reviewer's message ↗</ExternalLink>;

function useBusy() {
  const [busy, setBusy] = useState(false);
  return [busy, async (work) => {
    setBusy(true);
    await work();
    setBusy(false);
  }];
}

function SentBackChange({ change, canApprove, act }) {
  const [busy, during] = useBusy();
  const [sure, setSure] = useState(false);   // withdrawing asks once more, on the button itself
  const { number } = change;
  const send = (action) => during(() => act("/api/stuck", { number, action }, ({ done }) => `Change ${number}: ${done}`));
  return (
    <Item title={change.subject.replace(/^[A-Z][a-z]+ [a-z]+:\s*/, "")} meta={`${change.kind} · change ${number} · sent back ${ago(change.updated)}`} text={sentBackReason(change)}>
      <button type="button" className="button primary" disabled={busy || !canApprove} onClick={() => send("review")}>Review again</button>
      <button type="button" className={`button${sure ? " button--danger" : ""}`} disabled={busy || !canApprove}
        onClick={() => (sure ? send("withdraw") : setSure(true))}>{sure ? "Withdraw it: click again" : "Withdraw"}</button>
      <Message change={change} />
    </Item>
  );
}

// The Arena's own changes, made for a maintainer's decision, that a reviewer sent back.
export function SentBack({ changes, canApprove, act }) {
  return (
    <Part title="Approved, but sent back" count={changes.length}
      note="Changes the Arena opened after a maintainer's decision, which a reviewer then sent back. The reviewers won't look at one again by themselves. If what stopped it has since been fixed (a rule, say), send it for review again; otherwise withdraw it.">
      <ul className="item-list">
        {changes.map((change) => <SentBackChange key={change.number} change={change} canApprove={canApprove} act={act} />)}
        {changes.length === 0 && <EmptyItem>Nothing is stuck.</EmptyItem>}
      </ul>
    </Part>
  );
}

function UndecidedChange({ change, act }) {
  const [busy, during] = useBusy();
  const { number, asked } = change;
  const again = () => during(() => act("/api/review-again", { number },
    () => `Change ${number}: asked for it to be reviewed again. A reviewer server takes it up within a few minutes.`));
  const meta = [change.kind, `change ${number}, patch set ${change.patch_set}`, change.author, ago(change.updated)].filter(Boolean).join(" · ");
  return (
    <Item title={change.subject} meta={meta} text={change.why}>
      {asked ? (
        <p className="muted">
          @{asked.asked_by} asked for it to be reviewed again{asked.done_at ? "; a reviewer server has taken it up." : ` ${ago(asked.asked_at)}; waiting for a reviewer server.`}
        </p>
      ) : <button type="button" className="button primary" disabled={busy} onClick={again}>Review again</button>}
      <Message change={change} />
    </Item>
  );
}

// Writers' changes that the reviewers couldn't vote on.
export function NeedsPerson({ changes, act }) {
  return (
    <Part title="Needs a person" count={changes.length}
      note="Writers' changes the reviewers couldn't vote on: they gave up (for example when the AI provider kept failing), or a handbook page couldn't be scored. If whatever stopped it has been put right, ask for that patch set to be reviewed again: a reviewer server takes it up within a few minutes, and the change's log says you asked.">
      <ul className="item-list">
        {changes.map((change) => <UndecidedChange key={change.number} change={change} act={act} />)}
        {changes.length === 0 && <EmptyItem>Nothing needs a person.</EmptyItem>}
      </ul>
    </Part>
  );
}
