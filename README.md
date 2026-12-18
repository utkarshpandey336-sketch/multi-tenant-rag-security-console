# Enterprise-Safe Agentic RAG Platform (Phase 1: foundation)

Quick start (run from this folder):

    docker compose up -d
    cd backend
    python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env                                   # Windows: copy .env.example .env
    python seed_demo.py
    uvicorn app.main:app --reload

Swagger UI: http://localhost:8000/swagger  (note: /docs is the document list endpoint)
Demo password for all seeded users: Demo@12345
