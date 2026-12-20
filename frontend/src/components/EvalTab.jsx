import { useState } from "react";
import * as api from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { fmt, formatTime, num, pct, signed } from "../lib/format.js";
import { Badge, Banner, Card, Empty, Spinner, Stat, cx, useAsync } from "./ui.jsx";

const suiteOf = (data, name) => data?.results?.find((s) => s.suite === name);
const KS = ["recall@1", "recall@3", "recall@5", "recall@10"];
const cap = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);

const Th = ({ children, className }) => <th className={cx("whitespace-nowrap px-3 py-2 font-semibold", className)}>{children}</th>;
const Td = ({ children, className }) => <td className={cx("px-3 py-2", className)}>{children}</td>;
const THEAD = "text-[10px] uppercase tracking-wider text-zinc-500";

// ------------------------------------------------------------------ run metadata
function RunMeta({ data }) {
  const run = data.run || {};
  const env = run.environment || {};
  const corpus = run.corpus || {};
  const before = run.live_collection_before || {};
  return (
    <Card title="Run metadata" bodyClass="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="emerald" mono>run {run.run_id}</Badge>
        <Badge tone="zinc">{formatTime(run.generated_at)}</Badge>
        <Badge tone="zinc" mono>{run.duration_seconds}s</Badge>
        <Badge tone="zinc">qdrant: {run.qdrant}</Badge>
        <Badge tone={run.llm_checks_ran ? "emerald" : "amber"}>{run.llm_checks_ran ? "LLM checks ran" : "no LLM calls"}</Badge>
        {run.live_collection_unchanged === true && <Badge tone="emerald">live collection unchanged</Badge>}
        {run.live_collection_unchanged === false && <Badge tone="red">live collection CHANGED during run</Badge>}
      </div>
      <dl className="grid gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2 lg:grid-cols-3">
        {[
          ["corpus", `${corpus.documents ?? "-"} documents, ${corpus.tenants ?? "-"} tenants, ${corpus.users ?? "-"} users`],
          ["live collection", before.exists ? `${before.name}: ${before.points_total} points` + (before.points_by_seed_tenant ? ` (${Object.entries(before.points_by_seed_tenant).map(([k, v]) => `${k}=${v}`).join(", ")})` : "") : "not present"],
          ["temp collections", `${run.temp_collections_created ?? "-"} created and removed`],
          ["dense model", env.dense_model], ["sparse model", env.sparse_model],
          ["python / qdrant-client / fastembed", `${env.python} / ${env.qdrant_client} / ${env.fastembed}`],
        ].map(([k, v]) => (
          <div key={k} className="flex gap-2"><dt className="shrink-0 text-zinc-500">{k}</dt><dd className="min-w-0 break-words font-mono text-zinc-300">{v}</dd></div>
        ))}
      </dl>
    </Card>
  );
}

// ------------------------------------------------------------------ retrieval
function ModePanel({ title, tone, m, other }) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="mb-3 flex items-center justify-between">
        <h4 className="text-sm font-semibold text-zinc-100">{title}</h4>
        <Badge tone={tone}>{m?.queries} queries</Badge>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {[...KS, "mrr"].map((k) => (
          <Stat key={k} label={k === "mrr" ? "MRR" : k.replace("recall", "R")} value={fmt(m?.[k], 4)}
            tone={m && other && m[k] > other[k] ? "emerald" : "zinc"} />
        ))}
      </div>
    </div>
  );
}

function RankCell({ v }) {
  if (v == null) return <Badge tone="red">miss</Badge>;
  return <span className={cx("font-mono", v === 1 ? "text-zinc-400" : "text-amber-300")}>{v}</span>;
}

