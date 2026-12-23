import { useState } from "react";
import { authorList, date } from "../../lib/format.js";
import { kindName } from "../../lib/goals.js";
import Item, { EmptyItem } from "../../ui/Item.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import Part from "./Part.jsx";

const APPROVE = { question: "Approve as a question", direction: "Approve as a direction", paper: "Approve the paper" };

function paperDetails(meta) {
  const byline = [authorList(meta.authors), meta.year, `arXiv:${meta.arxiv}`].filter(Boolean).join(" · ");
  return [byline, meta.abstract].filter(Boolean).join("\n\n");
}

function Submission({ submission, canApprove, onDecide }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const { kind, meta, text } = submission;
  const decide = async (decision) => {
    setBusy(true);
    await onDecide({ id: submission.id, decision, note });
    setBusy(false);
  };
  return (
    <Item title={submission.title} meta={`${kindName(submission)} from @${submission.author} · ${date(submission.created_at)}`}
      text={[kind === "paper" && meta && paperDetails(meta), text].filter(Boolean).join("\n\n")}>
      {kind === "paper" && meta && <ExternalLink href={`https://arxiv.org/abs/${meta.arxiv}`}>arXiv page ↗</ExternalLink>}
      <input className="note" placeholder="Optional note to the author" aria-label="Optional note to the author" maxLength={2000}
        value={note} onChange={(event) => setNote(event.target.value)} />
      <button type="button" className="button primary" disabled={busy || !canApprove} onClick={() => decide("approve")}>{APPROVE[kind]}</button>
      <button type="button" className="button" disabled={busy} onClick={() => decide("reject")}>Reject</button>
    </Item>
  );
}

// Submissions waiting for a maintainer.
export default function Proposals({ submissions, canApprove, act }) {
  const decide = (body) => act("/api/submissions/decide", body,
    ({ submission }) => (body.decision === "approve" ? `Approved. Its change: ${submission.change_url}` : "Rejected."));
  return (
    <Part title="Proposals to decide" count={submissions.length}
      note="Approving one opens a change on the Core server that adds it to the repository; the reviewers then check and merge it.">
      <ul className="item-list">
        {submissions.map((submission) => <Submission key={submission.id} submission={submission} canApprove={canApprove} onDecide={decide} />)}
        {submissions.length === 0 && <EmptyItem>No proposals are waiting.</EmptyItem>}
      </ul>
    </Part>
  );
}
