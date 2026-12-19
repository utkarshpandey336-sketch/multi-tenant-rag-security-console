// Thin fetch wrapper for the FastAPI backend. Every authenticated call carries the JWT as
// `Authorization: Bearer <token>`. Endpoint shapes mirror backend/app/api/*.py exactly.

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
// /chat/query makes several paced LLM calls; the default must outlast ~95s runs with margin.
export const CHAT_TIMEOUT_MS = Number(import.meta.env.VITE_CHAT_TIMEOUT_MS) || 330_000;

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = "ApiError";
    this.status = status; // 0 = network/timeout, otherwise the HTTP status
  }
}

let token = null;
let onUnauthorized = () => {};
export const setToken = (t) => { token = t; };
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

// FastAPI errors are {detail: "text"} or {detail: [{loc, msg}, ...]} for validation.
function detailOf(body, fallback) {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".") || "field"}: ${e.msg}`).join("; ");
  return fallback;
}

async function request(path, { method = "GET", params, json, body, timeoutMs = 30_000, authHandler = true } = {}) {
  const url = new URL(API_BASE + path);
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload = body; // FormData / URLSearchParams: the browser sets the right Content-Type
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(json);
  }

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch(url, { method, headers, body: payload, signal: ctrl.signal });
  } catch (err) {
    throw new ApiError(
      0,
      err.name === "AbortError"
        ? `Request timed out after ${Math.round(timeoutMs / 1000)}s`
        : `Cannot reach the API at ${API_BASE}. Is uvicorn running?`,
    );
  } finally {
    clearTimeout(timer);
  }

  let data = null;
  try { data = await res.json(); } catch { /* empty or non-JSON body */ }

  if (!res.ok) {
    // 401 on a call that carried a token = expired/invalid session. Login attempts opt out.
    if (res.status === 401 && token && authHandler) onUnauthorized();
    throw new ApiError(res.status, detailOf(data, res.statusText || `HTTP ${res.status}`));
  }
  return data;
}

// ---- auth (backend/app/api/auth.py)
export const login = (email, password) =>
  request("/auth/login", {
    method: "POST",
    body: new URLSearchParams({ username: email, password }), // OAuth2 form: field is `username`
    authHandler: false,
  });
export const me = () => request("/auth/me");

// ---- agent (backend/app/api/chat.py)
export const chatQuery = (query) =>
  request("/chat/query", { method: "POST", json: { query }, timeoutMs: CHAT_TIMEOUT_MS });
export const pendingActions = () => request("/actions/pending");
export const decideAction = (id, decision, note) =>
  request(`/actions/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    json: { decision, note: note || null },
  });

// ---- documents (backend/app/api/documents.py). Router prefix is /docs; list is GET /docs
export const listDocs = () => request("/docs");
export const uploadDoc = (formData) =>
  request("/docs/upload", { method: "POST", body: formData, timeoutMs: 180_000 });

// ---- audit + evals (backend/app/api/audit.py)
export const auditLogs = (params) => request("/audit/logs", { params });
export const evalResults = () => request("/evals/results");

export const health = () => request("/health", { authHandler: false });
