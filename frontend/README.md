# RAG Security Console (frontend)

React + Vite + Tailwind CSS v4. Talks to the FastAPI backend in `../backend`.

    cd frontend
    npm install
    npm run dev          # http://127.0.0.1:5173  (port is fixed: the backend CORS allow-list needs it)

Backend must be running first (`uvicorn app.main:app --reload` from `backend\`, default http://127.0.0.1:8000).

## Config (optional, see .env.example)
| Variable | Default | Purpose |
|---|---|---|
| VITE_API_BASE_URL | http://127.0.0.1:8000 | API origin |
| VITE_CHAT_TIMEOUT_MS | 330000 | /chat/query can take 40-95s on free-tier pacing |
| VITE_SHOW_DEMO_ACCOUNTS | false | demo buttons always show in `npm run dev`; this shows them in a build too |

## Tabs
* **Agentic Workspace**: run the agent, execution trace, clickable [chunk_id] citations, evidence drawer, approvals queue.
* **Knowledge Base**: documents you may read; upload for managers/admins.
* **Security Audit Log**: filterable run history (managers/admins).
* **Evaluation Benchmark**: renders `backend/evals/results.json` via `GET /evals/results` (managers/admins).

The demo-account buttons embed the seeded demo password from `backend/seed_demo.py`. They are for local development only.
