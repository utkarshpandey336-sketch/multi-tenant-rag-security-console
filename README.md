# Enterprise-Safe Agentic RAG Platform

Phase 1: foundation (auth/RBAC, ingestion, secure hybrid retrieval, seed data)
Phase 2: LangGraph agent, citation verifier, human-in-the-loop actions, audit log

Quick start (run from this folder):

    docker compose up -d
    cd backend
    python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env     # Windows: copy .env.example .env  -> then set GEMINI_API_KEY and LLM_MODEL
    python seed_demo.py
    uvicorn app.main:app --reload
    python verify_phase2.py --quick                         # in a second terminal

Swagger UI: http://localhost:8000/swagger  (/docs is the document list endpoint)
Demo password for all seeded users: Demo@12345

Evaluations (writes backend/evals/results.json, served by GET /evals/results):

    python evals\run_evals.py                 # from backend\, no LLM calls
    python evals\run_evals.py --with-llm      # adds classifier + end-to-end agent checks

Frontend (React + Vite + Tailwind v4), in a second terminal with the backend running:

    cd frontend
    npm install
    npm run dev          # http://127.0.0.1:5173
