import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { useLoad } from "../../lib/useLoad.js";
import { metaFile } from "../../site/links.js";
import { EmptyItem } from "../../ui/Item.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import AddKey from "./AddKey.jsx";
import KeyRow from "./KeyRow.jsx";

async function loadKeys() {
  const [setup, { keys }] = await Promise.all([api("/api/reviewer-keys/setup"), api("/api/reviewer-keys/mine")]);
  return { setup, keys };
}

function HowKeysAreKept() {
  return (
    <details className="key-how">
      <summary>How your key is kept</summary>
      <ul>
        <li><strong>Your browser encrypts it</strong> before it leaves this page, with post-quantum encryption (X25519 and ML-KEM-768 together), to a key only the reviewer server holds. The Arena stores only that encrypted copy, which it can't read.</li>
        <li><strong>It is decrypted only to be used</strong>: for each stage of a review, the reviewer starts a short-lived process that locks its memory (so nothing is written to disk), decrypts your key, checks it still works, makes the calls and exits.</li>
        <li><strong>It is used only as you chose</strong>: whose changes it reviews and how many a day. Who it reviews for, and whose key it is, are sealed into the encryption itself, so they can't be changed without your key being entered again.</li>
        <li><strong>You see what it does</strong>: above, whether it works, the reviews it has done, and which changes it reviewed. Only you see that list; the reviews themselves name you only if you tick the box to be named. You can pause or delete it here, or revoke it with its provider (the Anthropic Console, or the OpenAI dashboard), at any time.</li>
        <li><strong>What this can't protect against</strong>: someone who takes over this site could change this page to capture keys as they're typed, and someone with full control of the reviewer server could read a key while a review runs. Your spend limit caps what either could cost you.</li>
      </ul>
      <p>The code is public: <ExternalLink href={metaFile("Arena/web/src/keys/reviewer-key-encrypt.js")}>the encryption in your browser</ExternalLink>, <ExternalLink href={metaFile("Arena/backend/reviewer_keys.py")}>the Arena's side</ExternalLink>, and <ExternalLink href={metaFile("Reviewer/app/keyholder.py")}>the reviewer's</ExternalLink>.</p>
    </details>
  );
}

// The API keys someone gives the reviewer to use, encrypted in their browser.
export default function ReviewerKeys() {
  const { setNotice } = useArena();
  const { data, failed, reload } = useLoad("reviewer-keys", loadKeys);
  const change = async (action, body) => {
    try {
      await api(`/api/reviewer-keys/${action}`, body);
      await reload();
    } catch (error) {
      setNotice(error.message);
    }
  };
  const open = data?.setup.servers.length > 0;
  return (
    <section className="reviewer-keys" aria-labelledby="reviewer-keys-title">
      <h2 className="section-title" id="reviewer-keys-title">My reviewer keys</h2>
      <p className="reviewer-keys-lead">Every change to PhyslibFrontier is reviewed by AI: Claude, on an Anthropic API key, or GPT, on an OpenAI one. You can give the reviewer a key to use: on your own changes only, or on anyone's, up to a number of reviews a day you choose, billed to your account with that provider. What a review costs depends on the change and on the provider's prices; the spend limit you set with the provider is the most the key can ever cost you. A change is reviewed by one provider's model throughout: the one whose key reviewed it first. Each key below lists the changes it reviewed.</p>
      <ul className="key-list">
        {failed && !data && <EmptyItem>Your reviewer keys couldn't be loaded.</EmptyItem>}
        {data?.keys.map((key) => <KeyRow key={key.id} apiKey={key} maxDaily={data.setup.max_daily} onChange={change} />)}
        {data?.keys.length === 0 && <EmptyItem>You haven't added a reviewer key.</EmptyItem>}
      </ul>
      {data && !open && <p className="notice">Reviewer keys aren't open yet: no reviewer server is set up to receive them.</p>}
      {open && data.keys.length < data.setup.max_keys && <AddKey setup={data.setup} onAdded={reload} />}
      <HowKeysAreKept />
    </section>
  );
}
