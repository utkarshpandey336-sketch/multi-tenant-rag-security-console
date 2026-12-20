import { useState } from "react";
import * as api from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { formatTime } from "../lib/format.js";
import { Badge, Banner, Button, Card, DeptBadge, Empty, Spinner, inputCls, useAsync } from "./ui.jsx";

export default function PendingQueue({ refreshKey }) {
  const { user } = useAuth();
  const canApprove = user.role === "admin" || user.role === "manager";
  const [notes, setNotes] = useState({});
  const [working, setWorking] = useState(null);
  const [rowMsg, setRowMsg] = useState({});     // action_id -> {tone, text}
  const [flash, setFlash] = useState(null);

  const list = useAsync(() => (canApprove ? api.pendingActions() : Promise.resolve([])), [refreshKey, canApprove]);

  if (!canApprove) {
    return (
      <Card title="Pending approvals">
        <Banner tone="zinc" title="Approvals are for managers and admins">
          You are signed in as <span className="font-mono">{user.role}</span>. Employees can't create or approve actions.
          Switch to a manager or admin to see the queue.
        </Banner>
      </Card>
    );
  }

  const act = async (a, decision) => {
    setWorking(a.action_id + decision);
    setRowMsg((m) => ({ ...m, [a.action_id]: null }));
    setFlash(null);
    try {
      await api.decideAction(a.action_id, decision, notes[a.action_id]);
      setFlash({ tone: "emerald", text: `Ticket ${a.action_id} ${decision}.` });
      list.reload();
    } catch (e) {
      const text =
        e.status === 403 ? e.message
        : e.status === 404 ? "Not found. It may belong to another tenant or no longer exist."
        : e.status === 409 ? `${e.message}. The queue was refreshed.`
        : e.message;
      setRowMsg((m) => ({ ...m, [a.action_id]: { tone: e.status === 409 ? "amber" : "red", text } }));
      if (e.status === 404 || e.status === 409) list.reload();
    } finally {
      setWorking(null);
    }
  };

  return (
    <Card
      title="Pending approvals"
      right={<button onClick={list.reload} className="text-xs text-zinc-500 hover:text-zinc-200">{list.loading ? "Refreshing..." : "Refresh"}</button>}
      bodyClass="space-y-3"
    >
      <div className="text-[11px] leading-relaxed text-zinc-500">
        {user.role === "admin" ? "As admin you see every pending action in your tenant." : `As manager you see actions from your department (${user.department}) and general.`}
      </div>
      {flash && <Banner tone={flash.tone}>{flash.text}</Banner>}
      {list.error && <Banner tone="red" title="Could not load the queue">{list.error.message}</Banner>}
      {list.loading && !list.data && <div className="flex items-center gap-2 text-sm text-zinc-500"><Spinner /> Loading...</div>}
      {list.data?.length === 0 && !list.loading && <Empty>Nothing waiting for approval.</Empty>}

      {list.data?.map((a) => {
        const mine = a.requested_by === user.user_id;
        return (
          <div key={a.action_id} className="rounded-lg border border-sky-500/20 bg-sky-500/[0.03] p-3">
            <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
              <Badge tone="sky" mono>{a.action_id}</Badge>
              <Badge tone="zinc" mono>{a.action_type}</Badge>
              <DeptBadge dept={a.department} />
              {mine && <Badge tone="amber">you requested this</Badge>}
            </div>
            <p className="text-sm text-zinc-200">{a.action_summary}</p>
            <div className="mt-1 text-[11px] text-zinc-500">by <span className="font-mono text-zinc-400">{a.requested_by_email}</span> &middot; {formatTime(a.created_at)}</div>
            {mine && <div className="mt-1 text-[11px] text-amber-400/80 light:text-amber-400">The server blocks self-approval by default; switch to another approver.</div>}
            <input className={`${inputCls} mt-2 !py-1.5 text-xs`} placeholder="Decision note (optional)" maxLength={500}
              value={notes[a.action_id] || ""} onChange={(e) => setNotes((n) => ({ ...n, [a.action_id]: e.target.value }))} />
            <div className="mt-2 flex gap-2">
              <Button variant="success" className="!py-1.5 text-xs" disabled={!!working} onClick={() => act(a, "approved")}>
                {working === a.action_id + "approved" && <Spinner className="h-3 w-3" />} Approve
              </Button>
              <Button variant="danger" className="!py-1.5 text-xs" disabled={!!working} onClick={() => act(a, "rejected")}>
                {working === a.action_id + "rejected" && <Spinner className="h-3 w-3" />} Reject
              </Button>
            </div>
            {rowMsg[a.action_id] && <Banner tone={rowMsg[a.action_id].tone} className="mt-2 !py-2">{rowMsg[a.action_id].text}</Banner>}
          </div>
        );
      })}
    </Card>
  );
}
