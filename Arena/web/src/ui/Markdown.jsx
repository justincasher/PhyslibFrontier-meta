import { useMemo } from "react";
import { parseInline, parseMarkdown } from "../lib/markdown.js";
import LeanCode from "./LeanCode.jsx";
import MathText from "./MathText.jsx";
import { ExternalLink } from "./links.jsx";

function Piece({ piece, math }) {
  const words = math ? <MathText>{piece.text}</MathText> : piece.text;
  if (piece.type === "code") return <code>{piece.text}</code>;
  if (piece.type === "bold") return <strong>{piece.pieces.map((inner, index) => <Piece key={index} piece={inner} math={math} />)}</strong>;
  if (piece.type === "link") return <ExternalLink href={piece.href}>{words}</ExternalLink>;
  return words;
}

// One line of Markdown: text with `code`, **bold** and links. Maths is typeset only if asked for.
export function Inline({ children, base, math = false }) {
  return parseInline(children || "", base).map((piece, index) => <Piece key={index} piece={piece} math={math} />);
}

function List({ block, ...line }) {
  const Tag = block.ordered ? "ol" : "ul";
  return (
    <Tag className={`md-list${block.nested ? " md-sublist" : ""}`} start={block.start}>
      {block.items.map((item, index) => (
        <li key={index}>
          <Inline {...line}>{item.text}</Inline>
          {item.children.map((child, at) => (child.type === "list" ? <List key={at} block={child} {...line} />
            : <p key={at} className="md-item-paragraph"><Inline {...line}>{child.text}</Inline></p>))}
        </li>
      ))}
    </Tag>
  );
}

function Table({ rows, ...line }) {
  return (
    <table className="md-table">
      <tbody>
        {rows.map((cells, row) => {
          const Cell = row ? "td" : "th";
          return <tr key={row}>{cells.map((cell, index) => <Cell key={index}><Inline {...line}>{cell}</Inline></Cell>)}</tr>;
        })}
      </tbody>
    </table>
  );
}

function Block({ block, ...line }) {
  if (block.type === "code") {
    if (/^lean4?$/.test(block.language)) return <LeanCode className="md-code">{block.text}</LeanCode>;
    return <pre className="md-code"><code>{block.text}</code></pre>;
  }
  if (block.type === "table") return <Table rows={block.rows} {...line} />;
  if (block.type === "list") return <List block={block} {...line} />;
  const Tag = { heading: `h${block.level}`, quote: "blockquote", paragraph: "p" }[block.type];
  return <Tag><Inline {...line}>{block.text}</Inline></Tag>;
}

// A Markdown file. `base` is its own address, which its relative links start from.
export default function Markdown({ children, base, math = false }) {
  const blocks = useMemo(() => parseMarkdown(children || ""), [children]);
  return blocks.map((block, index) => <Block key={index} block={block} base={base} math={math} />);
}
