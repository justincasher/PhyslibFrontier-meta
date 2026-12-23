import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { date } from "../../lib/format.js";
import { useLoad } from "../../lib/useLoad.js";
import { ExternalLink } from "../../ui/links.jsx";
import Part, { DataTable } from "./Part.jsx";

const HEADS = ["Person", "Roles", "Last signed in", "Proposals", "Votes", "Comments", "Reviewer keys", "Changes (30 days)", "Trusted reviewer"];

export const Person = ({ login }) => <ExternalLink href={`https://github.com/${encodeURIComponent(login)}`}>@{login}</ExternalLink>;

function Roles({ person }) {
  const { roles, online, computers_online: computers, trusted, has_key: hasKey } = person;
  return (
    <span className="people-roles">
      {roles.map((role) => <span key={role} className={`role-chip role-${role.toLowerCase().replace(/\W+/g, "-")}`}>{role}</span>)}
      {!roles.length && <span className="muted">—</span>}
      {online && <span className="role-chip role-online">{computers > 1 ? `online on ${computers} computers` : "online"}</span>}
      {trusted && hasKey === false && <span className="role-chip role-missing">key not listed yet</span>}
    </span>
  );
}

function Trust({ person, onChange }) {
  const [busy, setBusy] = useState(false);
  const change = async () => {
    setBusy(true);
    await onChange(person);
    setBusy(false);
  };
  return <button type="button" className="button button--secondary button--small" disabled={busy} onClick={change}>{person.trusted ? "Remove" : "Make trusted"}</button>;
}

function lastSignIn(person) {
  if (person.last_sign_in) return date(person.last_sign_in);
  return person.signed_in ? "over a week ago" : "—";
}

// Everyone the Arena knows of, with their roles and what they have done.
export default function People() {
  const { setNotice } = useArena();
  const { data, failed, reload } = useLoad("people", () => api("/api/people"));
  const trust = async ({ login, trusted }) => {
    try {
      await api("/api/trusted", { login, trusted: !trusted });
      setNotice(`@${login} is ${trusted ? "no longer" : "now"} a trusted reviewer.`);
      await reload();
    } catch (error) {
      setNotice(error.message);
    }
  };
  const rows = data?.people.map((person) => ({
    key: person.login,
    cells: [<Person login={person.login} />, <Roles person={person} />, lastSignIn(person),
      person.proposals ? `${person.proposals} (${person.approved} approved)` : 0, person.votes, person.comments, person.reviewer_keys, person.changes,
      <Trust person={person} onChange={trust} />],
  }));
  return (
    <Part title="People" count={rows?.length}
      note="Everyone the Arena knows of: who has signed in here, proposed, voted, commented or added a reviewer key, and who has run a writer in the last 30 days (their changes on the Core server). A trusted reviewer can do the security checks and code reviews on their own computer (the build and CI stay on the servers); make someone one here. Only maintainers see this.">
      <DataTable label="People" heads={HEADS} rows={rows} empty={failed ? "The people couldn't be loaded." : data ? "No one yet." : "Loading…"} />
    </Part>
  );
}
