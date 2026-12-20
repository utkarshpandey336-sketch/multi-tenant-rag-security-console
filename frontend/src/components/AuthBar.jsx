import { useLayoutEffect, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { DEMO_ACCOUNTS, DEMO_PASSWORD, SHOW_DEMO } from "../lib/demo.js";
import { API_BASE } from "../lib/api.js";
import { Badge, Button, RoleBadge, Spinner, cx, inputCls } from "./ui.jsx";
import ThemeToggle from "./ThemeToggle.jsx";

function Logo() {
  return (
    <div className="flex shrink-0 items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-7 w-7" fill="none">
        <rect width="32" height="32" rx="7" className="fill-zinc-950" />
        <g className="stroke-emerald-400" strokeWidth="2.2">
          <path d="M16 5l9 3.5v7c0 5.6-3.7 9.6-9 11.5-5.3-1.9-9-5.9-9-11.5v-7z" />
          <path d="M12 16l3 3 5-6" strokeLinecap="round" strokeLinejoin="round" />
        </g>
      </svg>
      <div className="leading-tight">
        <div className="text-sm font-semibold tracking-tight text-zinc-100">RAG Security Console</div>
        <div className="font-mono text-[10px] text-zinc-500">{API_BASE}</div>
      </div>
    </div>
  );
}

export default function AuthBar() {
  const { user, busy, error, notice, loginWith, logout } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const headerRef = useRef(null);

  // Publish the sticky header's real height as --header-h (it grows when the demo row or the
  // notice row wraps). The evidence drawer uses it to sit below the header, not on top of it.
  useLayoutEffect(() => {
    const el = headerRef.current;
    const publish = () => document.documentElement.style.setProperty("--header-h", `${el.offsetHeight}px`);
    publish();
    const ro = new ResizeObserver(publish);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const submit = (e) => {
    e.preventDefault();
    loginWith(email.trim(), password);
  };

  return (
    <header ref={headerRef} className="sticky top-0 z-30 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-6 gap-y-3 px-5 py-3">
        <Logo />

        {user ? (
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="text-sm text-zinc-300">{user.full_name}</span>
            <span className="font-mono text-xs text-zinc-500">{user.email}</span>
            <Badge tone="emerald" mono title="tenant_id">tenant: {user.tenant_id}</Badge>
            <RoleBadge role={user.role} />
            <Badge tone="zinc" mono title="department">dept: {user.department}</Badge>
            <Button variant="ghost" className="!px-2.5 !py-1 text-xs" onClick={logout}>Sign out</Button>
          </div>
        ) : (
          <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
            <input className={cx(inputCls, "!w-52")} type="email" placeholder="email" autoComplete="username"
              value={email} onChange={(e) => setEmail(e.target.value)} required />
            <input className={cx(inputCls, "!w-40")} type="password" placeholder="password" autoComplete="current-password"
              value={password} onChange={(e) => setPassword(e.target.value)} required />
            <Button type="submit" disabled={!!busy}>
              {busy === email.trim() ? <Spinner /> : null} Sign in
            </Button>
          </form>
        )}

        <ThemeToggle className="ml-auto" />
      </div>

      {SHOW_DEMO && (
        <div className="border-t border-zinc-900 bg-zinc-950">
          {/* Two wrapping groups: the label/hint, and the buttons. The buttons group takes the
              rest of the line when it fits, otherwise it drops to its own full-width line and
              wraps inside itself, so no button (Globex Admin included) can run off the edge. */}
          <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-3 gap-y-2 px-5 py-2">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
              <Badge tone="amber" className="shrink-0 whitespace-nowrap">LOCAL DEMO ACCOUNTS</Badge>
              <span className="min-w-0 text-[11px] text-zinc-600">seeded by seed_demo.py (password {DEMO_PASSWORD}) - switch identity in one click</span>
            </div>
            <div className="flex min-w-0 flex-1 basis-[26rem] flex-wrap gap-1.5">
              {DEMO_ACCOUNTS.map((a) => {
                const active = user?.email === a.email;
                return (
                  <button
                    key={a.email}
                    title={`${a.email} (${a.hint})`}
                    disabled={!!busy || active}
                    onClick={() => loginWith(a.email, DEMO_PASSWORD)}
                    className={cx(
                      "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 py-1 text-xs transition",
                      active
                        ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-300"
                        : "border-zinc-800 text-zinc-400 hover:border-zinc-600 hover:text-zinc-200 disabled:opacity-50",
                    )}
                  >
                    {busy === a.email && <Spinner className="h-3 w-3" />}
                    {a.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {(error || notice) && (
        <div className={cx("border-t px-5 py-1.5 text-center text-xs", error ? "border-red-500/20 bg-red-500/5 text-red-300" : "border-amber-500/20 bg-amber-500/5 text-amber-300")}>
          {error || notice}
        </div>
      )}
    </header>
  );
}
