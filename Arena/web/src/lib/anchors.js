// Going to a place on a page: a link can name the page (its address) and an element's id on it.
// The page may still be loading, so the place waits until the page says it is ready.
let pending = null;

// Scrolls to an element, opening it first if it is folded away. Says whether it was there.
function open(id) {
  const target = document.getElementById(id);
  if (!target) return false;
  for (let box = target.closest("details"); box; box = box.parentElement?.closest("details")) box.open = true;
  target.scrollIntoView({ block: "start" });
  return true;
}

export function arrive() {
  if (pending && open(pending)) pending = null;
}

export function goTo(id) {
  pending = id;
  setTimeout(arrive, 50);   // once the address has changed and its page is shown
}
