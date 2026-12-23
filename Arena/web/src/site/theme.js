import { recall, remember } from "../lib/storage.js";

const KEY = "physlib-arena-theme";
export const isDark = () => document.documentElement.dataset.theme === "dark";

export function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

// The reader's own choice; the site is light until they make one.
export function applyRememberedTheme() {
  setTheme(recall(KEY) === "dark");
}

export function chooseTheme(dark) {
  setTheme(dark);
  remember(KEY, dark ? "dark" : "light");
}
