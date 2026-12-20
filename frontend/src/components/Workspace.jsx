import { useMemo, useState } from "react";
import * as api from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { EXAMPLE_PROMPTS } from "../lib/demo.js";
import { ms, num, splitCitations } from "../lib/format.js";
import { Badge, Banner, Button, Card, DeptBadge, OutcomePill, Spinner, Stat, cx, inputCls, useAsync, useElapsed } from "./ui.jsx";
import TraceView from "./TraceView.jsx";
import EvidenceDrawer from "./EvidenceDrawer.jsx";
import PendingQueue from "./PendingQueue.jsx";

// ---- answer text with clickable [chunk_id] badges
export function AnswerView({ answer, citationIds, onOpen }) {
  const parts = splitCitations(answer);
  return (
    <p className="whitespace-pre-wrap text-[15px] leading-7 text-zinc-100">
      {parts.map((p, i) =>
        p.type === "text" ? (
          <span key={i}>{p.value}</span>
        ) : (
          <span key={i} className="mx-0.5 inline-flex gap-1 align-baseline">
            {p.ids.map((id) =>
              citationIds.has(id) ? (
                <button key={id} onClick={() => onOpen(id)} title="Open evidence"
                  className="rounded border border-cyan-500/40 bg-cyan-500/10 px-1.5 font-mono text-[11px] text-cyan-300 transition hover:bg-cyan-500/20">
                  {id}
                </button>
              ) : (
                <span key={id} title="Not in the verified set" className="rounded border border-red-500/40 bg-red-500/10 px-1.5 font-mono text-[11px] text-red-300">{id}</span>
              ),
            )}
          </span>
        ),
      )}
    </p>
  );
}

// ---- HITL card for the run that just created (or was denied) an action
export function ActionCard({ res }) {
  if (res.action) {
    const a = res.action;
    return (
      <div className="rounded-xl border border-sky-500/30 bg-sky-500/[0.04] p-4">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-sky-300">Human approval required</span>
          <Badge tone="sky" mono>{a.action_id}</Badge>
          <Badge tone="sky">{a.status}</Badge>
          <Badge tone="zinc" mono>{a.action_type}</Badge>
          <DeptBadge dept={a.department} />
        </div>
        <p className="text-sm text-zinc-200">{a.summary}</p>
        <p className="mt-2 text-xs leading-relaxed text-zinc-500">
          Nothing has happened yet. An admin, or a manager in the <span className="font-mono">{a.department}</span> department,
          must approve it. You can't approve your own request, so switch accounts and open the queue on the right.
        </p>
      </div>
    );
  }
  if (res.outcome === "action_denied") {
    return <Banner tone="amber" title="Action not permitted">Only managers and admins can request actions. No ticket was created.</Banner>;
  }
  return null;
}

export function RunView({ res, docsById, onOpen, citationIds }) {
  const verified = res.citation_verified;
  const refused = res.outcome === "refused";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <OutcomePill outcome={res.outcome} />
        <Badge tone={refused ? "red" : "zinc"} mono>route: {res.route}</Badge>
        {verified === true && <Badge tone="emerald">citations verified</Badge>}
        {verified === false && <Badge tone="red">citation check failed</Badge>}
        {verified === null && <Badge tone="zinc">no citation check on this route</Badge>}
        <Badge tone="zinc" mono title="audit record id">audit {res.audit_id.slice(0, 8)}</Badge>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="Latency" value={ms(res.latency_ms)} />
        <Stat label="Tokens" value={num(res.total_tokens)} />
        <Stat label="Failed grades" value={res.retry_count} tone={res.retry_count > 0 ? "amber" : "zinc"} sub="rewrite loops used" />
        <Stat label="Citations" value={res.citations.length} tone={res.citations.length ? "emerald" : "zinc"} />
      </div>

      {res.rewritten_query && (
        <div className="text-xs text-zinc-500">Final search query: <span className="font-mono text-zinc-300">{res.rewritten_query}</span></div>
      )}

      <Card title="Answer" className={cx(refused && "border-red-500/30")}>
        {refused ? (
          <p className="text-[15px] leading-7 text-red-200">{res.answer}</p>
        ) : (
          <AnswerView answer={res.answer} citationIds={citationIds} onOpen={onOpen} />
        )}
        {res.citations.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-zinc-800 pt-3 text-xs text-zinc-500">
            Sources:
            {[...new Set(res.citations.map((c) => c.filename))].map((f) => (
              <span key={f} className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-zinc-300">{f}</span>
            ))}
          </div>
        )}
      </Card>

      <ActionCard res={res} />

      <Card title="Agent execution trace">
        <TraceView trace={res.trace} retryCount={res.retry_count} onOpen={onOpen} openable={citationIds} />
      </Card>
    </div>
  );
}

