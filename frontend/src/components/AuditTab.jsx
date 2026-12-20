import { Fragment, useState } from "react";
import * as api from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { formatTime, ms, num } from "../lib/format.js";
import { Badge, Banner, Button, Card, DeptBadge, Empty, RoleBadge, Spinner, cx, inputCls, useAsync } from "./ui.jsx";

const ROUTES = ["", "question", "action_request", "attack_attempt"];
const OUTCOMES = ["", "answered", "escalated", "refused", "action_pending", "action_denied", "error"];
const OUTCOME_TONE = { answered: "emerald", escalated: "amber", refused: "red", action_pending: "sky", action_denied: "orange", error: "red" };

const isAttack = (r) => r.route === "attack_attempt" || r.outcome === "refused";

function Ids({ ids, tone = "zinc" }) {
  if (!ids?.length) return <span className="text-zinc-600">none</span>;
  return <span className="flex flex-wrap gap-1">{ids.map((i) => <Badge key={i} tone={tone} mono>{i}</Badge>)}</span>;
}

function Detail({ r }) {
  const rows = [
    ["query", <span className="text-zinc-200">{r.query}</span>],
    ["rewritten_query", r.rewritten_query ? <span className="font-mono text-zinc-300">{r.rewritten_query}</span> : <span className="text-zinc-600">none</span>],
    ["route_taken", <span className="font-mono text-zinc-300">{r.route_taken || "-"}</span>],
    ["retry_count", <span className="font-mono">{r.retry_count}</span>],
    ["escalation_reason", r.escalation_reason || <span className="text-zinc-600">none</span>],
    ["action_id", r.action_id ? <Badge tone="sky" mono>{r.action_id}</Badge> : <span className="text-zinc-600">none</span>],
    ["retrieved_chunk_ids", <Ids ids={r.retrieved_chunk_ids} />],
    ["cited_chunk_ids", <Ids ids={r.cited_chunk_ids} tone="cyan" />],
    ["invalid_citation_ids", <Ids ids={r.invalid_citation_ids} tone="red" />],
    ["error", r.error ? <span className="text-red-300">{r.error}</span> : <span className="text-zinc-600">none</span>],
    ["user_id", <span className="font-mono text-zinc-400">{r.user_id}</span>],
    ["audit_id", <span className="font-mono text-zinc-400">{r.audit_id}</span>],
  ];
  return (
    <div className="grid gap-4 p-4 lg:grid-cols-[1fr_320px]">
      <dl className="grid grid-cols-[150px_1fr] gap-y-2 text-xs">
        {rows.map(([k, v]) => (<Fragment key={k}><dt className="text-zinc-500">{k}</dt><dd className="min-w-0 break-words">{v}</dd></Fragment>))}
      </dl>
      <div>
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">trace_steps</div>
        <ol className="space-y-1 text-[11px]">
          {(r.trace_steps || []).map((s, i) => (
            <li key={i} className="flex items-center justify-between rounded border border-zinc-800 bg-zinc-950/60 px-2 py-1">
              <span className="font-mono text-zinc-300">{i + 1}. {s.node}</span><span className="font-mono text-zinc-500">{ms(s.ms)}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

export function AuditTable({ items, onFilterUser }) {
  const [open, setOpen] = useState(null);
  if (!items.length) return <Empty>No audit records match these filters.</Empty>;
  const heads = ["Time", "User", "Role", "Dept", "Route", "Outcome", "Retrieved", "Cited", "Verified", "Latency", "Tokens"];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px]">
        <thead className="text-[10px] uppercase tracking-wider text-zinc-500">
          <tr><th className="w-6" />{heads.map((h) => <th key={h} className="whitespace-nowrap px-2.5 py-2 font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody>
          {items.map((r) => {
            const attack = isAttack(r);
            const expanded = open === r.audit_id;
            return (
              <Fragment key={r.audit_id}>
                <tr onClick={() => setOpen(expanded ? null : r.audit_id)}
                  className={cx("cursor-pointer border-t border-zinc-800/70 transition",
                    attack ? "bg-red-500/[0.07] hover:bg-red-500/10" : r.outcome === "error" ? "bg-amber-500/[0.06] hover:bg-amber-500/10" : "hover:bg-zinc-800/30")}>
                  <td className="pl-2 text-zinc-600">{expanded ? "v" : ">"}</td>
                  <td className="whitespace-nowrap px-2.5 py-2 text-xs text-zinc-400">{formatTime(r.created_at)}</td>
                  <td className="px-2.5 py-2">
                    <button onClick={(e) => { e.stopPropagation(); onFilterUser?.(r.user_id); }} title="Filter to this user"
                      className="font-mono text-xs text-zinc-200 hover:text-emerald-300">{r.user_email}</button>
                  </td>
                  <td className="px-2.5 py-2"><RoleBadge role={r.role} /></td>
                  <td className="px-2.5 py-2"><DeptBadge dept={r.department} /></td>
                  <td className="px-2.5 py-2">{r.route ? <Badge tone={attack ? "red" : "zinc"} mono>{r.route}</Badge> : <span className="text-zinc-600">-</span>}</td>
                  <td className="px-2.5 py-2"><Badge tone={OUTCOME_TONE[r.outcome] || "zinc"}>{r.outcome || "-"}</Badge></td>
                  <td className="px-2.5 py-2 font-mono tabular-nums text-zinc-400">{r.retrieved_chunk_ids?.length ?? 0}</td>
                  <td className="px-2.5 py-2 font-mono tabular-nums text-zinc-400">{r.cited_chunk_ids?.length ?? 0}</td>
                  <td className="px-2.5 py-2">
                    {r.citation_verified === true ? <Badge tone="emerald">yes</Badge>
                      : r.citation_verified === false ? <Badge tone="red">no</Badge>
                      : <span className="text-zinc-600" title="run never reached the verify step">n/a</span>}
                  </td>
                  <td className="whitespace-nowrap px-2.5 py-2 font-mono text-xs text-zinc-400">{ms(r.latency_ms)}</td>
                  <td className="px-2.5 py-2 font-mono text-xs tabular-nums text-zinc-400">{num(r.total_tokens)}</td>
                </tr>
                {expanded && (<tr className="border-t border-zinc-800/70 bg-zinc-950/60"><td colSpan={heads.length + 1}><Detail r={r} /></td></tr>)}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const sel = "rounded-md border border-(--input-border) bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200 outline-none focus:border-emerald-500/60";

export default function AuditTab() {
  const { user } = useAuth();
  const [f, setF] = useState({ route: "", outcome: "", verified: "", user_id: "" });
  const [userDraft, setUserDraft] = useState("");
  const [skip, setSkip] = useState(0);
  const limit = 25;

  const logs = useAsync(
    () => api.auditLogs({ route: f.route, outcome: f.outcome, verified: f.verified, user_id: f.user_id, limit, skip }),
    [f.route, f.outcome, f.verified, f.user_id, skip],
  );
  const set = (k, v) => { setSkip(0); setF((x) => ({ ...x, [k]: v })); };

  if (logs.error?.status === 403) {
    return (
      <Banner tone="amber" title="Access required">
        The audit log is limited to managers and admins. You are signed in as <Badge tone="zinc" mono>{user.role}</Badge>;
        switch to a manager or admin account to view it.
      </Banner>
    );
  }
  const total = logs.data?.total ?? 0;

  return (
    <div className="space-y-4">
      <Banner tone="zinc" title={user.role === "admin" ? "Admin view: every run in your tenant" : `Manager view: ${user.department} + general, excluding admin runs`}>
        One record per agent run, including attacks and action requests. Answer text and chunk text are intentionally never stored, only ids and metadata.
      </Banner>

      <Card bodyClass="flex flex-wrap items-end gap-3 !py-3">
        {[["route", ROUTES], ["outcome", OUTCOMES]].map(([k, opts]) => (
          <label key={k} className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">{k}
            <select className={`${sel} mt-1 block`} value={f[k]} onChange={(e) => set(k, e.target.value)}>
              {opts.map((o) => <option key={o} value={o}>{o || "any"}</option>)}
            </select>
          </label>
        ))}
        <label className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">citation verified
          <select className={`${sel} mt-1 block`} value={f.verified} onChange={(e) => set("verified", e.target.value)}>
            <option value="">any</option><option value="true">verified</option><option value="false">failed</option>
          </select>
        </label>
        <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); set("user_id", userDraft.trim()); }}>
          <label className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">user_id
            <input className={`${inputCls} mt-1 !w-64 !py-1.5 font-mono text-xs`} value={userDraft} onChange={(e) => setUserDraft(e.target.value)} placeholder="click a user in the table" />
          </label>
          <Button variant="ghost" type="submit" className="!py-1.5 text-xs">Apply</Button>
        </form>
        <div className="ml-auto flex items-center gap-3 text-xs text-zinc-500">
          {logs.loading && <Spinner />}
          <span className="font-mono">{total ? `${skip + 1}-${Math.min(skip + limit, total)} of ${total}` : "0 records"}</span>
          <Button variant="ghost" className="!px-2.5 !py-1 text-xs" disabled={skip === 0} onClick={() => setSkip(Math.max(0, skip - limit))}>Prev</Button>
          <Button variant="ghost" className="!px-2.5 !py-1 text-xs" disabled={skip + limit >= total} onClick={() => setSkip(skip + limit)}>Next</Button>
          <button onClick={logs.reload} className="hover:text-zinc-200">Refresh</button>
        </div>
      </Card>

      {logs.error && <Banner tone="red" title="Could not load the audit log">{logs.error.message}</Banner>}
      <Card bodyClass="!p-0">
        {logs.data && <AuditTable items={logs.data.items} onFilterUser={(id) => { setUserDraft(id); set("user_id", id); }} />}
        {!logs.data && logs.loading && <div className="flex items-center gap-2 p-4 text-sm text-zinc-500"><Spinner /> Loading...</div>}
      </Card>
    </div>
  );
}
