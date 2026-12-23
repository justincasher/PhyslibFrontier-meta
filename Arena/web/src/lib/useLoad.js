import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useArena } from "./arena.jsx";

// The last answer for each key, so a page that was open before shows it at once while it asks again.
const answers = new Map();

// Loads what a page shows. `key` names it, and a new key loads again. Gives the data (null until
// it arrives), `reload`, and `failed`; a failure is also shown in the page's notice.
export function useLoad(key, load, { every } = {}) {
  const { setNotice } = useArena();
  const [result, setResult] = useState({ key, data: answers.get(key) ?? null, failed: false });
  const latest = useRef(load);
  useLayoutEffect(() => { latest.current = load; });

  const reload = useCallback(async (still = () => true) => {
    try {
      const data = await latest.current();
      answers.set(key, data);
      if (still()) setResult({ key, data, failed: false });
    } catch (error) {
      if (!still()) return;
      setNotice(error.message);
      setResult((last) => ({ key, data: last.key === key ? last.data : null, failed: true }));
    }
  }, [key, setNotice]);

  useEffect(() => {
    let live = true;
    const ask = () => reload(() => live);
    ask();
    const timer = every && setInterval(() => { if (!document.hidden) ask(); }, every);
    return () => { live = false; clearInterval(timer); };
  }, [reload, every]);

  const current = result.key === key;
  return { data: current ? result.data : answers.get(key) ?? null, failed: current && result.failed, reload: () => reload() };
}
