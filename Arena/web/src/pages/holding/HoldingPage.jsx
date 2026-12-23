import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { authorList, date } from "../../lib/format.js";
import { kindName } from "../../lib/goals.js";
import { useLoad } from "../../lib/useLoad.js";
import Item, { EmptyItem } from "../../ui/Item.jsx";
import { ExternalLink } from "../../ui/links.jsx";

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
export default function HoldingPage() {
  const { setNotice } = useArena();
  const { data, reload } = useLoad("holding", () => api("/api/submissions/pending"));
  const decide = async (body) => {
    try {
      const { submission } = await api("/api/submissions/decide", body);
      setNotice(body.decision === "approve" ? `Approved. Its change: ${submission.change_url}` : "Rejected.");
      await reload();
    } catch (error) {
      setNotice(error.message);
    }
  };
  return (
    <section data-view="review" aria-labelledby="review-title">
      <p className="goal-back"><a className="text-button" href="#workflow">← Workflow</a></p>
      <h1 id="review-title" className="view-title">Holding area</h1>
      <p className="view-lead">Submissions waiting for a maintainer. Approving one opens a change on the Core server that adds it to the repository; the reviewers then check and merge it.</p>
      {data && !data.can_approve && <p className="notice">The Arena has no Gerrit account set up, so approving is turned off. Rejecting still works.</p>}
      <ul className="item-list">
        {data?.submissions.map((submission) => (
          <Submission key={submission.id} submission={submission} canApprove={data.can_approve} onDecide={decide} />
        ))}
        {data?.submissions.length === 0 && <EmptyItem>Nothing is waiting.</EmptyItem>}
      </ul>
    </section>
  );
}
