import { useState } from "react";
import { useArena, useCoreLinks } from "../../lib/arena.jsx";
import { clock, date } from "../../lib/format.js";
import Icon from "../../ui/Icon.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import { PROVIDERS } from "./providers.jsx";

// What each state of a key means to its owner (Arena/backend/reviewer_keys.py has the states).
export const STATES = {
  new: ["dot", "Not used yet"],
  working: ["check", "Working"],
  invalid: ["x", "Refused by its provider"],
  unreadable: ["x", "The reviewer couldn't decrypt it"],
  out_of_credit: ["hourglass", "Out of credit or at its spend limit"],
  rate_limited: ["hourglass", "Rate limited"],
  error: ["hourglass", "Failed once; resting"],
};
const FAILING = ["invalid", "unreadable", "error", "out_of_credit", "rate_limited"];

function Uses({ uses }) {
  const { core } = useCoreLinks();
  return (
    <details className="key-uses">
      <summary>What it reviewed (the latest {uses.length})</summary>
      <ul>
        {uses.map((use, index) => (
          <li key={index}>
            <ExternalLink href={`${core.replace(/\/?$/, "/")}${use.change}`}>Change {use.change}{use.patch_set ? `, patch set ${use.patch_set}` : ""}</ExternalLink>
            <span className="muted"> · {date(use.at)}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Controls({ apiKey, maxDaily, onChange }) {
  const [limit, setLimit] = useState(apiKey.daily_limit);
  // Deleting asks once more on the button itself, rather than in a browser dialog.
  const [sure, setSure] = useState(false);
  const { id } = apiKey;
  const button = (words, onClick, extra = "") => (
    <button type="button" className={`button button--secondary${extra}`} onClick={onClick}>{words}</button>
  );
  return (
    <div className="key-controls">
      <input type="number" min={1} max={maxDaily} step={1} aria-label="Reviews a day, at most" value={limit} onChange={(event) => setLimit(event.target.value)} />
      {button("Save limit", () => onChange("update", { id, daily_limit: Number(limit) }))}
      {button(apiKey.paused ? "Resume" : "Pause", () => onChange("update", { id, paused: !apiKey.paused }))}
      {FAILING.includes(apiKey.state) && button("Try it again", () => onChange("update", { id, retry: true }))}
      {button(sure ? "Delete: are you sure?" : "Delete", () => (sure ? onChange("delete", { id }) : setSure(true)), " key-delete")}
    </div>
  );
}

// One reviewer key: how it is doing, what it did, and what its owner can change.
export default function KeyRow({ apiKey, maxDaily, onChange }) {
  const { state: { user } } = useArena();
  const [symbol, words] = apiKey.paused ? ["pause", "Paused"] : STATES[apiKey.state] || ["dot", apiKey.state];
  const facts = [
    `${apiKey.reviews_today} of ${apiKey.daily_limit} reviews today`, `${apiKey.total_reviews} in all`,
    apiKey.last_used && `last used ${date(apiKey.last_used)}`, `added ${date(apiKey.created_at)}`,
    apiKey.resting_until && `tried again after ${clock(apiKey.resting_until)}`,
  ].filter(Boolean).join(" · ");
  return (
    <li className={`key-row key-${apiKey.state}${apiKey.paused ? " key-paused" : ""}`}>
      <p className="key-head">
        <Icon name={symbol} label={words} />
        <strong>{PROVIDERS[apiKey.provider]?.name || apiKey.provider} key …{apiKey.hint}</strong>
        <span className="key-scope-label">{apiKey.scope === "own" ? "only my changes" : "anyone's changes"}</span>
        <span className="key-state">{words}</span>
      </p>
      <p className="activity-meta">{facts}</p>
      {apiKey.message && <p className="key-message">{apiKey.message}</p>}
      <label className="key-named">
        <input type="checkbox" checked={apiKey.named} onChange={(event) => onChange("update", { id: apiKey.id, named: event.target.checked })} />
        {" "}Name me (@{user.login}) on the reviews it does
      </label>
      {apiKey.uses?.length > 0 && <Uses uses={apiKey.uses} />}
      <Controls apiKey={apiKey} maxDaily={maxDaily} onChange={onChange} />
    </li>
  );
}
