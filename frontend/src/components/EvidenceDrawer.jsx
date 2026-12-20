import { Badge, DeptBadge, cx } from "./ui.jsx";

// Slide-over showing what /chat/query returns for each cited chunk: filename, department,
// doc_id, chunk_id and the exact chunk text. allowed_roles is not part of the chat
// response, so it is looked up from GET /docs (same doc_id) when available.
export default function EvidenceDrawer({ citations, selectedId, onSelect, onClose, docsById, uncitedIds }) {
  const sel = citations.find((c) => c.chunk_id === selectedId);
  const doc = sel ? docsById.get(sel.doc_id) : null;
  // top comes from --header-h, which AuthBar keeps equal to the sticky header's real height
  // (it changes with wrapping and the notice row), so the drawer never covers the demo
  // buttons or the sign-out/theme controls. z-20 < header z-30 is a second guard.
  return (
    <aside
      aria-label="Evidence inspector"
      className="slide-in fixed bottom-0 right-0 top-[var(--header-h,0px)] z-20 flex w-full max-w-[480px] flex-col border-l border-zinc-800 bg-zinc-950 shadow-2xl shadow-black/60 light:shadow-black/20"
    >
      <header className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Evidence inspector</div>
          <div className="text-[11px] text-zinc-600">{citations.length} verified citation{citations.length === 1 ? "" : "s"}</div>
        </div>
        <button onClick={onClose} className="rounded-md border border-zinc-800 px-2 py-1 text-xs text-zinc-400 hover:text-zinc-100">Close</button>
      </header>

      <div className="flex flex-wrap gap-1.5 border-b border-zinc-900 px-4 py-2.5">
        {citations.map((c) => (
          <button key={c.chunk_id} onClick={() => onSelect(c.chunk_id)}
            className={cx("rounded border px-1.5 py-0.5 font-mono text-[10px]",
              c.chunk_id === selectedId ? "border-cyan-400 bg-cyan-500/15 text-cyan-200" : "border-zinc-800 text-zinc-400 hover:border-zinc-600")}>
            {c.chunk_id}
          </button>
        ))}
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {sel ? (
          <>
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Source document</div>
              <div className="mt-0.5 break-all font-mono text-sm text-zinc-100">{sel.filename}</div>
            </div>
            <dl className="grid grid-cols-[110px_1fr] gap-y-2 text-xs">
              <dt className="text-zinc-500">department</dt><dd><DeptBadge dept={sel.department} /></dd>
              <dt className="text-zinc-500">allowed_roles</dt>
              <dd className="flex flex-wrap gap-1">
                {doc ? doc.allowed_roles.map((r) => <Badge key={r} tone="zinc" mono>{r}</Badge>)
                  : <span className="text-zinc-600">not in your document list</span>}
              </dd>
              <dt className="text-zinc-500">doc_id</dt><dd className="font-mono text-zinc-300">{sel.doc_id}</dd>
              <dt className="text-zinc-500">chunk_id</dt><dd className="font-mono text-cyan-300">{sel.chunk_id}</dd>
            </dl>
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Exact chunk text</div>
              <pre className="whitespace-pre-wrap break-words rounded-lg border border-zinc-800 bg-zinc-900/70 p-3 font-mono text-[12px] leading-relaxed text-zinc-200">{sel.text}</pre>
            </div>
          </>
        ) : (
          <div className="text-sm text-zinc-500">Select a citation.</div>
        )}

        {uncitedIds.length > 0 && (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Retrieved but not cited</div>
            <div className="flex flex-wrap gap-1">{uncitedIds.map((id) => <span key={id} className="rounded border border-zinc-800 px-1.5 py-0.5 font-mono text-[10px] text-zinc-500">{id}</span>)}</div>
          </div>
        )}
        <p className="text-[11px] leading-relaxed text-zinc-600">
          Relevance scores are not part of the chat response; call <span className="font-mono">GET /search</span> to see them.
          Chunk text is returned only for chunks the answer actually cites.
        </p>
      </div>
    </aside>
  );
}
