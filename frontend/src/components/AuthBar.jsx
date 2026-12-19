import { useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { DEMO_ACCOUNTS, DEMO_PASSWORD, SHOW_DEMO } from "../lib/demo.js";
import { API_BASE } from "../lib/api.js";
import { Badge, Button, RoleBadge, Spinner, cx, inputCls } from "./ui.jsx";

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-7 w-7" fill="none">
        <rect width="32" height="32" rx="7" fill="#09090b" />
        <path d="M16 5l9 3.5v7c0 5.6-3.7 9.6-9 11.5-5.3-1.9-9-5.9-9-11.5v-7z" stroke="#34d399" strokeWidth="2.2" />
        <path d="M12 16l3 3 5-6" stroke="#34d399" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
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

  const submit = (e) => {
    e.preventDefault();
    loginWith(email.trim(), password);
  };

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-6 gap-y-3 px-5 py-3">
        <Logo />

        {user ? (
          <div className="flex flex-wrap items-center gap-2">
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
      </div>

      {SHOW_DEMO && (
        <div className="border-t border-zinc-900 bg-zinc-950">
          <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-2 px-5 py-2">
            <Badge tone="amber">LOCAL DEMO ACCOUNTS</Badge>
            <span className="text-[11px] text-zinc-600">seeded by seed_demo.py (password {DEMO_PASSWORD}) - switch identity in one click</span>
            <div className="flex flex-wrap gap-1.5">
              {DEMO_ACCOUNTS.map((a) => {
                const active = user?.email === a.email;
                return (
                  <button
                    key={a.email}
                    title={`${a.email} (${a.hint})`}
                    disabled={!!busy || active}
                    onClick={() => loginWith(a.email, DEMO_PASSWORD)}
                    className={cx(
                      "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition",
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
