import { useCallback, useState } from "react";

// State that a page finds again when the reader comes back to it, until the site is reloaded.
// Each key has its own value, so a new key starts from what was last kept for it.
const kept = new Map();

export function useSticky(key, initial) {
  const [, redraw] = useState(null);
  const set = useCallback((next) => {
    kept.set(key, next);
    redraw({});
  }, [key]);
  return [kept.has(key) ? kept.get(key) : initial, set];
}
