import { Badge, cx } from "./ui.jsx";
import { ms } from "../lib/format.js";

// Colour per graph node (explicit classes so Tailwind can see them).
const NODE = {
  classify: "bg-violet-500/15 text-violet-300 ring-violet-500/30",
  rewrite: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
  retrieve: "bg-cyan-500/15 text-cyan-300 ring-cyan-500/30",
  grade: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  generate: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
  verify: "bg-teal-500/15 text-teal-300 ring-teal-500/30",
  escalate_or_act: "bg-orange-500/15 text-orange-300 ring-orange-500/30",
};

const Kv = ({ k, children }) => (
  <span className="mr-3 inline-flex items-center gap-1">
    <span className="text-zinc-500">{k}</span>
    <span className="font-mono text-zinc-300">{children}</span>
  </span>
);
const Yes = ({ v }) => <span className={v ? "text-emerald-300" : "text-red-300"}>{String(v)}</span>;

function Ids({ ids, onOpen, openable }) {
  if (!ids?.length) return <span className="text-zinc-600">none</span>;
  return (
    <span className="inline-flex flex-wrap gap-1 align-middle">
      {ids.map((id) => {
        const can = openable?.has(id);
        return (
          <button key={id} disabled={!can} onClick={() => can && onOpen(id)}
            title={can ? "Open in evidence inspector" : "Chunk text is only returned for cited chunks"}
            className={cx("rounded border px-1.5 py-0.5 font-mono text-[10px]",
              can ? "border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/10" : "cursor-default border-zinc-800 text-zinc-500")}>
            {id}
          </button>
        );
      })}
    </span>
  );
}

// Renders only fields the backend actually puts in each node's `detail` (see agent/graph.py).
function Detail({ step, onOpen, openable }) {
  const d = step.detail || {};
  switch (step.node) {
    case "classify":
      return <><Kv k="route">{d.route}</Kv><div className="mt-1 text-zinc-400">{d.reason}</div></>;
    case "rewrite":
      return <><Kv k="retry"><Yes v={!!d.is_retry} /></Kv><div className="mt-1 font-mono text-zinc-300">{d.rewritten_query}</div></>;
    case "retrieve":
      return <><Kv k="chunks">{d.count}</Kv><div className="mt-1"><Ids ids={d.chunk_ids} onOpen={onOpen} openable={openable} /></div></>;
    case "grade":
      return <><Kv k="sufficient"><Yes v={d.sufficient} /></Kv><Kv k="failed grades so far">{d.failed_grades}</Kv><Kv k="chunks graded">{d.chunks}</Kv></>;
    case "generate":
      return <Kv k="draft chars">{d.draft_chars}</Kv>;
    case "verify":
      return (
        <>
          <Kv k="verified"><Yes v={d.verified} /></Kv><Kv k="reason">{d.reason}</Kv>
          <div className="mt-1"><span className="mr-1 text-zinc-500">valid</span><Ids ids={d.valid} onOpen={onOpen} openable={openable} /></div>
          {d.invalid?.length > 0 && <div className="mt-1"><span className="mr-1 text-red-400">invalid</span><Ids ids={d.invalid} /></div>}
        </>
      );
    case "escalate_or_act":
      return (
        <>
          {"authorised" in d && <Kv k="authorised"><Yes v={d.authorised} /></Kv>}
          {d.action_id && <Kv k="action_id">{d.action_id}</Kv>}
          {d.reason && <Kv k="escalation reason">{d.reason}</Kv>}
        </>
      );
    default:
      return <code className="text-zinc-400">{JSON.stringify(d)}</code>;
  }
}

export default function TraceView({ trace, retryCount, onOpen, openable }) {
  if (!trace?.length) return null;
  const rewrites = trace.filter((s) => s.node === "rewrite").length;
  let rewriteSeen = 0;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
        {trace.map((s, i) => (
          <span key={i} className="inline-flex items-center gap-1.5">
            <span className={cx("rounded px-1.5 py-0.5 font-mono ring-1 ring-inset", NODE[s.node] || "bg-zinc-800 text-zinc-300 ring-zinc-700")}>{s.node}</span>
            {i < trace.length - 1 && <span>&rarr;</span>}
          </span>
        ))}
        <span className="ml-2">failed grades: <span className="font-mono text-zinc-300">{retryCount}</span></span>
        {rewrites > 1 && <Badge tone="amber">{rewrites - 1} rewrite loop{rewrites > 2 ? "s" : ""}</Badge>}
      </div>
      <ol className="relative space-y-2 border-l border-zinc-800 pl-5">
        {trace.map((s, i) => {
          if (s.node === "rewrite") rewriteSeen += 1;
          const isLoop = s.node === "rewrite" && rewriteSeen > 1;
          return (
            <li key={i} className="relative">
              <span className="absolute -left-[26px] top-2 h-2 w-2 rounded-full bg-zinc-600 ring-4 ring-zinc-950" />
              <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2 text-xs">
                <div className="mb-1 flex items-center gap-2">
                  <span className="font-mono text-zinc-600">{String(i + 1).padStart(2, "0")}</span>
                  <span className={cx("rounded px-1.5 py-0.5 font-mono ring-1 ring-inset", NODE[s.node] || "bg-zinc-800 text-zinc-300 ring-zinc-700")}>{s.node}</span>
                  {isLoop && <Badge tone="amber">retry loop #{rewriteSeen - 1}</Badge>}
                  <span className="ml-auto font-mono text-zinc-500">{ms(s.ms)}</span>
                </div>
                <div className="leading-relaxed"><Detail step={s} onOpen={onOpen} openable={openable} /></div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
