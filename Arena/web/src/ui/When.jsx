import { ago } from "../lib/format.js";

// How long ago something happened, with the exact time on pointing at it.
export default function When({ at }) {
  const time = new Date(at * 1000);
  return <time className="when" dateTime={time.toISOString()} title={time.toLocaleString()}>{ago(at)}</time>;
}
