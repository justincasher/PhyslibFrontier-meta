import { useState } from "react";
import { api } from "../../lib/api.js";
import KeyStatus from "./KeyStatus.jsx";

export default function DeleteAccount({ onCancel }) {
  const [login, setLogin] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      const { deleted } = await api("/api/account/delete", { confirm: login.trim() });
      setStatus({ text: `Your account is deleted (${deleted.reviewer_keys} reviewer keys, ${deleted.votes} votes, ${deleted.comments} comments, ${deleted.submissions} submissions).` });
      setTimeout(() => { window.location.href = "/"; }, 2500);
    } catch (error) {
      setStatus({ text: error.message, bad: true });
      setBusy(false);
    }
  };
  return (
    <section className="delete-account" id="delete-account" aria-labelledby="delete-account-title">
      <h2 className="section-title" id="delete-account-title">Delete your account</h2>
      <p>This deletes everything PhyslibArena keeps about you, at once and for good:</p>
      <ul>
        <li>your reviewer keys: no reviewer can use them again;</li>
        <li>being a trusted reviewer (your key stays in the repository until a maintainer removes it);</li>
        <li>your votes and comments;</li>
        <li>your submissions, waiting or decided;</li>
        <li>your sign-ins, on every device.</li>
      </ul>
      <p><strong>What stays:</strong> directions, questions and papers already approved are part of PhyslibFrontier's repository, which records who proposed them; deleting your account doesn't change the repository. Your GitHub account and your account on the Core server aren't affected. You can sign in again at any time, and start afresh.</p>
      <form className="delete-account-form" autoComplete="off" onSubmit={submit}>
        <label className="key-field">Type your GitHub login to confirm{" "}
          <input type="text" autoComplete="off" spellCheck={false} autoCapitalize="off" required autoFocus
            value={login} onChange={(event) => setLogin(event.target.value)} />
        </label>
        <div className="key-actions">
          <button className="button button--danger" type="submit" disabled={busy}>Delete my account</button>
          <button className="button button--secondary" type="button" onClick={onCancel}>Cancel</button>
        </div>
        <KeyStatus status={status} />
      </form>
    </section>
  );
}
