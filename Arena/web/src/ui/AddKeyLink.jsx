import { useArena } from "../lib/arena.jsx";

const KEYS = "#mine/reviewer-keys";

// To the reviewer keys on the Profile page, which needs signing in first; signing in then goes
// there. Nothing on a read-only Arena, which has no Profile page.
export default function AddKeyLink() {
  const { state, askToSignIn } = useArena();
  if (!state.user && !state.sign_in) return null;
  const onAdd = (event) => {
    if (state.user) return;
    event.preventDefault();
    askToSignIn(KEYS);
  };
  return <a className="button button--secondary" href={KEYS} onClick={onAdd}>Add a reviewer key</a>;
}
