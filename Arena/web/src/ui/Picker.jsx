import { useEffect, useId, useRef, useState } from "react";
import Icon, { LineIcon } from "./Icon.jsx";

const MOVES = {
  ArrowDown: (at, last) => Math.min(at + 1, last), ArrowUp: (at) => Math.max(at - 1, 0),
  Home: () => 0, End: (at, last) => last,
};

// The open list. It has the focus, and says which option the arrow keys are on. Only a pointer that
// moves chooses an option: the list may open under one that is resting.
function Options({ id, label, options, value, onPick, onClose }) {
  const list = useRef(null);
  const [at, setAt] = useState(() => options.findIndex((option) => option.name === value));
  useEffect(() => list.current.focus({ preventScroll: true }), []);

  const onKeyDown = (event) => {
    if (event.key === "Tab") return;
    event.preventDefault();
    if (MOVES[event.key]) setAt(MOVES[event.key](at, options.length - 1));
    else if (event.key === "Enter" || event.key === " ") onPick(options[at].name);
    else if (event.key === "Escape") onClose();
    else if (event.key.length === 1) {   // a letter goes to the next option that starts with it
      const next = [...options.keys()].map((step) => (at + 1 + step) % options.length)
        .find((index) => options[index].label.toLowerCase().startsWith(event.key.toLowerCase()));
      if (next !== undefined) setAt(next);
    }
  };
  return (
    <ul className="picker-list" id={id} role="listbox" aria-label={label} tabIndex={-1} ref={list}
      aria-activedescendant={`${id}-${at}`} onKeyDown={onKeyDown}>
      {options.map((option, index) => (
        <li key={option.name} id={`${id}-${index}`} role="option" aria-selected={option.name === value} data-active={index === at || undefined}
          onMouseMove={(event) => (event.movementX || event.movementY) && setAt(index)} onClick={() => onPick(option.name)}>
          <span>{option.label}</span>{option.name === value && <Icon name="check" />}
        </li>
      ))}
    </ul>
  );
}

// A choice of one from a few, in a panel like the header's menus. `options` are { name, label }.
export default function Picker({ label, options, value, onChange }) {
  const [open, setOpen] = useState(false);
  const button = useRef(null);
  const id = useId();
  const close = () => {
    setOpen(false);
    button.current.focus({ preventScroll: true });
  };
  const pick = (name) => {
    onChange(name);
    close();
  };
  const onButtonKey = (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    setOpen(true);
  };
  const chosen = options.find((option) => option.name === value).label;
  return (
    <span className="picker" onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setOpen(false)}>
      <button type="button" className="picker-button" ref={button} aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? id : undefined}
        aria-label={`${label}: ${chosen}`} onClick={() => setOpen(!open)} onKeyDown={onButtonKey}>
        {chosen}<LineIcon name="forward" size={18} />
      </button>
      {open && <Options id={id} label={label} options={options} value={value} onPick={pick} onClose={close} />}
    </span>
  );
}
