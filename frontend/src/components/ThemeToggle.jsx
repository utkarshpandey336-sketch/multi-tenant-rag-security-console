import { useTheme } from "../lib/theme.js";
import { cx } from "./ui.jsx";

const Sun = () => (
  <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </svg>
);
const Moon = () => (
  <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
  </svg>
);

// The icon shows the mode you will SWITCH TO (sun while dark, moon while light); the
// accessible name and tooltip spell the action out.
export default function ThemeToggle({ withLabel = false, className }) {
  const { theme, toggle } = useTheme();
  const next = theme === "light" ? "dark" : "light";
  const label = `Switch to ${next} mode`;
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={label}
      title={label}
      className={cx(
        "inline-flex items-center gap-2 rounded-md border border-zinc-700 px-2.5 py-1.5 text-xs text-zinc-300 transition",
        "hover:border-zinc-500 hover:bg-zinc-800/60 hover:text-zinc-100",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60",
        className,
      )}
    >
      {theme === "light" ? <Moon /> : <Sun />}
      {withLabel && <span>{next === "dark" ? "Dark mode" : "Light mode"}</span>}
    </button>
  );
}
