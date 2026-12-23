import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import KeyStatus from "./KeyStatus.jsx";
import { PROVIDERS } from "./providers.jsx";

// Encrypts the key once for each reviewer server, so that only they can read it.
async function encryptFor(servers, apiKey, about) {
  // Loaded only here: the post-quantum encryption (keys/noble) is needed nowhere else.
  const encryption = await import("../../keys/reviewer-key-encrypt.js");
  if (!(await encryption.supported())) {
    throw new Error("This browser can't do the encryption (it needs X25519 in WebCrypto); try a current Chrome, Firefox or Safari.");
  }
  const sealed = await Promise.all(servers.map(async (server) => (
    [server.id, await encryption.encryptKey(server.encryption_key, apiKey, about)])));
  return Object.fromEntries(sealed);
}

function Choice({ legend, name, options, value, onChange }) {
  return (
    <fieldset className="key-field key-scope">
      <legend>{legend}</legend>
      {options.map(([option, label]) => (
        <label key={option}><input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)} /> {label}</label>
      ))}
    </fieldset>
  );
}

function KeyFields({ setup, provider, setProvider, scope, setScope }) {
  const { state: { user } } = useArena();
  const { name, steps, placeholder } = PROVIDERS[provider];
  return (
    <>
      <Choice legend="Whose API key it is" name="provider" value={provider} onChange={setProvider}
        options={Object.entries(PROVIDERS).map(([key, { label }]) => [key, label])} />
      <p className="key-step"><strong>First, make a key just for this, with a spend limit.</strong> {steps} enforces that limit, so it is the most the key can ever cost you, whatever happens here.</p>
      <label className="key-field">The API key{" "}
        <input name="key" type="password" autoComplete="off" spellCheck={false} placeholder={placeholder} aria-label={`The ${name} API key`} required />
      </label>
      <Choice legend="Which changes it reviews" name="scope" value={scope} onChange={setScope}
        options={[["own", "Only my changes"], ["anyone", "Anyone's changes"]]} />
      <label className="key-field">Reviews a day, at most{" "}
        <input name="daily_limit" type="number" min={1} max={setup.max_daily} step={1} defaultValue={10} required />
      </label>
      <label className="key-consent"><input name="consent" type="checkbox" required /> <span>{setup.consent[provider]?.[scope]}</span></label>
      <label className="key-consent"><input name="named" type="checkbox" /> <span>Name me as its contributor on the reviews it does (optional). Each review it does then ends "on a key from @{user.login}", on the change and on the Activity page. Otherwise it says "on a contributed key". You can change this later.</span></label>
    </>
  );
}

export default function AddKey({ setup, onAdded }) {
  const { state: { user } } = useArena();
  const [provider, setProvider] = useState("anthropic");
  const [scope, setScope] = useState("own");
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);

  const add = async (form) => {
    const { key, daily_limit: limit, consent, named } = form.elements;
    const apiKey = key.value.trim();
    const { name, pattern, placeholder } = PROVIDERS[provider];
    if (!pattern.test(apiKey)) throw new Error(`That doesn't look like an ${name} API key (${placeholder}).`);
    setStatus({ text: "Encrypting in your browser…" });
    const id = crypto.randomUUID();
    const ciphertexts = await encryptFor(setup.servers, apiKey, { id, owner: user.login, scope, provider });
    key.value = "";   // the key itself never goes further than this page
    await api("/api/reviewer-keys", {
      id, scope, provider, ciphertexts, hint: apiKey.slice(-4), daily_limit: Number(limit.value),
      consent: consent.checked, consent_version: setup.consent_version, named: named.checked,
    });
    consent.checked = false;
    named.checked = false;
  };
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      await add(event.currentTarget);
      setStatus({ text: "Added. The reviewer checks it the first time it uses it." });
      await onAdded();
    } catch (error) {
      setStatus({ text: error.message, bad: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="key-add">
      <summary className="button button--blue-dark">Add a key</summary>
      <form className="key-form" autoComplete="off" onSubmit={submit}>
        <KeyFields setup={setup} provider={provider} setProvider={setProvider} scope={scope} setScope={setScope} />
        <div className="key-actions"><button className="button button--blue-dark" type="submit" disabled={busy}>Encrypt and add</button></div>
        <KeyStatus status={status} />
      </form>
    </details>
  );
}
