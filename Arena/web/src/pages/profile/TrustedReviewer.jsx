import { useEffect, useState } from "react";
import { api } from "../../lib/api.js";
import { META } from "../../site/links.js";
import KeyStatus from "./KeyStatus.jsx";
import { PUBLIC_KEY, keyRequest } from "./keyRequest.js";

function KeyForm({ login, more }) {
  const [key, setKey] = useState("");
  const [status, setStatus] = useState(null);
  const submit = (event) => {
    event.preventDefault();
    const valid = PUBLIC_KEY.test(key.trim());
    setStatus(valid ? null : { bad: true, text: "That isn't a public key: copy the one physlib-frontier review --public-key prints (44 characters)." });
    if (valid) window.open(`${META}/issues/new?${keyRequest(login, key.trim(), more)}`, "_blank", "noopener");
  };
  return (
    <form className="key-form" autoComplete="off" onSubmit={submit}>
      <label className="key-field"><span>Your public key, from <code>physlib-frontier review --public-key</code></span>
        <input type="text" spellCheck={false} autoCapitalize="off" placeholder="44 characters, ending in =" value={key} onChange={(event) => setKey(event.target.value)} />
      </label>
      <div className="key-actions"><button className="button button--blue-dark" type="submit">Open an issue asking to add it</button></div>
      <KeyStatus status={status} />
      <p className="muted">This opens a filled-in issue on PhyslibFrontier-meta on GitHub, for you to submit; a maintainer then adds your key. <code>physlib-frontier review --public-key</code> also prints a link to the same issue.</p>
    </form>
  );
}

function keyState({ has_key: hasKey, keys }) {
  if (!hasKey) return "Your public key isn't in Reviewer/reviewer.toml yet, so you can't review. Ask for it to be added:";
  return `${keys === 1 ? "A public key of yours is" : `${keys} public keys of yours are`} in Reviewer/reviewer.toml (one per computer): you can review from that computer. To review from another computer too, ask for its key:`;
}

// For someone a maintainer made a trusted reviewer: how it works, and asking for a computer's key to be listed.
export default function TrustedReviewer({ login }) {
  const [mine, setMine] = useState(null);
  useEffect(() => {
    let live = true;
    api("/api/desk/mine").then((data) => { if (live) setMine(data); }, () => {});   // not shown, if the Arena can't say
    return () => { live = false; };
  }, []);
  if (!mine?.trusted) return null;
  return (
    <section className="trusted-reviewer" aria-labelledby="trusted-reviewer-title">
      <h2 className="section-title" id="trusted-reviewer-title">Trusted reviewer</h2>
      <p>A maintainer has made you a trusted reviewer. While <code>physlib-frontier review</code> (or <code>physlib-frontier write-review</code>) runs on your computer, the reviewer servers hand you changes' security checks and code reviews, which your Claude does there, reading each change as text with no tools. Nothing of a change ever runs on your computer: the build and CI stay on the servers, which check every answer and name you on the reviews you do.</p>
      <p>Your writer signs everything it sends with a key made on your computer, which never leaves it; there is no token or password. The servers accept only what is signed with the public key listed for you in <code>Reviewer/reviewer.toml</code>.</p>
      <p className="muted">{keyState(mine)}</p>
      <KeyForm login={login} more={mine.keys > 0} />
    </section>
  );
}
