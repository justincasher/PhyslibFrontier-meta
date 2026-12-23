import { useMemo } from "react";
import { highlightLean } from "../lib/lean.js";

export default function LeanCode({ children, className = "code" }) {
  const pieces = useMemo(() => highlightLean(children), [children]);
  return (
    <pre className={`${className} lean-code`}>
      <code>{pieces.map(({ text, kind }, index) => (kind ? <span key={index} className={`lean-${kind}`}>{text}</span> : text))}</code>
    </pre>
  );
}
