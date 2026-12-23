import Icon from "./Icon.jsx";

// Narrows what the page lists as the reader types.
export default function SearchBox({ label, value, onChange }) {
  return (
    <form className="progress-search" role="search" aria-label={label} onSubmit={(event) => event.preventDefault()}>
      <Icon name="search" />
      <input type="search" maxLength={200} placeholder={label} aria-label={label} value={value} onChange={(event) => onChange(event.target.value)} />
    </form>
  );
}
