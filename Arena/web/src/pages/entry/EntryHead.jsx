import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { FOLDERS } from "../../lib/goals.js";
import { useLoad } from "../../lib/useLoad.js";
import { ChipField } from "../../ui/Chips.jsx";
import { useCopy } from "../../ui/CopyButton.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import { ENTRY_KINDS, questionProgress } from "./kinds.js";

// The Physlib folders a goal is filed under, beside the tags its proposer chose. A maintainer
// files it here too.
function Folders({ item, tags }) {
  const { state, setNotice } = useArena();
  const { data, reload } = useLoad("votes", () => api("/api/votes"));
  const filed = data?.folders?.[item] || [];
  const toggle = async (folder) => {
    const folders = filed.includes(folder) ? filed.filter((name) => name !== folder) : [...filed, folder];
    try {
      await api("/api/folders", { item, folders });
      await reload();
    } catch (error) {
      setNotice(error.message);
    }
  };
  return (
    <>
      <div className="goal-tags">{[...new Set([...filed, ...tags])].map((tag) => <span key={tag} className="filter-chip">{tag}</span>)}</div>
      {state.user?.maintainer && (
        <ChipField legend="File under Physlib folders (maintainers)" className="proposal-facet goal-folders">
          {FOLDERS.map((folder) => (
            <button key={folder} type="button" className="filter-chip" aria-pressed={filed.includes(folder)} onClick={() => toggle(folder)}>{folder}</button>
          ))}
        </ChipField>
      )}
    </>
  );
}

function WorkBox({ kind, id }) {
  const [result, copy] = useCopy();
  const command = `physlib-frontier work --${kind} ${id}`;
  const words = { copied: "Copied", refused: "Select and copy it" }[result] || "Copy";
  return (
    <div className="goal-work-box" id="goal-work-box">
      <p>{ENTRY_KINDS[kind].work}</p>
      <div className="command-copy">
        <code>{command}</code>
        <button type="button" className="button button--secondary" onClick={() => copy(command)}>{words}</button>
      </div>
      <p className="muted small">With another agent, add it: <code>--agent codex</code> for ChatGPT, or <code>--agent ollama --model &lt;model&gt;</code> for a local model. First time? <a href="#writer">Set up a writer</a> with Claude, ChatGPT or a local model.</p>
    </div>
  );
}

function Actions({ kind, entry, working, onWork }) {
  const { state } = useArena();
  const secondary = "button button--secondary";
  return (
    <div className="goal-actions">
      <button type="button" className="button primary" aria-expanded={working} aria-controls="goal-work-box" onClick={onWork}>Work on this {kind}</button>
      {kind === "paper" && <ExternalLink className={secondary} href={entry.abs_url}>arXiv ↗</ExternalLink>}
      {kind === "paper" && <ExternalLink className={secondary} href={entry.pdf_url}>PDF ↗</ExternalLink>}
      <ExternalLink className={secondary} href={entry.history_url}>History ↗</ExternalLink>
      <ExternalLink className={secondary} href={entry.url}>Files on Gerrit ↗</ExternalLink>
      {state.user?.maintainer && (
        <a className="moderate-link" href={`#moderate/${kind}/${encodeURIComponent(entry.id)}`}>{ENTRY_KINDS[kind].moderate}</a>
      )}
    </div>
  );
}

function Progress({ files }) {
  const [words, colour] = questionProgress(files);
  return <span className={`goal-progress progress-${colour}`}>{words}</span>;
}

// The top of a goal's page: what it is, who proposed it, and what can be done with it.
export default function EntryHead({ kind, entry, credit, tags }) {
  const [working, setWorking] = useState(false);
  return (
    <>
      <header className="goal-head">
        <div className="goal-head-text">
          <p className="goal-eyebrow"><span className="filter-chip">{ENTRY_KINDS[kind].tag}</span>{kind === "question" && <Progress files={entry.files} />}</p>
          <h1 id="goal-title" className="view-title">{entry.title}</h1>
          <p className="muted goal-credit">{credit}</p>
          <Folders item={`${kind}/${entry.id}`} tags={tags} />
        </div>
        <Actions kind={kind} entry={entry} working={working} onWork={() => setWorking(!working)} />
      </header>
      {working && <WorkBox kind={kind} id={entry.id} />}
    </>
  );
}
