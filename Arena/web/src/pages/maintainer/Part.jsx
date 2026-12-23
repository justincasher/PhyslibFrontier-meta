// One part of the Maintainer page: its title, how many things are in it, and what they are.
export default function Part({ title, count, note, children }) {
  return (
    <section>
      <h2 className="section-title">{title}{count > 0 && <span className="section-count">{count}</span>}</h2>
      <p className="muted section-note">{note}</p>
      {children}
    </section>
  );
}

// A wide table, which scrolls sideways within the page. `rows` are { key, cells }.
export function DataTable({ label, heads, rows, empty }) {
  return (
    <div className="data-table" tabIndex={0} role="region" aria-label={label}>
      <table>
        <thead><tr>{heads.map((head) => <th key={head} scope="col">{head}</th>)}</tr></thead>
        <tbody>
          {rows?.map(({ key, cells }) => <tr key={key}>{cells.map((cell, index) => <td key={heads[index]}>{cell}</td>)}</tr>)}
          {!rows?.length && <tr><td colSpan={heads.length}>{empty}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
