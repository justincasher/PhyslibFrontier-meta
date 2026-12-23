import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { useLoad } from "../../lib/useLoad.js";
import { ExternalLink } from "../../ui/links.jsx";

// A maintainer edits, moves or removes a question, a direction or a paper. Each action opens a
// change on the Core server, which the reviewers merge (see Writer/tasks.toml).
const KINDS = {
  question: {
    api: "questions",
    move: "Make it a direction",
    moveLead: "Make this question a direction: general guidance every writer reads, rather than a question to answer. Its evidence (Basic.md and the Lean statement and proof) is removed; code it led to in the library stays.",
    removeLead: "Removes the question and its evidence from PhyslibFrontier. Code it led to in the library stays.",
  },
  direction: {
    api: "directions",
    move: "Make it a question",
    moveLead: "Make this direction a question: a physics result that writers work on and gather evidence for, rather than guidance for all the work.",
    removeLead: "Removes the direction from PhyslibFrontier, so writers stop following it.",
  },
  paper: { api: "papers", removeLead: "Removes the paper and its links to the library from PhyslibFrontier." },
};

function Edit({ text: before, busy, onSave }) {
  const [text, setText] = useState(before);
  return (
    <div className="moderate-box">
      <h2 className="section-title">Edit</h2>
      <p className="muted small">The whole file as it is in the repository: the <code># Title</code> line, the text, and the credit after <code>---</code>. Maths in <code>$…$</code> is typeset on the site.</p>
      <textarea aria-label="The whole file" rows={18} spellCheck value={text} onChange={(event) => setText(event.target.value)} />
      <p><button type="button" className="button primary" disabled={busy} onClick={() => onSave(text)}>Save the edit</button></p>
    </div>
  );
}

function Remove({ lead, busy, onRemove }) {
  const [asking, setAsking] = useState(false);
  const danger = "button moderate-danger";
  return (
    <div className="moderate-box">
      <h2 className="section-title">Remove</h2>
      <p className="muted small">{lead}</p>
      {asking ? (
        <p>
          Remove it from PhyslibFrontier? <button type="button" className={danger} disabled={busy} onClick={onRemove}>Yes, remove it</button>{" "}
          <button type="button" className="text-button" onClick={() => setAsking(false)}>Cancel</button>
        </p>
      ) : <p><button type="button" className={danger} disabled={busy} onClick={() => setAsking(true)}>Remove…</button></p>}
    </div>
  );
}

function Tools({ kind, item, onDone }) {
  const { setNotice } = useArena();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const words = KINDS[kind];
  const act = async (action, extra) => {
    setBusy(true);
    try {
      const { change_url: change } = await api("/api/moderate", { action, kind, id: item.id, reason, ...extra });
      onDone(change);
    } catch (error) {
      setNotice(error.message);
      setBusy(false);
    }
  };
  return (
    <div className="moderate-tools">
      <p className="muted">Each of these opens a change on the Core server, as an approval does. It takes effect once the reviewers merge it, usually within a few minutes, and the change is listed on the Workflow page.</p>
      <label className="moderate-reason">Reason <span className="optional-note">optional, goes into the commit message</span>{" "}
        <input maxLength={500} placeholder="For example: a duplicate of another goal" value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      {kind !== "paper" && <Edit text={item.text || ""} busy={busy} onSave={(text) => act("edit", { text })} />}
      {words.move && (
        <div className="moderate-box">
          <h2 className="section-title">Move</h2>
          <p className="muted small">{words.moveLead}</p>
          <p><button type="button" className="button button--secondary" disabled={busy} onClick={() => act("move")}>{words.move}</button></p>
        </div>
      )}
      <Remove lead={words.removeLead} busy={busy} onRemove={() => act("delete")} />
    </div>
  );
}

function Moderate({ kind, id }) {
  const [change, setChange] = useState(null);
  const { data: item } = useLoad(`${kind}/${id}`, () => api(`/api/${KINDS[kind].api}/${encodeURIComponent(id)}`));
  if (!item) return <h1 id="moderate-title" className="view-title">Moderate</h1>;
  return (
    <>
      <p className="goal-back"><a className="text-button" href={`#${kind}/${id}`}>← Back</a></p>
      <h1 id="moderate-title" className="view-title">{item.title}</h1>
      <p className="muted">Moderating a {kind}.</p>
      {change ? (
        <p className="notice" role="status">Done: <ExternalLink href={change}>the change on the Core server ↗</ExternalLink>. It takes effect once the reviewers merge it, usually within a few minutes.</p>
      ) : <Tools kind={kind} item={item} onDone={setChange} />}
    </>
  );
}

// #moderate/<kind>/<id>
export default function ModeratePage({ route }) {
  const { state } = useArena();
  const [kind, ...rest] = route.argument.split("/");
  const id = rest.join("/");
  let problem = null;
  if (!state.user?.maintainer) problem = "Only maintainers can edit, move or remove entries.";
  else if (!Object.hasOwn(KINDS, kind) || !id) problem = "There is nothing to moderate here.";
  return (
    <section data-view="moderate" aria-labelledby="moderate-title">
      {problem ? <><h1 id="moderate-title" className="view-title">Moderate</h1><p className="notice">{problem}</p></>
        : <Moderate key={route.argument} kind={kind} id={id} />}
    </section>
  );
}
