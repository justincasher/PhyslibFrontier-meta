import { LineIcon } from "./Icon.jsx";
import { pageNumbers } from "./pageNumbers.js";

// The pages of a long table: back, 1 2 3 …, and forward. Nothing when there is only one page.
export default function Pages({ label, page, count, onChange }) {
  if (count < 2) return null;
  const step = (to, words, icon) => (
    <button type="button" aria-label={words} disabled={to < 1 || to > count} onClick={() => onChange(to)}><LineIcon name={icon} size={16} /></button>
  );
  return (
    <nav className="pages" aria-label={label}>
      {step(page - 1, "Previous page", "back")}
      {pageNumbers(page, count).map((number, index) => (number === null
        ? <span key={`gap-${index}`} aria-hidden="true">…</span>
        : <button key={number} type="button" aria-label={`Page ${number}`} aria-current={number === page ? "page" : undefined} onClick={() => onChange(number)}>{number}</button>))}
      {step(page + 1, "Next page", "forward")}
    </nav>
  );
}
