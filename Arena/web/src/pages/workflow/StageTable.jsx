import { useRef, useState } from "react";
import { useSticky } from "../../lib/useSticky.js";
import Pages from "../../ui/Pages.jsx";

const ROWS = 10;

function Row({ row, columns, details }) {
  const [open, setOpen] = useState(false);
  const toggle = () => setOpen(!open);
  return (
    <>
      <tr>{columns.map(({ head, name, cell }) => <td key={head} className={`cell-${name}`}>{cell(row, { open, toggle })}</td>)}</tr>
      {open && <tr className="stage-details"><td colSpan={columns.length}>{details(row)}</td></tr>}
    </>
  );
}

// One stage's table, ten rows a page, with the pages below it. `columns` are { head, name,
// cell }: a cell gets its row, and `open` and `toggle` for the row's `details` under it. `id` names
// what is listed, so that coming back finds the same page. `tools` go above it.
export default function StageTable({ id, label, columns, rows, rowKey, details, empty, tools, note }) {
  const [asked, setPage] = useSticky(`workflow.page.${id}`, 1);
  const top = useRef(null);
  const total = rows?.length || 0;
  const count = Math.ceil(total / ROWS);
  const page = Math.max(1, Math.min(asked, count));   // the list may have got shorter
  const first = (page - 1) * ROWS;
  const turnTo = (to) => {
    setPage(to);
    if (top.current.getBoundingClientRect().top < 0) top.current.scrollIntoView({ block: "start" });
  };
  return (
    <div className="stage-table" ref={top}>
      <div className="stage-tools">{tools}</div>
      {note && <p className="stage-about">{note}</p>}
      {total ? (
        <table aria-label={label}>
          <thead><tr>{columns.map(({ head, name, hidden }) => <th key={head} scope="col" className={`cell-${name}`}>{hidden ? <span className="sr-only">{head}</span> : head}</th>)}</tr></thead>
          <tbody>{rows.slice(first, first + ROWS).map((row) => <Row key={rowKey(row)} row={row} columns={columns} details={details} />)}</tbody>
        </table>
      ) : <p className="stage-empty">{rows ? empty : "Loading…"}</p>}
      <div className="stage-below">
        <p role="status">{total > 0 && `${first + 1}–${Math.min(first + ROWS, total)} of ${total}`}</p>
        <Pages label={`${label}: pages`} page={page} count={count} onChange={turnTo} />
      </div>
    </div>
  );
}
