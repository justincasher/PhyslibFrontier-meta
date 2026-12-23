import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { FOLDERS } from "../../lib/goals.js";
import { ChipField, ChoiceChip } from "../../ui/Chips.jsx";
import Dialog from "../../ui/Dialog.jsx";

const KINDS = [
  { kind: "direction", label: "Directions", help: "A direction is an area of established physics that would be generally useful to formalize." },
  { kind: "question", label: "Questions", help: "A question is one physicists want to know the answer to, open or about established physics. Writers find the answer, with evidence for it in Lean." },
  { kind: "paper", label: "Papers", help: "A paper is a research-level arXiv paper. Writers formalize its results in the library, which establishes that they are correct." },
];

// What the form sends. The folders and the reference travel in the text, which is what the
// repository keeps.
function submissionFrom(form) {
  const fields = new FormData(form);
  const folders = fields.getAll("folder");
  const extra = [
    folders.length && `Physlib folder: ${folders.join(", ")}`,
    fields.get("reference") && `Reference: ${fields.get("reference")}`,
  ].filter(Boolean).join("\n");
  const data = { kind: fields.get("kind"), text: [fields.get("text").trim(), extra].filter(Boolean).join("\n\n") };
  for (const name of ["title", "arxiv"]) if (fields.has(name)) data[name] = fields.get(name);
  return data;
}

// A paper is asked for by its arXiv ID; a question or a direction by its title.
function GoalFields({ kind, onKind }) {
  return (
    <>
      {kind === "paper"
        ? <label key="arxiv">arXiv ID or link <input name="arxiv" maxLength={100} placeholder="2101.01234 or https://arxiv.org/abs/2101.01234" required /></label>
        : <label key="title">Title <input name="title" maxLength={150} required data-first-field /></label>}
      <ChipField legend="Goal type" after={<p className="proposal-help">{KINDS.find((entry) => entry.kind === kind).help}</p>}>
        {KINDS.map((entry) => (
          <ChoiceChip key={entry.kind} type="radio" name="kind" value={entry.kind} label={entry.label}
            checked={kind === entry.kind} onChange={() => onKind(entry.kind)} />
        ))}
      </ChipField>
      <ChipField legend="Physlib folder">
        {FOLDERS.map((folder) => <ChoiceChip key={folder} type="checkbox" name="folder" value={folder} />)}
      </ChipField>
      <label id="proposal-description-label" htmlFor="proposal-description">{kind === "paper" ? "Why this paper? (optional)" : "Proposal"}</label>
      <textarea id="proposal-description" name="text" maxLength={9000} rows={4} required={kind !== "paper"}
        placeholder="Two to four plain sentences: the setup, the assumptions that matter, and what you want shown." />
      <p className="proposal-help">Everything you submit here should be human written; do not use an AI. A maintainer reads every submission before it is added.</p>
      {kind !== "paper" && (
        <label>Reference link <span className="optional-note">optional</span>{" "}
          <input name="reference" type="url" maxLength={500} pattern="https://.*" placeholder="https://… a paper, a library or a page to start from" />
        </label>
      )}
    </>
  );
}

// Proposing a goal (#submit): the form opens over the list the reader came from, Goals or Workflow.
export default function SubmitDialog() {
  const { state, ready, route, carryNotice, askToSignIn } = useArena();
  const [kind, setKind] = useState("question");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const open = ready && route.view === "submit";
  // Signed out, the form is shown but locked, with the way to sign in beside its button.
  const locked = !state.submissions_open || !state.user;

  const close = () => {
    setError("");
    if (window.location.hash === "#submit") window.location.hash = `#${route.origin}`;
  };
  const signIn = () => {
    close();
    askToSignIn("#submit");
  };
  const submit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    try {
      await api("/api/submissions", submissionFrom(form));
      form.reset();
      setKind("question");
      carryNotice("Thank you. Your submission is waiting for a maintainer.");
      window.location.hash = "#mine";
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog id="submit-dialog" open={open} onClose={close} title="propose a goal" titleId="submit-title" closeLabel="Close goal draft">
      <form id="submit-form" data-locked={locked || undefined} onSubmit={submit}>
        <GoalFields kind={kind} onKind={setKind} />
        <div className="proposal-actions">
          {!state.submissions_open && <p className="sign-in-note">Submissions are closed on this Arena for now.</p>}
          {state.submissions_open && !state.user && (
            <p className="sign-in-note"><button type="button" className="text-button" onClick={signIn}>Sign in with GitHub</button> to propose a goal.</p>
          )}
          <button className="button button--blue-dark" type="submit" disabled={locked || busy}>Post proposal</button>
        </div>
        {error && <p id="submit-status" role="status">{error}</p>}
      </form>
    </Dialog>
  );
}
