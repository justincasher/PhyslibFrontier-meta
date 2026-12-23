import { api } from "../../lib/api.js";
import { date, plural } from "../../lib/format.js";
import { useLoad } from "../../lib/useLoad.js";
import { STATES } from "../profile/KeyRow.jsx";
import { PROVIDERS } from "../profile/providers.jsx";
import Part, { DataTable } from "./Part.jsx";
import { Person } from "./People.jsx";

const HEADS = ["Person", "Provider", "Reviews", "Reviews a day", "Today", "In all", "Credited as", "State", "Added", "Last used"];
const sum = (keys, name) => keys.reduce((total, key) => total + key[name], 0);

function summary(keys) {
  const people = new Set(keys.map((key) => key.owner.toLowerCase())).size;
  return [`${plural(keys.length, "key")} from ${people} ${people === 1 ? "person" : "people"}`, `${keys.filter((key) => key.usable).length} usable now`,
          `${sum(keys, "reviews_today")} reviews today`, `${sum(keys, "total_reviews")} in all`].join(" · ");
}

function State({ apiKey }) {
  const words = apiKey.paused ? "Paused" : STATES[apiKey.state]?.[1] || apiKey.state;
  return <span className={`key-state-cell key-${apiKey.paused ? "paused" : apiKey.state}`} title={apiKey.message || undefined}>{words}</span>;
}

// Everyone's reviewer keys: whose, and how each was set up. The server never sends the keys themselves.
export default function AllKeys() {
  const { data, failed } = useLoad("all-keys", () => api("/api/reviewer-keys/all"));
  const rows = data?.keys.map((key, index) => ({
    key: index,
    cells: [<Person login={key.owner} />, PROVIDERS[key.provider]?.name || key.provider, key.scope === "own" ? "their own changes" : "anyone's changes",
      key.daily_limit, key.reviews_today, key.total_reviews, key.named ? `@${key.owner}` : "not named", <State apiKey={key} />,
      date(key.created_at), key.last_used ? date(key.last_used) : "never"],
  }));
  return (
    <Part title="Reviewer keys" count={rows?.length}
      note="Who has added an API key for the reviewers, and how they set it up. Only maintainers see this, and never the keys themselves. Each owner manages their own keys on their Profile page.">
      {rows?.length > 0 && <p className="muted section-note">{summary(data.keys)}</p>}
      <DataTable label="Reviewer keys" heads={HEADS} rows={rows}
        empty={failed ? "The reviewer keys couldn't be loaded." : data ? "No one has added a reviewer key yet." : "Loading…"} />
    </Part>
  );
}
