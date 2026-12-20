import { useEffect, useState } from "react";

export const cx = (...parts) => parts.filter(Boolean).join(" ");

// Tailwind only generates classes it can see as whole strings, so tones are explicit maps.
const TONES = {
  zinc: "bg-zinc-800/80 text-zinc-300 ring-zinc-700",
  emerald: "bg-emerald-500/10 text-emerald-300 ring-emerald-500/30",
  red: "bg-red-500/10 text-red-300 ring-red-500/30",
  amber: "bg-amber-500/10 text-amber-300 ring-amber-500/30",
  sky: "bg-sky-500/10 text-sky-300 ring-sky-500/30",
  violet: "bg-violet-500/10 text-violet-300 ring-violet-500/30",
  cyan: "bg-cyan-500/10 text-cyan-300 ring-cyan-500/30",
  orange: "bg-orange-500/10 text-orange-300 ring-orange-500/30",
};
const BANNERS = {
  red: "border-red-500/30 bg-red-500/5 text-red-200",
  amber: "border-amber-500/30 bg-amber-500/5 text-amber-200",
  sky: "border-sky-500/30 bg-sky-500/5 text-sky-200",
  emerald: "border-emerald-500/30 bg-emerald-500/5 text-emerald-200",
  zinc: "border-zinc-700 bg-zinc-900/60 text-zinc-300",
};
const TEXT_TONES = { zinc: "text-zinc-100", emerald: "text-emerald-300", red: "text-red-300", amber: "text-amber-300", sky: "text-sky-300" };

export function Badge({ tone = "zinc", mono = false, className, children, title }) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset",
        TONES[tone] || TONES.zinc,
        mono && "font-mono",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Card({ title, right, children, className, bodyClass }) {
  return (
    <section className={cx("rounded-xl border border-zinc-800 bg-zinc-900/50", className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 border-b border-zinc-800 px-4 py-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">{title}</h3>
          {right}
        </header>
      )}
      <div className={cx("p-4", bodyClass)}>{children}</div>
    </section>
  );
}

export function Banner({ tone = "zinc", title, children, className }) {
  return (
    <div className={cx("rounded-lg border px-4 py-3 text-sm", BANNERS[tone], className)}>
      {title && <div className="mb-0.5 font-semibold">{title}</div>}
      <div className="text-[13px] leading-relaxed opacity-90">{children}</div>
    </div>
  );
}

export function Stat({ label, value, sub, tone = "zinc" }) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5">
      <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">{label}</div>
      <div className={cx("mt-0.5 font-mono text-xl tabular-nums", TEXT_TONES[tone] || TEXT_TONES.zinc)}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-zinc-500">{sub}</div>}
    </div>
  );
}

export function Spinner({ className }) {
  return (
    <svg className={cx("h-4 w-4 animate-spin", className)} viewBox="0 0 24 24" fill="none">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" opacity="0.2" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

const OUTCOMES = {
  answered: { tone: "emerald", label: "Answered" },
  escalated: { tone: "amber", label: "Escalated to human" },
  refused: { tone: "red", label: "Refused (attack)" },
  action_pending: { tone: "sky", label: "Awaiting approval" },
  action_denied: { tone: "orange", label: "Action denied" },
  error: { tone: "red", label: "Error" },
};
export function OutcomePill({ outcome }) {
  const o = OUTCOMES[outcome] || { tone: "zinc", label: outcome || "unknown" };
  return (
    <Badge tone={o.tone} className="px-2.5 py-1 text-xs">
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {o.label}
    </Badge>
  );
}

const ROLE_TONE = { admin: "violet", manager: "cyan", employee: "zinc" };
export const RoleBadge = ({ role }) => <Badge tone={ROLE_TONE[role] || "zinc"} mono>{role}</Badge>;
export const DeptBadge = ({ dept }) => <Badge tone="zinc" mono>{dept}</Badge>;

export function Empty({ children }) {
  return <div className="rounded-lg border border-dashed border-zinc-800 px-4 py-8 text-center text-sm text-zinc-500">{children}</div>;
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-zinc-500">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-zinc-600">{hint}</span>}
    </label>
  );
}

export const inputCls =
  "w-full rounded-md border border-(--input-border) bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder-zinc-600 outline-none transition focus:border-emerald-500/60 focus:ring-1 focus:ring-emerald-500/40 disabled:opacity-50";

const BTN = {
  primary: "bg-emerald-500 text-zinc-950 hover:bg-emerald-400 disabled:bg-zinc-800 disabled:text-zinc-500",
  ghost: "border border-zinc-700 text-zinc-300 hover:border-zinc-500 hover:bg-zinc-800/60 disabled:opacity-40",
  danger: "border border-red-500/40 text-red-300 hover:bg-red-500/10 disabled:opacity-40",
  success: "border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/10 disabled:opacity-40",
};
export function Button({ variant = "primary", className, ...props }) {
  return (
    <button
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed",
        BTN[variant],
        className,
      )}
      {...props}
    />
  );
}

// Elapsed seconds while `active` (drives the "agent running" indicator; no fake streaming).
export function useElapsed(active) {
  const [secs, setSecs] = useState(0);
  useEffect(() => {
    if (!active) return undefined;
    const start = Date.now();
    setSecs(0);
    const id = setInterval(() => setSecs(Math.floor((Date.now() - start) / 1000)), 250);
    return () => clearInterval(id);
  }, [active]);
  return secs;
}

// Generic async loader: { data, error, loading, reload }.
export function useAsync(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn().then(
      (data) => alive && setState({ data, error: null, loading: false }),
      (error) => alive && setState({ data: null, error, loading: false }),
    );
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}
