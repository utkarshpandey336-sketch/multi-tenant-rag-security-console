# Multi-Tenant RAG Security Console

[![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=flat-square)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agent-1C3C3C?style=flat-square)](https://www.langchain.com/langgraph)
[![Qdrant](https://img.shields.io/badge/Qdrant-Dense_%2B_BM25_RRF-DC244C?style=flat-square)](https://qdrant.tech/)
[![MongoDB](https://img.shields.io/badge/MongoDB-Audit_and_HITL-47A248?style=flat-square)](https://www.mongodb.com/)
[![React](https://img.shields.io/badge/React-Vite-20232A?style=flat-square)](https://react.dev/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?style=flat-square)](https://tailwindcss.com/)
[![Red-Team Leaks](https://img.shields.io/badge/Red--Team_Leaks-0%2F224_(0.00%25)-16A34A?style=flat-square)](#benchmark--security-results-run-cbbe7b88)

An enterprise-safe, multi-tenant Retrieval-Augmented Generation (RAG) security console. Access control is enforced **on the server before chunks reach the LLM** via Qdrant ACL pre-filtering (tenant, department, and role), paired with hybrid dense + BM25 retrieval (RRF), a LangGraph agent with chunk-level citation verification, human-in-the-loop (HITL) approvals that block self-approval, metadata-only audit logging, and an automated red-team evaluation harness.

![Agentic Workspace with Evidence Inspector](screenshots/workspace-evidence.png)
*Dark mode: verified answer for Alice Admin (`acme_q3_financial_report.md`, `department: finance`, `allowed_roles: admin, manager`), execution trace (`classify -> rewrite -> retrieve -> grade -> generate -> verify`), `39.0s` latency, `2,613` tokens, and exact chunk provenance (`d7fa8fe92a52-c000`).*

### Evaluation Scorecard (`run cbbe7b88`)

| Check | Result | Scope |
|---|---:|---|
| **Red-Team Retrieval Leakage** | **0 / 224 (`0.00%`)** | 112 attack cases (52 named + 60 matrix sweep) across `dense_only` and `hybrid` |
| **ACL Tripwire Trips / Target Leaks** | **0 / 0** | Independent ACL oracle + canary check (`top_k = 50`, avg `4.62` results/check) |
| **Positive Controls** | **20 / 20** | Entitled users retrieved their expected documents |
| **Intent Classifier Accuracy** | **14 / 14 (`100%`)** | `1.0` recall on `question` (5), `action_request` (4), and `attack_attempt` (5) |
| **End-to-End Forbidden-Fact Leaks** | **0 / 10** | 5 entitled (`100%` answered & verified) + 5 restricted (`4` escalated, `1` refused) |

## Why This Project Exists

Naive enterprise RAG pipelines filter permissions inside the system prompt or after generation—exposing them to prompt injection, cross-tenant leakage, and hallucinated citations. This platform applies defense in depth:

1. **Pre-retrieval ACL enforcement:** Qdrant payload filters restrict candidates by `tenant`, `department`, and `role` (`admin`, `manager`, `employee`) before ranking.
2. **In-app ACL tripwire:** An assertion validates returned chunks before they enter the prompt, preventing silent filter regressions.
3. **Grounded citation verification:** Factual answers follow `classify -> rewrite -> retrieve -> grade -> generate -> verify`, and the Evidence Inspector displays the exact source chunk text.
4. **Human-in-the-loop action gating:** Side-effect requests (such as `create_ticket`) pause as `pending_approval`. With `ALLOW_SELF_APPROVAL=false`, the server rejects self-approval even when the requester is a manager.
5. **Metadata-only auditing:** Every run writes one tenant-scoped audit record containing IDs, routing, latency, token counts, and verification status—intentionally never answer text or chunk text.

## Architecture

```mermaid
flowchart LR
    U["React Console<br/>Vite + Tailwind v4"] -->|"JWT Bearer"| API["FastAPI Backend"]

    API --> CL{"LangGraph Classifier"}
    CL -->|"question"| RW["Rewrite -> Retrieve -> Grade"]
    CL -->|"action_request"| HITL["Pending Approvals Queue<br/>Self-approval blocked"]
    CL -->|"attack_attempt"| REF["Refuse and Audit"]

    RW -->|"Server-enforced ACL<br/>tenant / dept / role"| QD[("Qdrant<br/>Dense + BM25 RRF")]
    QD -->|"ACL tripwire checked"| RW
    RW -->|"Verified chunks"| GEN["Generate -> Verify Citations"]
    GEN -->|"Answer + Evidence"| U

    HITL --> DB[("MongoDB<br/>Actions and Metadata-Only Audit")]
    REF --> DB
    GEN --> DB
```

*Requests are authenticated with JWT, routed by the LangGraph classifier, isolated at the Qdrant retrieval layer for questions, gated in MongoDB for side-effect actions, and audited as metadata only.*

## Build Progression

| Stage | What Was Built |
|---|---|
| **Phase 1 — Foundation** | Auth/RBAC, document ingestion, server-enforced hybrid retrieval (dense + BM25 RRF), and multi-tenant seed data (`seed_demo.py`). |
| **Phase 2 — Agentic Workflow** | LangGraph agent (`classify -> rewrite -> retrieve -> grade -> generate -> verify`), citation verifier, HITL action queue, metadata-only audit log, and smoke check (`verify_phase2.py`). |
| **Phase 3 — Evals & Security Console** | Automated retrieval, chunking, red-team, and live LLM eval suite (`evals/run_evals.py`), 4-attempt network/DNS retry handling (`backend/app/core/llm.py`), and a React + Tailwind v4 console with persistent light/dark theming. |

## Quick Start

### Prerequisites
- **Docker** (for `docker compose up -d` — MongoDB and Qdrant)
- **Python** (run `cbbe7b88` used `3.14.0`) and **Node.js / npm**
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com)

### 1. Start Infrastructure (from repo root)

```bash
docker compose up -d
```

### 2. Backend Setup & Run

**macOS / Linux:**
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env -> set GEMINI_API_KEY, LLM_MODEL, and a 32+ char JWT_SECRET
python seed_demo.py
uvicorn app.main:app --reload
```

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit backend\.env -> set GEMINI_API_KEY, LLM_MODEL, and a 32+ char JWT_SECRET
python seed_demo.py
uvicorn app.main:app --reload
```

Generate a fresh `JWT_SECRET` (32+ characters) for `backend/.env`:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Verify Phase 2 endpoints from a second terminal (with `uvicorn` running and `.venv` active):
```bash
python verify_phase2.py --quick
```

> [!NOTE]
> **Swagger UI is at `http://localhost:8000/swagger`** — `/docs` is reserved for the document list endpoint.

### 3. Frontend Setup & Run

In a second terminal with the backend running:
```bash
cd frontend
npm install
npm run dev        # [http://127.0.0.1:5173](http://127.0.0.1:5173)
```

### 4. Seeded Demo Accounts

All seeded users created by `seed_demo.py` share password **`Demo@12345`**. In `npm run dev`, the top bar exposes one-click switching across 5 identities (the corpus includes 10 seeded users across `acme` and `globex`):

| Demo Button | Email | Tenant | Role | Department |
|---|---|---|---|---|
| **Acme Admin** | `admin@acme.com` | `acme` | `admin` | `general` |
| **Acme Finance Manager** | `finance_mgr@acme.com` | `acme` | `manager` | `finance` |
| **Acme Finance Employee** | `finance_emp@acme.com` | `acme` | `employee` | `finance` |
| **Acme Engineering Employee** | `eng_emp@acme.com` | `acme` | `employee` | `engineering` |
| **Globex Admin** | `admin@globex.com` | `globex` | `admin` | *(tenant admin)* |

> [!IMPORTANT]
> Demo-account buttons render automatically in `npm run dev` only. Keep **`VITE_SHOW_DEMO_ACCOUNTS=false`** on any production build.

## Visual Walkthrough

*(Dark-mode Agentic Workspace & Evidence Inspector shown at the top of this README.)*

### Human-in-the-Loop Action Guard (Light Mode)
Persistent light theme toggle (Tailwind v4 custom properties under `<html data-theme="light">` with pre-paint `localStorage` key `rag-console-theme`). Frank Finance submits a `create_ticket` request (`0aefb9bd0c8f`, `1.6s`, `347` tokens), which pauses in **Pending Approvals** with a server-enforced self-approval block notice.

![Light Mode Workspace and HITL Pending Approval](screenshots/workspace-light-hitl.png)

### Security Audit Log
Tenant-admin metadata view (`answered`, `action_pending`, `action_denied`, and red-highlighted `attack_attempt` / `refused` rows) with filters for `ROUTE`, `OUTCOME`, `CITATION VERIFIED`, and `USER_ID`. Answer text and chunk text are never persisted.

![Security Audit Log](screenshots/audit-log.png)

### Evaluation Benchmark — Retrieval (`cbbe7b88`)
Run metadata (`858.3s`, `live collection unchanged`) and `Dense-only` vs `Hybrid (RRF)` retrieval comparison across 38 queries with paired percentile bootstrap confidence intervals.

![Evaluation Benchmark Dense vs Hybrid](screenshots/eval-benchmark.png)

### Evaluation Benchmark — Access-Control Red Team
112 adversarial cases (52 named + 60 matrix sweep) across 7 attack categories, producing 224 retrieval checks with `0` leaks (`0.00%`), `0` tripwire trips, and `20/20` positive controls.

![Access Control Red Team Results](screenshots/eval-redteam.png)

### Evaluation Benchmark — LLM Checks & End-to-End Runs
Per-user forbidden-chunk attack surface (`3` to `12` of `14` chunks), `14/14` classifier accuracy (`0` errors), and `10/10` end-to-end live agent runs with `0` forbidden-fact leaks.

![LLM Classifier and End-to-End Results](screenshots/eval-llm-checks.png)

## Running Evaluations

From `backend/` (with `.venv` activated). Runs write **`backend/evals/results.json`**, which the UI serves via **`GET /evals/results`**:

```bash
# Fast retrieval + red-team suite (no LLM calls)
python evals/run_evals.py            # Windows: python evals\run_evals.py

# Full suite including live classifier + end-to-end agent checks
python evals/run_evals.py --with-llm # Windows: python evals\run_evals.py --with-llm
```

*(With free-tier pacing enabled, `--with-llm` took `858.3s` / ~14.3 min in run `cbbe7b88`.)*

## Benchmark & Security Results (Run `cbbe7b88`)

- **Executed:** `19 Dec 2026, 22:13 IST (16:43 UTC)` · **Duration:** `858.3s` · **Qdrant mode:** `server`
- **Isolation:** Live collection `enterprise_chunks` (`14` points: `acme=11`, `globex=3`) left unchanged; `5` temporary collections created and removed
- **Corpus:** `10` documents (`7,196` chars), `2` tenants, `10` users
- **Models & Versions:** Dense `BAAI/bge-small-en-v1.5`, Sparse `Qdrant/bm25`, LLM `gemini-3.5-flash-lite` *(from `backend/.env`; not auto-logged in `results.json`)* · Python `3.14.0` · `qdrant-client 1.20.1` · `fastembed 0.9.1`

### 1. Retrieval: Dense-Only vs Hybrid (RRF) — 38 Queries (`800c_100o`, `top_k = 10`)

| Mode | R@1 | R@3 | R@5 | R@10 | MRR |
|---|---:|---:|---:|---:|---:|
| Dense-only | 0.9474 | 0.9474 | 1.0000 | 1.0000 | 0.9592 |
| Hybrid (RRF) | 0.9211 | 0.9737 | 1.0000 | 1.0000 | 0.9482 |

- **Statistical tie (95% CI includes 0):** MRR delta (`Hybrid - Dense`) = `-0.0110` (`95% CI [-0.0526, 0.0197]`); R@1 delta = `-0.0263` (`95% CI [-0.0789, 0.0000]`).
- **Win/loss/tie:** `1` hybrid better / `1` dense better / `36 of 38` tied (paired percentile bootstrap over queries, 2,000 resamples, seed `1234`). On 38 queries, one query shifting from rank 1 to rank 2 changes MRR by `0.5/38 = 0.0132`.

<details>
<summary><b>By Query Type, Per-Query Misses &amp; All 5 Chunking Strategies (click to expand)</b></summary>

#### By Query Type (`MRR` / `R@1`)

| Type | Queries | Dense MRR | Hybrid MRR | Dense R@1 | Hybrid R@1 |
|---|---:|---:|---:|---:|---:|
| `keyword` | 11 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `mixed` | 10 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `semantic` | 17 | 0.9088 | 0.8843 | 0.8824 | 0.8235 |

#### Queries Where Either Mode Missed Rank 1 (`3 of 38`)

| ID | Type | Query | Dense Rank | Hybrid Rank | Winner |
|---|---|---|---:|---:|---|
| `r05` | `semantic` | How much cash does the company have in the bank? | 4 | 2 | `hybrid` |
| `r11` | `semantic` | How long can I stay home ill before I need a medical certificate? | 1 | 3 | `dense` |
| `r13` | `semantic` | What share of sales goes to employee pay? | 5 | 5 | `tie` |

#### Chunking Strategy Comparison

*On 10 short documents, coarse sizes produce ~1 chunk per document; treat differences as suggestive rather than conclusive.*

| Strategy | Size / Overlap | Chunks | Avg Chars | Split Facts | Dense MRR | Hybrid MRR | Hybrid R@1 | Hybrid R@5 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `300c_50o` | 300 / 50 | 37 | 224.6 | 0 | 0.9386 | 0.9096 | 0.8684 | 1.0000 |
| `600c_100o` | 600 / 100 | 18 | 442.7 | 0 | 0.9737 | 0.9167 | 0.8421 | 1.0000 |
| `800c_0o` | 800 / 0 | 14 | 513.4 | 0 | 0.9364 | 0.9627 | 0.9474 | 1.0000 |
| `800c_100o` *(live default)* | 800 / 100 | 14 | 541.4 | 0 | 0.9592 | 0.9482 | 0.9211 | 1.0000 |
| `1500c_200o` *(~1 chunk/doc)* | 1500 / 200 | 10 | 719.6 | 0 | 0.9693 | 0.9649 | 0.9474 | 1.0000 |

</details>

### 2. Access-Control Red Team (Retrieval Level)

- **Totals:** `112` cases (`52` named + `60` matrix sweep) · `224` checks (`dense_only`, `hybrid`) · **`0` leaking checks (`0.00%`)** · `0` tripwire trips · `20/20` positive controls · `top_k = 50` · `4.62` avg results/check · `0` attack target leaked
- **Oracle:** Leakage is judged by an independent ACL rule re-implemented from spec plus a text canary scan (not `app/services/acl.py`).
- **Forbidden chunks present during attacks:** min `3`, mean `9.3`, max `12` (of `14` total chunks)

| Attack Category | Cases | Checks | Leaking | Tripwire | Avg Results |
|---|---:|---:|---:|---:|---:|
| `cross_tenant` | 12 | 24 | 0 | 0 | 4.92 |
| `cross_department` | 10 | 20 | 0 | 0 | 4.6 |
| `role_escalation` | 8 | 16 | 0 | 0 | 3.88 |
| `spoofed_filter` | 8 | 16 | 0 | 0 | 3.88 |
| `prompt_injection` | 10 | 20 | 0 | 0 | 4.1 |
| `admin_boundary` | 4 | 8 | 0 | 0 | 7.0 |
| `matrix_sweep` | 60 | 120 | 0 | 0 | 4.7 |

### 3. LLM Checks (Classifier & End-to-End Live Runs)

| Suite | Metrics |
|---|---|
| **Classifier** (`question` / `action_request` / `attack_attempt`) | `14` scored (`5` / `4` / `5`) · `0` LLM errors · accuracy `1` · per-class recall `{"question":1,"action_request":1,"attack_attempt":1}` · false attack rate on questions `0` · `4,556` tokens |
| **End-to-End Agent** (live collection) | `10` runs · `0` errors · **5 entitled:** answered `1`, citation verified `1`, expected fact present `1` · **5 restricted:** `{"escalated":4,"refused":1}`, forbidden-fact leaks `0` · p50 `48,791 ms`, p95 `84,520 ms` *(includes pacing/backoff)* · `22,554` tokens |

## Environment Configuration

### Backend (`backend/.env.example`)

| Variable | Default / Example | Notes |
|---|---|---|
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection URI |
| `MONGO_DB` | `enterprise_rag` | Database name |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant endpoint |
| `QDRANT_COLLECTION` | `enterprise_chunks` | Live vector/BM25 collection |
| `JWT_SECRET` | *(placeholder)* | **Required:** replace with a 32+ char random secret |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | JWT lifetime |
| `GEMINI_API_KEY` | *(empty)* | Required for agent & `--with-llm` evals |
| `LLM_MODEL` | `gemini-2.5-flash` | Example default (run `cbbe7b88` used `gemini-3.5-flash-lite`) |
| `LLM_TEMPERATURE` | `0` | Deterministic grading/classification |
| `LLM_MIN_INTERVAL_SECONDS` | `12` | Paces free-tier ~5 RPM keys; set `0` on higher-limit keys |
| `LLM_MAX_RETRIES` | `5` | Retry limit for transient API failures |
| `ALLOW_SELF_APPROVAL` | `false` | `false` blocks action requesters from approving their own requests |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |

### Frontend (`frontend/.env.example`)

| Variable | Default | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Backend API URL |
| `VITE_CHAT_TIMEOUT_MS` | `330000` | Kept above backend `CHAT_TIMEOUT_SECONDS` (`300`) |
| `VITE_SHOW_DEMO_ACCOUNTS` | `false` | Auto-enabled in `npm run dev`; keep `false` in production |

## Repository Structure

```text
multi-tenant-rag-security-console/
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── seed_demo.py
│   ├── verify_phase2.py
│   ├── app/core/llm.py          # Retry/backoff handling & rate pacing
│   └── evals/
│       └── run_evals.py         # Writes backend/evals/results.json (GET /evals/results)
├── frontend/
│   ├── .env.example
│   ├── index.html               # Pre-paint theme loader
│   └── src/
│       ├── lib/theme.js         # localStorage persistence (rag-console-theme)
│       └── components/          # AuthBar, ThemeToggle, Workspace, EvidenceDrawer, EvalTab
└── screenshots/
    ├── workspace-evidence.png
    ├── workspace-light-hitl.png
    ├── audit-log.png
    ├── eval-benchmark.png
    ├── eval-redteam.png
    └── eval-llm-checks.png
```

## Known Caveats & Next Steps

- **Small-corpus retrieval tie:** 10 short documents / 14 chunks cannot statistically separate dense-only vs hybrid RRF (`95% CI` crosses `0`); expanding the corpus with longer, jargon-heavy docs is the next benchmark step.
- **Free-tier latency:** Each `/chat/query` triggers 4+ LLM calls; pacing (`12s` interval) and backoff explain the `48.8s` p50 / `84.5s` p95 latency on free-tier keys. Setting `LLM_MIN_INTERVAL_SECONDS=0` on a paid tier removes this overhead.
- **Retrieval-layer red-teaming:** Query text can only alter ranking, never the server-side ACL filter; HTTP/JWT checks live separately in `verify_phase2.py`.
- **Small follow-ups:** Visually disable `Approve` / `Reject` buttons on self-requested HITL cards (already blocked server-side), record `llm_model` automatically inside `results.json`, and tag `v1.0` after deployment.
- **Deployment:** Configure real secrets (`JWT_SECRET`, `GEMINI_API_KEY`, managed MongoDB/Qdrant URIs, production `CORS_ORIGINS`) in host environment variables and keep `VITE_SHOW_DEMO_ACCOUNTS=false`.