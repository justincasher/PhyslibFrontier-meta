// How a form on the Profile page is getting on: { text, bad }, or null for nothing to say.
export default function KeyStatus({ status }) {
  if (!status) return null;
  return <p className={`key-status${status.bad ? " key-status--bad" : ""}`} role="status">{status.text}</p>;
}
