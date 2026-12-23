import { api } from "../../lib/api.js";
import { stageIcon } from "../../lib/changes.js";
import { useLoad } from "../../lib/useLoad.js";
import Icon from "../../ui/Icon.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import When from "../../ui/When.jsx";
import Panel from "./Panel.jsx";

function Change({ change }) {
  const facts = [change.author, change.patch_set > 1 && `patch set ${change.patch_set}`].filter(Boolean).join(" · ");
  return (
    <li className="goal-change">
      <div className="goal-change-head">
        <span className={`pill status-${change.status}`}><Icon name={stageIcon(change.status)} />{change.status_text}</span>
        <ExternalLink href={change.url}>{change.subject}</ExternalLink>
      </div>
      <p className="activity-meta">{facts} · <When at={change.updated} /></p>
    </li>
  );
}

// The changes made for a goal over the last 30 days, newest first.
export default function RecentWork({ kind, id }) {
  const { data, failed } = useLoad("activity", () => api("/api/activity"));
  const changes = (data?.changes || []).filter((change) => change[kind] === id).sort((a, b) => b.updated - a.updated).slice(0, 8);
  let words = null;
  if (!data) words = failed ? "The changes couldn't be loaded." : "Loading…";
  else if (!changes.length) words = `No changes for this ${kind} in the last 30 days.`;
  return (
    <Panel title={<>Recent work <a href="#workflow">All activity</a></>} titleId="goal-changes-title">
      <ul className="goal-changes">
        {words && <li className="muted">{words}</li>}
        {changes.map((change) => <Change key={change.number} change={change} />)}
      </ul>
    </Panel>
  );
}