export default function Workspace() {
  const { user } = useAuth();
  const [query, setQuery] = useState("");
  const [running, setRunning] = useState(false);
  const [runs, setRuns] = useState([]);        // newest first: { query, res }
  const [sel, setSel] = useState(0);
  const [error, setError] = useState(null);
  const [evidenceId, setEvidenceId] = useState(null);
  const [queueKey, setQueueKey] = useState(0);
  const elapsed = useElapsed(running);

  // allowed_roles isn't in the chat response; join it from the document list (best effort).
  const docs = useAsync(() => api.listDocs().catch(() => []), []);
  const docsById = useMemo(() => new Map((docs.data || []).map((d) => [d.doc_id, d])), [docs.data]);

  const current = runs[sel]?.res;
  const citationIds = useMemo(() => new Set((current?.citations || []).map((c) => c.chunk_id)), [current]);
  const uncitedIds = useMemo(() => {
    const lastRetrieve = [...(current?.trace || [])].reverse().find((s) => s.node === "retrieve");
    return (lastRetrieve?.detail?.chunk_ids || []).filter((id) => !citationIds.has(id));
  }, [current, citationIds]);

  const submit = async (e) => {
    e?.preventDefault();
    const q = query.trim();
    if (q.length < 2 || running) return;
    setRunning(true);
    setError(null);
    setEvidenceId(null);
    try {
      const res = await api.chatQuery(q);
      setRuns((r) => [{ query: q, res }, ...r]);
      setSel(0);
      if (res.action) setQueueKey((k) => k + 1); // a new ticket exists: refresh the queue
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="space-y-4">
        <Card title="Ask the agent">
          <form onSubmit={submit} className="space-y-3">
            <textarea
              className={cx(inputCls, "min-h-[84px] resize-y font-sans text-[15px]")}
              placeholder="Ask about policies, reports, runbooks... or request a ticket"
              value={query} maxLength={1000} disabled={running}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e); }}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" disabled={running || query.trim().length < 2}>
                {running ? <Spinner /> : null} {running ? "Agent running" : "Run agent"}
              </Button>
              <span className="text-[11px] text-zinc-600">Ctrl+Enter to send</span>
              <div className="ml-auto flex flex-wrap gap-1.5">
                {EXAMPLE_PROMPTS.map((p) => (
                  <button key={p.label} type="button" disabled={running} onClick={() => setQuery(p.text)}
                    className="rounded-md border border-zinc-800 px-2 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200 disabled:opacity-40">
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
          </form>
        </Card>

        {running && (
          <div className="flex items-center gap-3 rounded-xl border border-emerald-500/20 bg-emerald-500/[0.04] px-4 py-3">
            <span className="pulse-dot h-2 w-2 rounded-full bg-emerald-400" />
            <div className="text-sm text-emerald-200">
              Waiting for the agent... <span className="font-mono tabular-nums">{elapsed}s</span>
              <div className="text-[11px] text-emerald-200/60 light:text-emerald-200">
                Runs make several LLM calls and free-tier pacing can stretch that to a minute or more. The trace appears when it finishes.
              </div>
            </div>
          </div>
        )}

        {error && (
          <Banner tone="red" title={error.status === 504 || /timed out/i.test(error.message) ? "The run timed out" : "Request failed"}>
            {error.message}
          </Banner>
        )}

        {runs.length > 1 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
            Runs this session:
            {runs.map((r, i) => (
              <button key={r.res.audit_id} onClick={() => { setSel(i); setEvidenceId(null); }}
                className={cx("max-w-[220px] truncate rounded border px-2 py-0.5", i === sel ? "border-emerald-500/50 text-emerald-300" : "border-zinc-800 hover:border-zinc-600")}>
                {r.query}
              </button>
            ))}
          </div>
        )}

        {current ? (
          <>
            <div className="rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-2.5 text-sm text-zinc-300">
              <span className="mr-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">You asked</span>{runs[sel].query}
            </div>
            <RunView res={current} docsById={docsById} citationIds={citationIds} onOpen={setEvidenceId} />
          </>
        ) : (
          !running && (
            <div className="rounded-xl border border-dashed border-zinc-800 px-6 py-14 text-center text-sm text-zinc-500">
              Pick an example or type a question. Each run shows the full agent trace, token usage and verified citations.
              <div className="mt-1 text-[11px] text-zinc-600">Signed in as {user.email}: answers only draw on documents this identity may read.</div>
            </div>
          )
        )}
      </div>

      <div className="space-y-4">
        <PendingQueue refreshKey={queueKey} />
      </div>

      {evidenceId && current && (
        <EvidenceDrawer
          citations={current.citations} selectedId={evidenceId} onSelect={setEvidenceId}
          onClose={() => setEvidenceId(null)} docsById={docsById} uncitedIds={uncitedIds}
        />
      )}
    </div>
  );
}
