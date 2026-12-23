import { useEffect, useRef } from "react";

// A dialog over the page. The cross, Escape and `open` turning false all close it. It opens with
// the field marked data-first-field focused, if there is one.
export default function Dialog({ id, open, onClose, title, titleId, closeLabel, children, ...rest }) {
  const dialog = useRef(null);
  useEffect(() => {
    if (open && !dialog.current.open) {
      dialog.current.showModal();
      dialog.current.querySelector("[data-first-field]")?.focus();
    }
    if (!open && dialog.current.open) dialog.current.close();
  }, [open]);
  return (
    <dialog id={id} ref={dialog} aria-labelledby={titleId} onClose={() => open && onClose()} {...rest}>
      <div className="dialog-heading">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="text-button" aria-label={closeLabel} onClick={onClose}>✕</button>
      </div>
      {children}
    </dialog>
  );
}
