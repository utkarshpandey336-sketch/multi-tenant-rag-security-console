import { useSyncExternalStore } from "react";

// The theme lives on <html data-theme="..."> and in localStorage, NOT in React state, so
// switching identity or remounting a tab can never reset it. index.html applies the saved
// value before first paint; this module only reads/changes it afterwards.
export const THEME_KEY = "rag-console-theme"; // keep in sync with the inline script in index.html

const readSaved = () => {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : "dark"; // dark is the default
  } catch {
    return "dark"; // storage blocked (private mode etc.)
  }
};

const listeners = new Set();
export const getTheme = () => (document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");

function apply(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  listeners.forEach((fn) => fn());
}

export function setTheme(theme) {
  apply(theme);
  try { localStorage.setItem(THEME_KEY, theme); } catch { /* ignore: the choice still applies for this page view */ }
}
export const toggleTheme = () => setTheme(getTheme() === "light" ? "dark" : "light");

// Safety net if index.html's inline script didn't run (tests, unusual embeds).
if (typeof document !== "undefined" && !document.documentElement.hasAttribute("data-theme")) apply(readSaved());

function subscribe(onChange) {
  listeners.add(onChange);
  // Keep several open tabs in sync.
  const onStorage = (e) => { if (e.key === THEME_KEY) apply(readSaved()); };
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(onChange); window.removeEventListener("storage", onStorage); };
}

export function useTheme() {
  const theme = useSyncExternalStore(subscribe, getTheme, () => "dark");
  return { theme, setTheme, toggle: toggleTheme };
}