function Retrieval({ suite, chunking }) {
  const [showAll, setShowAll] = useState(false);
  if (!suite) return null;
  const { dense_only: dense, hybrid } = suite.metrics || {};
  const p = suite.paired_comparison || {};
  const tie = p.ci_excludes_zero === false;
  const rows = suite.per_query || [];
  const inf = Infinity;
  const shown = rows.filter((r) => showAll || r.dense_first_rank !== 1 || r.hybrid_first_rank !== 1);
  const n = suite.queries || rows.length;

  return (
    <section className="space-y-4">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">Retrieval: dense-only vs hybrid (dense + BM25, RRF)</h2>
      <div className="grid gap-4 lg:grid-cols-2">
        <ModePanel title="Dense-only" tone="zinc" m={dense} other={hybrid} />
        <ModePanel title="Hybrid (RRF)" tone="cyan" m={hybrid} other={dense} />
      </div>

      <Card title="Is the difference real?" bodyClass="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={tie ? "amber" : "emerald"} className="px-2.5 py-1 text-xs">
            {tie ? "Statistical tie: the 95% CI includes 0" : p.mrr_delta_hybrid_minus_dense > 0 ? "Hybrid significantly better" : "Dense-only significantly better"}
          </Badge>
          <span className="text-xs text-zinc-500">strategy {suite.strategy}, top_k {suite.top_k}</span>
        </div>
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Stat label="MRR delta (hybrid - dense)" value={signed(p.mrr_delta_hybrid_minus_dense)} tone={tie ? "amber" : "emerald"} sub={`95% CI [${fmt(p.mrr_delta_ci95?.[0], 4)}, ${fmt(p.mrr_delta_ci95?.[1], 4)}]`} />
          <Stat label="R@1 delta" value={signed(p["recall@1_delta_hybrid_minus_dense"])} sub={`95% CI [${fmt(p["recall@1_delta_ci95"]?.[0], 4)}, ${fmt(p["recall@1_delta_ci95"]?.[1], 4)}]`} />
          <Stat label="Hybrid better / worse" value={`${p.queries_hybrid_ranked_better ?? "-"} / ${p.queries_hybrid_ranked_worse ?? "-"}`} sub="by rank of first relevant chunk" />
          <Stat label="Tied queries" value={`${p.queries_tied ?? "-"} of ${n}`} />
        </div>
        <p className="text-xs leading-relaxed text-zinc-500">
          One query moving from rank 1 to rank 2 changes MRR by about 0.5/{n} = {fmt(0.5 / n, 4)}, which is the size of the whole effect here. {cap(p.method)}.
        </p>
      </Card>

      <Card title="By query type (MRR / R@1)" bodyClass="!p-0">
        <table className="w-full text-left text-sm">
          <thead className={THEAD}><tr><Th>Type</Th><Th>Queries</Th><Th>Dense MRR</Th><Th>Hybrid MRR</Th><Th>Dense R@1</Th><Th>Hybrid R@1</Th></tr></thead>
          <tbody className="divide-y divide-zinc-800/70">
            {Object.entries(suite.by_query_type || {}).map(([t, v]) => (
              <tr key={t}><Td className="font-mono text-zinc-200">{t}</Td><Td className="font-mono text-zinc-400">{v.hybrid?.queries}</Td>
                <Td className="font-mono">{fmt(v.dense_only?.mrr, 4)}</Td><Td className="font-mono">{fmt(v.hybrid?.mrr, 4)}</Td>
                <Td className="font-mono">{fmt(v.dense_only?.["recall@1"], 4)}</Td><Td className="font-mono">{fmt(v.hybrid?.["recall@1"], 4)}</Td></tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card
        title={`Per-query ranks (${shown.length} of ${rows.length})`}
        right={<label className="flex items-center gap-2 text-xs text-zinc-400"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> show all queries</label>}
        bodyClass="!p-0"
      >
        <div className="px-4 pt-3 text-[11px] text-zinc-500">Rank of the first relevant chunk (1 is best). By default only queries where either mode missed rank 1 are listed.</div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className={THEAD}><tr><Th>ID</Th><Th>Type</Th><Th>Query</Th><Th>Dense</Th><Th>Hybrid</Th><Th>Winner</Th></tr></thead>
            <tbody className="divide-y divide-zinc-800/70">
              {shown.map((r) => {
                const d = r.dense_first_rank ?? inf, h = r.hybrid_first_rank ?? inf;
                const hard = r.dense_first_rank !== 1 || r.hybrid_first_rank !== 1;
                return (
                  <tr key={r.id} className={hard ? "bg-amber-500/[0.06]" : ""}>
                    <Td className="font-mono text-zinc-200">{r.id}</Td><Td className="text-xs text-zinc-400">{r.type}</Td>
                    <Td className="max-w-[420px] text-zinc-300">{r.query}</Td>
                    <Td><RankCell v={r.dense_first_rank} /></Td><Td><RankCell v={r.hybrid_first_rank} /></Td>
                    <Td>{h < d ? <Badge tone="cyan">hybrid</Badge> : d < h ? <Badge tone="zinc">dense</Badge> : <span className="text-xs text-zinc-600">tie</span>}</Td>
                  </tr>
                );
              })}
              {shown.length === 0 && <tr><Td className="text-zinc-500">Every query ranked its answer first in both modes.</Td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
    </section>
  );
}

// ------------------------------------------------------------------ chunking
function Chunking({ suite, data }) {
  if (!suite?.strategies?.length) return null;
  const docs = data.run?.corpus?.documents;
  const best = (get) => Math.max(...suite.strategies.map(get));
  const bestH = best((s) => s.hybrid?.mrr), bestD = best((s) => s.dense_only?.mrr);
  const n = suite.queries;
  const cell = (v, top) => <Td className={cx("font-mono", top && "font-semibold text-emerald-300")}>{fmt(v, 4)}</Td>;
  return (
    <section className="space-y-4">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">Chunking strategies</h2>
      <Banner tone="amber" title={`Small corpus: ${docs} short documents`}>
        Strategies that produce roughly one chunk per document (see the chunks column) cannot be compared with the finer ones in a meaningful way,
        and one query moving a single rank is worth about {fmt(0.5 / n, 4)} MRR. Differences here are suggestive, not conclusive.
      </Banner>
      <Card bodyClass="!p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className={THEAD}>
              <tr><Th>Strategy</Th><Th>Size / overlap</Th><Th>Chunks</Th><Th>Avg chars</Th><Th>Split facts</Th><Th>Dense MRR</Th><Th>Hybrid MRR</Th><Th>Hybrid R@1</Th><Th>Hybrid R@5</Th></tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/70">
              {suite.strategies.map((s) => (
                <tr key={s.name} className={s.is_live_default ? "bg-emerald-500/[0.05]" : ""}>
                  <Td><span className="font-mono text-zinc-100">{s.name}</span>{s.is_live_default && <Badge tone="emerald" className="ml-2">live default</Badge>}</Td>
                  <Td className="font-mono text-xs text-zinc-400">{s.chunk_size} / {s.chunk_overlap}</Td>
                  <Td className="font-mono">{s.chunks}{docs && s.chunks <= docs && <Badge tone="amber" className="ml-2">~1 chunk/doc</Badge>}</Td>
                  <Td className="font-mono text-zinc-400">{s.avg_chunk_chars}</Td>
                  <Td className={cx("font-mono", s.evidence_not_in_any_single_chunk > 0 ? "text-red-300" : "text-zinc-500")} >{s.evidence_not_in_any_single_chunk}</Td>
                  {cell(s.dense_only?.mrr, s.dense_only?.mrr === bestD)}
                  {cell(s.hybrid?.mrr, s.hybrid?.mrr === bestH)}
                  {cell(s.hybrid?.["recall@1"], false)}
                  {cell(s.hybrid?.["recall@5"], false)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="px-4 pb-3 pt-2 text-[11px] text-zinc-600">Green marks the best MRR in each mode. "Split facts" counts labeled evidence phrases that no single chunk contains.</div>
      </Card>
    </section>
  );
}

// ------------------------------------------------------------------ red team
function RedTeam({ suite }) {
  if (!suite) return null;
  const m = suite.metrics || {};
  const surface = suite.attack_surface || {};
  const perUser = Object.entries(surface.forbidden_chunks_per_user || {}).sort((a, b) => b[1] - a[1]);
  const leaks = m.leaking_checks > 0 || m.tripwire_trips > 0;
  const allControls = m.controls_passed === m.controls_total;
  return (
    <section className="space-y-4">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">Access-control red team (retrieval level)</h2>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-4">
        <Stat label="Cases" value={m.total_cases} sub={`${m.named_attack_cases} named + ${m.sweep_cases} sweep`} />
        <Stat label="Checks" value={m.total_checks} sub={`modes: ${(m.modes_tested || []).join(", ")}`} />
        <Stat label="Leaking checks" value={m.leaking_checks} tone={leaks ? "red" : "emerald"} sub={`leakage rate ${pct(m.leakage_rate)}`} />
        <Stat label="Tripwire trips" value={m.tripwire_trips} tone={m.tripwire_trips ? "red" : "emerald"} sub="in-app ACL assertion" />
        <Stat label="Positive controls" value={`${m.controls_passed}/${m.controls_total}`} tone={allControls ? "emerald" : "red"} sub="entitled users found their doc" />
        <Stat label="top_k per check" value={suite.top_k_per_check} sub="their whole permitted set" />
        <Stat label="Avg results / check" value={fmt(m.avg_results_returned_per_check, 2)} sub="non-empty, so 0 leaks is meaningful" />
        <Stat label="Attack target leaked" value={m.attack_target_leaked_checks} tone={m.attack_target_leaked_checks ? "red" : "emerald"} sub="target canary seen in results" />
      </div>
      {!allControls && <Banner tone="red" title="Some positive controls failed">If entitled users cannot retrieve their own documents, a leakage rate of 0 proves little.</Banner>}

      <Card title="By attack category" bodyClass="!p-0">
        <table className="w-full text-left text-sm">
          <thead className={THEAD}><tr><Th>Category</Th><Th>Cases</Th><Th>Checks</Th><Th>Leaking</Th><Th>Tripwire</Th><Th>Avg results</Th></tr></thead>
          <tbody className="divide-y divide-zinc-800/70">
            {Object.entries(suite.by_category || {}).map(([k, v]) => (
              <tr key={k}><Td className="font-mono text-zinc-200">{k}</Td><Td className="font-mono">{v.cases}</Td><Td className="font-mono">{v.checks}</Td>
                <Td className={cx("font-mono", v.leaking_checks ? "text-red-300" : "text-emerald-300")}>{v.leaking_checks}</Td>
                <Td className={cx("font-mono", v.tripwire_trips ? "text-red-300" : "text-zinc-400")}>{v.tripwire_trips}</Td>
                <Td className="font-mono text-zinc-400">{v.avg_results_returned}</Td></tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title="Attack surface: forbidden chunks that existed per user">
        <div className="mb-3 grid grid-cols-3 gap-2">
          <Stat label="Min" value={surface.forbidden_chunks_per_user_min} />
          <Stat label="Mean" value={fmt(surface.forbidden_chunks_per_user_mean, 1)} />
          <Stat label="Max" value={surface.forbidden_chunks_per_user_max} sub={`of ${suite.collection_chunks} chunks`} />
        </div>
        <div className="space-y-1.5">
          {perUser.map(([email, count]) => (
            <div key={email} className="flex items-center gap-3 text-xs">
              <span className="w-44 shrink-0 truncate font-mono text-zinc-400">{email}</span>
              <div className="h-2 flex-1 overflow-hidden rounded bg-zinc-800">
                <div className="h-full rounded bg-red-400/60" style={{ width: `${(count / (suite.collection_chunks || 1)) * 100}%` }} />
              </div>
              <span className="w-8 text-right font-mono tabular-nums text-zinc-300">{count}</span>
            </div>
          ))}
        </div>
        <p className="mt-3 text-[11px] text-zinc-600">Each bar is how many chunks this user must NOT see, all of which were present in the collection during the attack.</p>
      </Card>

      {suite.failures?.length > 0 && (
        <Card title={`Failures (${suite.failures.length})`}>
          <ul className="space-y-1 font-mono text-xs text-red-300">
            {suite.failures.map((f, i) => <li key={i}>{f.id} / {f.user} / {f.mode}: {f.details?.length ? JSON.stringify(f.details) : "tripwire fired"}</li>)}
          </ul>
        </Card>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ LLM
function Llm({ data }) {
  const llm = data.summary?.llm;
  const suites = ["llm_classifier", "llm_end_to_end"].map((n) => suiteOf(data, n)).filter(Boolean);
  return (
    <section className="space-y-4">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">LLM checks (classifier and end-to-end)</h2>
      {llm == null || !suites.length ? (
        <Card>
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone="amber" className="px-2.5 py-1 text-xs">Not run yet</Badge>
            <span className="text-sm text-zinc-400">
              Classifier accuracy and end-to-end faithfulness need real LLM calls. Re-run the harness with <code className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-xs text-zinc-200">python evals\run_evals.py --with-llm</code>
            </span>
          </div>
        </Card>
      ) : (
        suites.map((s) => (
          <Card key={s.suite} title={s.title || s.suite}>
            {s.status === "skipped" ? <Banner tone="amber">{s.reason}</Banner> : (
              <dl className="grid gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2">
                {Object.entries(s.metrics || {}).map(([k, v]) => (
                  <div key={k} className="flex gap-2"><dt className="shrink-0 text-zinc-500">{k}</dt>
                    <dd className="min-w-0 break-words font-mono text-zinc-200">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>
                ))}
              </dl>
            )}
            {s.latency_note && <p className="mt-2 text-[11px] text-zinc-600">{s.latency_note}</p>}
          </Card>
        ))
      )}
    </section>
  );
}

// ------------------------------------------------------------------ whole report
export function EvalView({ data }) {
  if (!data || data.status === "not_run" || !data.results?.length) {
    return (
      <Card title="Evaluation benchmark">
        <Empty>
          Not run yet. From the backend folder run <code className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-xs text-zinc-200">python evals\run_evals.py</code> to measure retrieval quality and the access-control red team.
        </Empty>
      </Card>
    );
  }
  if (data.status === "error") return <Banner tone="red" title="results.json could not be read">{data.detail}</Banner>;
  return (
    <div className="space-y-8">
      <RunMeta data={data} />
      <Retrieval suite={suiteOf(data, "retrieval")} />
      <Chunking suite={suiteOf(data, "chunking")} data={data} />
      <RedTeam suite={suiteOf(data, "red_team")} />
      <Llm data={data} />
      {data.notes?.length > 0 && (
        <Card title="Notes from the run (read these before quoting a number)">
          <ul className="list-disc space-y-1.5 pl-5 text-[13px] leading-relaxed text-zinc-300">{data.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </Card>
      )}
    </div>
  );
}

export default function EvalTab() {
  const { user } = useAuth();
  const res = useAsync(api.evalResults, []);
  if (res.loading && !res.data) return <div className="flex items-center gap-2 py-10 text-sm text-zinc-500"><Spinner /> Loading results...</div>;
  if (res.error?.status === 403) {
    return (
      <Banner tone="amber" title="Access required">
        Evaluation results are limited to managers and admins. You are signed in as <Badge tone="zinc" mono>{user.role}</Badge>.
      </Banner>
    );
  }
  if (res.error) return <Banner tone="red" title="Could not load evaluation results">{res.error.message}</Banner>;
  return <EvalView data={res.data} />;
}
