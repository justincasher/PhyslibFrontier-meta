import MathText from "./MathText.jsx";

// A submission in a list: its title, a line about it, its text, and what can be done with it.
export default function Item({ title, meta, text, children }) {
  return (
    <li className="item">
      <h2 className="item-title">{title}</h2>
      <p className="item-meta muted"><span className="item-meta-text">{meta}</span></p>
      {text && <pre className="prose"><MathText>{text}</MathText></pre>}
      <div className="item-actions">{children}</div>
    </li>
  );
}

export function EmptyItem({ children }) {
  return <li className="item empty muted">{children}</li>;
}
