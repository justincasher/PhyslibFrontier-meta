// A small Markdown reader for the handbooks, questions and evidence: headings, paragraphs, lists,
// tables, quotes, code, **bold**, `code`, links and maths. It gives plain data, which
// ui/Markdown.jsx shows; nothing in a file is ever treated as HTML.

const FENCE = /^\s*```/;
const HEADING = /^(#{1,6})\s+(.*)$/;
const TABLE = /^\s*\|/;
const ITEM = /^(\s*)([-*]|\d+\.)\s+(.*)$/;
const ORDERED = /^\s*\d+\./;
const INDENTED = /^\s{2,}\S/;
const HTML_ANCHOR = /^\s*<[^>]+>\s*(<\/[^>]+>)?\s*$/;
const NEW_BLOCK = /^(#{1,6}\s|```|\s*\||\s*([-*]|\d+\.)\s|>|\s*<)/;
const INLINE = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)|(\$\$[^$]+\$\$|\$[^$\n]+\$)/g;

function linkPiece(label, target, base) {
  if (target.startsWith("#")) return { type: "text", text: label };   // a link within the page on GitHub
  let href = null;
  try { href = new URL(target, base).href; } catch { /* not an address */ }
  return href && /^https?:/.test(href) ? { type: "link", text: label, href } : { type: "text", text: label };
}

// A line's pieces: text, code, bold (which can hold the others), links and maths.
export function parseInline(text, base) {
  const out = [];
  let at = 0;
  for (const match of text.matchAll(INLINE)) {
    const [whole, code, bold, label, target, math] = match;
    if (match.index > at) out.push({ type: "text", text: text.slice(at, match.index) });
    if (math !== undefined) out.push({ type: "text", text: math });
    else if (code !== undefined) out.push({ type: "code", text: code });
    else if (bold !== undefined) out.push({ type: "bold", pieces: parseInline(bold, base) });
    else out.push(linkPiece(label, target, base));
    at = match.index + whole.length;
  }
  if (at < text.length) out.push({ type: "text", text: text.slice(at) });
  return out;
}

// Each reader below takes the lines and where its block starts, and gives [block, where it ends].

function readCode(lines, start) {
  const language = lines[start].trim().slice(3).trim().toLowerCase();
  let end = start + 1;
  while (end < lines.length && !FENCE.test(lines[end])) end += 1;
  return [{ type: "code", language, text: lines.slice(start + 1, end).join("\n") }, end + 1];
}

function readTable(lines, start) {
  const rows = [];
  let i = start;
  for (; i < lines.length && TABLE.test(lines[i]); i += 1) {
    const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
    if (!cells.every((cell) => /^:?-{2,}:?$/.test(cell))) rows.push(cells);
  }
  return [{ type: "table", rows }, i];
}

function readQuote(lines, start) {
  let end = start;
  while (end < lines.length && lines[end].startsWith(">")) end += 1;
  return [{ type: "quote", text: lines.slice(start, end).map((line) => line.replace(/^>\s?/, "")).join(" ") }, end];
}

function readParagraph(lines, start) {
  let end = start;
  while (end < lines.length && lines[end].trim() && !NEW_BLOCK.test(lines[end])) end += 1;
  end = Math.max(end, start + 1);
  return [{ type: "paragraph", text: lines.slice(start, end).map((line) => line.trim()).join(" ") }, end];
}

function newList(marker) {
  const ordered = /^\d+\./.test(marker);
  return { type: "list", ordered, start: ordered ? Number(marker.slice(0, -1)) : undefined, items: [] };
}

// Whether a list goes on after the blank line at `at`: with an indented line, or another item of it.
function continuesAfter(lines, at, ordered) {
  const next = lines[at + 1];
  if (lines[at].trim() || next === undefined) return false;
  if (INDENTED.test(next)) return true;
  return ITEM.test(next) && (/^\s/.test(next) || ORDERED.test(next) === ordered);
}

// An item indented further than the list's own goes in a list inside the item before it.
function addNested(parent, marker, item, afterBlank) {
  let list = parent.children[parent.children.length - 1];
  if (afterBlank || list?.type !== "list" || list.ordered !== /^\d+\./.test(marker)) {
    list = { ...newList(marker), nested: true };
    parent.children.push(list);
  }
  list.items.push(item);
}

// A wrapped line goes on the item it wraps; after a blank line, an indented paragraph goes on
// the top-level item.
function readList(lines, start) {
  const [, { length: indent }, firstMarker] = lines[start].match(ITEM);
  const list = newList(firstMarker);
  let last = null;
  let afterBlank = false;
  let i = start;
  for (; i < lines.length; i += 1) {
    const line = lines[i];
    if (!ITEM.test(line) && !INDENTED.test(line) && !continuesAfter(lines, i, list.ordered)) break;
    if (!line.trim()) {
      afterBlank = true;
      continue;
    }
    const match = line.match(ITEM);
    const parent = list.items[list.items.length - 1];
    if (match) {
      last = { text: match[3], children: [] };
      if (match[1].length > indent && parent) addNested(parent, match[2], last, afterBlank);
      else list.items.push(last);
    } else if (afterBlank && parent) {
      last = { type: "paragraph", text: line.trim() };
      parent.children.push(last);
    } else {
      last.text += ` ${line.trim()}`;
    }
    afterBlank = false;
  }
  return [list, i];
}

export function parseMarkdown(text) {
  const lines = text.replace(/\r/g, "").split("\n");
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim() || HTML_ANCHOR.test(line)) {
      i += 1;
      continue;
    }
    const heading = line.match(HEADING);
    let block;
    if (heading) [block, i] = [{ type: "heading", level: Math.min(heading[1].length + 1, 6), text: heading[2] }, i + 1];
    else if (FENCE.test(line)) [block, i] = readCode(lines, i);
    else if (TABLE.test(line)) [block, i] = readTable(lines, i);
    else if (ITEM.test(line)) [block, i] = readList(lines, i);
    else if (line.startsWith(">")) [block, i] = readQuote(lines, i);
    else [block, i] = readParagraph(lines, i);
    blocks.push(block);
  }
  return blocks;
}
