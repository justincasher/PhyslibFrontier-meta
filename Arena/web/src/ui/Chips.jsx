// A choice shown as a chip: a radio button (one of several) or a checkbox (any of them).
export function ChoiceChip({ type, name, value, label = value, ...rest }) {
  return (
    <label className="proposal-chip" data-plain={type === "radio" || undefined}>
      <input type={type} name={name} value={value} {...rest} />
      <span className="filter-chip">{label}</span>
    </label>
  );
}

// A group of chips under its heading.
export function ChipField({ legend, className = "proposal-facet", children, after }) {
  return (
    <fieldset className={className}>
      <legend>{legend}</legend>
      <div className="site-filter-bar"><div className="site-filter-row">{children}</div></div>
      {after}
    </fieldset>
  );
}
