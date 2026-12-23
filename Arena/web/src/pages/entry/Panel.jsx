import { useState } from "react";
import { recall, remember } from "../../lib/storage.js";

// A titled panel. With `hideKey` it can be hidden, and the choice is remembered in this
// browser, for every goal.
export default function Panel({ title, titleId, className = "", hideKey, children }) {
  const key = `arena.hidden.${hideKey}`;
  const [shown, setShown] = useState(() => !hideKey || recall(key) !== "1");
  const toggle = () => {
    setShown(!shown);
    remember(key, shown ? "1" : "0");
  };
  return (
    <section className={`goal-panel ${className}`.trim()} aria-labelledby={titleId}>
      <h2 id={titleId}>
        {title}
        {hideKey && (
          <button type="button" className="text-button panel-toggle" aria-expanded={shown} aria-controls={hideKey} onClick={toggle}>
            {shown ? "Hide" : "Show"}
          </button>
        )}
      </h2>
      {hideKey ? <div id={hideKey} hidden={!shown}>{children}</div> : children}
    </section>
  );
}
