import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { useRoute } from "./route.js";

// What every page shares: who is signed in and what this Arena allows (`state`), the notice at
// the top of the page, the sign-in dialog, and which page is open.
const ArenaContext = createContext(null);
export const useArena = () => useContext(ArenaContext);

const SIGNED_OUT = { user: null, submissions_open: false, sign_in: false };

export function ArenaProvider({ children }) {
  const [state, setState] = useState(SIGNED_OUT);
  const [ready, setReady] = useState(false);
  const [notice, setNotice] = useState("");
  // Where signing in comes back to, while its dialog is open; null while it is closed.
  const [signIn, setSignIn] = useState(null);
  const carried = useRef("");

  // A notice belongs to the page it was given on, unless it is carried over to the next.
  const route = useRoute(useCallback(() => {
    setNotice(carried.current);
    carried.current = "";
  }, []));
  const carryNotice = useCallback((text) => { carried.current = text; }, []);
  const askToSignIn = useCallback((back) => setSignIn(back || window.location.hash || "#goals"), []);
  const closeSignIn = useCallback(() => setSignIn(null), []);

  useEffect(() => {
    api("/api/state").then(setState, (error) => setNotice(error.message)).finally(() => setReady(true));
  }, []);

  // For a maintainer: how many things wait for one, once a page has looked again.
  const setWaiting = useCallback((waiting) => setState((now) => ({ ...now, waiting })), []);

  const value = useMemo(() => ({ state, setWaiting, ready, route, notice, setNotice, carryNotice, signIn, askToSignIn, closeSignIn }),
    [state, setWaiting, ready, route, notice, carryNotice, signIn, askToSignIn, closeSignIn]);
  return <ArenaContext value={value}>{children}</ArenaContext>;
}

// Links to the Core server and the library's mirror, as this Arena's server knows them.
export function useCoreLinks() {
  const { state } = useArena();
  const known = (href, usual) => (/^https?:\/\//.test(href || "") ? href : usual);
  const core = known(state.core_url, "https://frontier.physlib.io/");
  return {
    core,
    mirror: known(state.mirror_url, "https://github.com/physlib-community/PhyslibFrontier_mirror"),
    // The library's files, in the Core's code browser (gitiles).
    code: new URL("plugins/gitiles/PhyslibFrontier/+/refs/heads/main/", core).href,
  };
}
