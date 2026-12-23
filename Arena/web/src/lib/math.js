// Finds the maths written in LaTeX ($…$, $$…$$, \(…\), \[…\]) in a text.
const DELIMITERS = [
  { left: "$$", right: "$$", display: true },
  { left: "\\[", right: "\\]", display: true },
  { left: "\\(", right: "\\)", display: false },
  { left: "$", right: "$", display: false },
];

// Where the maths opened by a delimiter ends: its closing delimiter outside any {braces}.
function findEnd(text, from, right) {
  let depth = 0;
  for (let i = from; i < text.length; i += 1) {
    if (depth <= 0 && text.startsWith(right, i)) return i;
    if (text[i] === "\\") i += 1;
    else if (text[i] === "{") depth += 1;
    else if (text[i] === "}") depth -= 1;
  }
  return -1;
}

function splitParagraph(text) {
  const out = [];
  let plain = "";
  let i = 0;
  while (i < text.length) {
    const open = DELIMITERS.find(({ left }) => text.startsWith(left, i));
    const end = open ? findEnd(text, i + open.left.length, open.right) : -1;
    if (end < 0) {
      // An opening with no end is ordinary text, as is everything after it.
      if (open) return [...out, { text: plain + text.slice(i) }];
      plain += text[i];
      i += 1;
      continue;
    }
    if (plain) out.push({ text: plain });
    plain = "";
    out.push({ tex: text.slice(i + open.left.length, end), display: open.display });
    i = end + open.right.length;
  }
  if (plain) out.push({ text: plain });
  return out;
}

// The text as pieces: { text } or { tex, display }. Paragraphs are split apart first, so a
// stray $ only affects its own. "\\(" is Markdown's escape of "\(", which is what the author
// meant (but "\\[" stays: it is LaTeX's line break).
export function splitMath(text) {
  return text.replace(/\\\\([()])/g, "\\$1").split(/(?<=\n[ \t]*\n)/).flatMap(splitParagraph);
}
