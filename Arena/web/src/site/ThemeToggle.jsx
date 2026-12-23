import { useState } from "react";
import { chooseTheme, isDark } from "./theme.js";

const Moon = <path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z" strokeLinecap="round" strokeLinejoin="round" />;
const Sun = (
  <>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" strokeLinecap="round" />
  </>
);

export default function ThemeToggle() {
  const [dark, setDark] = useState(isDark);
  const change = () => {
    chooseTheme(!dark);
    setDark(!dark);
  };
  return (
    <button className="arena-theme" type="button" aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} onClick={change}>
      <svg aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" viewBox="0 0 24 24">{dark ? Sun : Moon}</svg>
    </button>
  );
}
