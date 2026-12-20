import { useState } from "react";
import * as api from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { formatTime } from "../lib/format.js";
import { Badge, Banner, Button, Card, DeptBadge, Empty, Field, RoleBadge, Spinner, inputCls, useAsync } from "./ui.jsx";

const ALL_DEPTS = ["general", "engineering", "finance", "hr"];
const EXTS = [".pdf", ".md", ".txt"];

export function DocsTable({ docs }) {
  if (!docs.length) return <Empty>No documents are visible to this identity.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-[10px] uppercase tracking-wider text-zinc-500">
          <tr>{["Document", "Department", "Allowed roles", "Chunks", "Uploaded", "doc_id"].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-zinc-800/70">
          {docs.map((d) => (
            <tr key={d.doc_id} className="hover:bg-zinc-800/30">
              <td className="px-3 py-2.5 font-mono text-[13px] text-zinc-100">{d.filename}</td>
              <td className="px-3 py-2.5"><DeptBadge dept={d.department} /></td>
              <td className="px-3 py-2.5"><div className="flex flex-wrap gap-1">{d.allowed_roles.map((r) => <RoleBadge key={r} role={r} />)}</div></td>
              <td className="px-3 py-2.5 font-mono tabular-nums text-zinc-300">{d.chunk_count}</td>
              <td className="px-3 py-2.5 text-xs text-zinc-400">{formatTime(d.created_at)}</td>
              <td className="px-3 py-2.5 font-mono text-[11px] text-zinc-500">{d.doc_id}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UploadForm({ user, onDone }) {
  const isAdmin = user.role === "admin";
  // Managers may only publish to 'general' or their own department (enforced by documents.py).
  const depts = isAdmin ? ALL_DEPTS : [...new Set(["general", user.department])];
  const [file, setFile] = useState(null);
  const [department, setDepartment] = useState(isAdmin ? "general" : user.department);
  const [roles, setRoles] = useState({ manager: true, employee: true });
  const [chunkSize, setChunkSize] = useState("");
  const [chunkOverlap, setChunkOverlap] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    if (!file) return;
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!EXTS.includes(ext)) { setMsg({ tone: "red", text: `Unsupported file type ${ext}. Use .pdf, .md or .txt.` }); return; }
    const fd = new FormData();                       // field names match documents.py exactly
    fd.append("file", file);
    fd.append("department", department);
    fd.append("allowed_roles", ["admin", ...Object.keys(roles).filter((r) => roles[r])].join(","));
    if (chunkSize) fd.append("chunk_size", chunkSize);
    if (chunkOverlap !== "") fd.append("chunk_overlap", chunkOverlap);
    setBusy(true);
    setMsg(null);
    try {
      const d = await api.uploadDoc(fd);
      setMsg({ tone: "emerald", text: `Ingested ${d.filename}: ${d.chunk_count} chunks tagged ${d.department} / ${d.allowed_roles.join(", ")}.` });
      setFile(null);
      e.target.reset();
      onDone();
    } catch (err) {
      setMsg({ tone: "red", text: `${err.status ? `HTTP ${err.status}: ` : ""}${err.message}` });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="File (.pdf, .md, .txt)" hint="Embedding runs on CPU; large files can take a moment.">
          <input type="file" accept=".pdf,.md,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)}
            className={`${inputCls} file:mr-3 file:rounded file:border-0 file:bg-zinc-800 file:px-2.5 file:py-1 file:text-xs file:text-zinc-200`} />
        </Field>
        <Field label="Department" hint={isAdmin ? "Admins can publish to any department." : "Managers can publish to general or their own department."}>
          <select className={inputCls} value={department} onChange={(e) => setDepartment(e.target.value)}>
            {depts.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Roles allowed to read" hint="Admin is always included by the server so an admin is never locked out of a document.">
        <div className="flex flex-wrap gap-4 text-sm text-zinc-300">
          <label className="flex items-center gap-2 opacity-60 light:text-zinc-400 light:opacity-100"><input type="checkbox" checked disabled /> admin</label>
          {["manager", "employee"].map((r) => (
            <label key={r} className="flex items-center gap-2">
              <input type="checkbox" checked={roles[r]} onChange={(e) => setRoles((x) => ({ ...x, [r]: e.target.checked }))} /> {r}
            </label>
          ))}
        </div>
      </Field>
      <details className="text-sm text-zinc-400">
        <summary className="cursor-pointer text-xs text-zinc-500 hover:text-zinc-300">Chunking options (optional)</summary>
        <div className="mt-3 grid max-w-md grid-cols-2 gap-3">
          <Field label="chunk_size (100-4000)"><input className={inputCls} type="number" min={100} max={4000} value={chunkSize} onChange={(e) => setChunkSize(e.target.value)} placeholder="server default" /></Field>
          <Field label="chunk_overlap (0-1000)"><input className={inputCls} type="number" min={0} max={1000} value={chunkOverlap} onChange={(e) => setChunkOverlap(e.target.value)} placeholder="server default" /></Field>
        </div>
      </details>
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={!file || busy}>{busy && <Spinner />} {busy ? "Ingesting..." : "Upload and ingest"}</Button>
        <span className="text-[11px] text-zinc-600">tenant is taken from your login, never from this form</span>
      </div>
      {msg && <Banner tone={msg.tone}>{msg.text}</Banner>}
    </form>
  );
}

export default function DocumentsTab() {
  const { user } = useAuth();
  const canUpload = user.role === "admin" || user.role === "manager";
  const docs = useAsync(api.listDocs, []);

  return (
    <div className="space-y-5">
      <Card
        title={`Accessible documents${docs.data ? ` (${docs.data.length})` : ""}`}
        right={<button onClick={docs.reload} className="text-xs text-zinc-500 hover:text-zinc-200">{docs.loading ? "Refreshing..." : "Refresh"}</button>}
        bodyClass="!p-1"
      >
        {docs.error && <div className="p-3"><Banner tone="red" title="Could not load documents">{docs.error.message}</Banner></div>}
        {docs.loading && !docs.data && <div className="flex items-center gap-2 p-4 text-sm text-zinc-500"><Spinner /> Loading...</div>}
        {docs.data && <DocsTable docs={docs.data} />}
        <div className="px-3 pb-2 pt-1 text-[11px] text-zinc-600">
          This list is filtered by the same rule as retrieval: your tenant, a role in the document's allowed roles, and the general or your own department.
        </div>
      </Card>

      <Card title="Upload a document">
        {canUpload ? (
          <UploadForm user={user} onDone={docs.reload} />
        ) : (
          <Banner tone="zinc" title="Uploading is limited to managers and admins">
            You are signed in as <Badge tone="zinc" mono>{user.role}</Badge>. Employees can read documents they are cleared for but can't add them.
          </Banner>
        )}
      </Card>
    </div>
  );
}
