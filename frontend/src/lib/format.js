// The backend stores UTC datetimes but FastAPI serialises them WITHOUT a timezone suffix
// (e.g. "2026-12-20T10:15:00.123000"). JS would read that as LOCAL time, so add the Z.
export function parseUtc(iso) {
  if (!iso) return null;
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(iso);
  const d = new Date(hasZone ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatTime(iso) {
  const d = parseUtc(iso);
  if (!d) return "-";
  return d.toLocaleString(undefined, { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export const fmt = (n, digits = 3) => (typeof n === "number" ? n.toFixed(digits) : "-");
export const pct = (n, digits = 2) => (typeof n === "number" ? `${(n * 100).toFixed(digits)}%` : "-");
export const signed = (n, digits = 4) => (typeof n === "number" ? `${n >= 0 ? "+" : ""}${n.toFixed(digits)}` : "-");
export const num = (n) => (typeof n === "number" ? n.toLocaleString() : "-");

export function ms(n) {
  if (typeof n !== "number") return "-";
  return n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`;
}

// Chunk ids look like "<12 hex doc id>-c003" (backend/app/services/verifier.py uses the same shape).
const ID_RE = /[A-Za-z0-9]{6,}-c\d{1,4}/g;

// Split an answer into plain text and [chunk_id] citation groups, e.g. "[abc...-c001, def...-c002]".
export function splitCitations(text) {
  const out = [];
  let last = 0;
  for (const m of (text || "").matchAll(/\[([^\[\]\n]{1,300})\]/g)) {
    const ids = m[1].match(ID_RE);
    if (!ids) continue; // brackets that aren't citations stay as plain text
    if (m.index > last) out.push({ type: "text", value: text.slice(last, m.index) });
    out.push({ type: "cite", ids: [...new Set(ids)] });
    last = m.index + m[0].length;
  }
  if (last < (text || "").length) out.push({ type: "text", value: text.slice(last) });
  return out;
}
