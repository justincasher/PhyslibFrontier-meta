import { useEffect, useRef, useState } from "react";

// Copies a text, and says so for a moment. Where the browser won't, the reader is told what to do.
export function useCopy(rest = 2000) {
  const [result, setResult] = useState(null);
  const timer = useRef(0);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async (text) => {
    let done = true;
    try { await navigator.clipboard.writeText(text); } catch { done = false; }
    setResult(done ? "copied" : "refused");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setResult(null), rest);
    return done;
  };
  return [result, copy];
}

export default function CopyButton({ text, className = "text-button copy" }) {
  const [result, copy] = useCopy();
  const words = { copied: "Copied", refused: "Select and copy" }[result] || "Copy";
  return <button className={className} type="button" onClick={() => copy(text)}>{words}</button>;
}

// Commands to run one after the other, each with its copy button.
export function CommandSteps({ commands }) {
  return (
    <ol className="run-writer-steps">
      {commands.map((command) => <li key={command}><code>{command}</code><CopyButton text={command} /></li>)}
    </ol>
  );
}
