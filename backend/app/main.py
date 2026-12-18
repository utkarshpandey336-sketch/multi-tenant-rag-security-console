"""FastAPI entrypoint: startup wiring, CORS, routers, and /health."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import audit, auth, chat, documents, search
from app.core.config import settings
from app.db.mongo import close_mongo, connect_mongo, ensure_indexes, get_db
from app.db.qdrant_setup import close_qdrant, get_qdrant, init_qdrant
from app.services.embeddings import embedder

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: connect, create indexes/collection, preload embedding models.
    db = await connect_mongo()
    await ensure_indexes(db)
    await init_qdrant()
    await asyncio.to_thread(embedder.load)  # warm up so the first upload isn't slow
    if not (settings.gemini_api_key and settings.llm_model):
        logging.getLogger(__name__).warning(
            "GEMINI_API_KEY / LLM_MODEL not set: /chat/query will return 503 until you add them to backend/.env"
        )
    yield
    # Shutdown
    await close_qdrant()
    await close_mongo()


# Swagger lives at /swagger because our document list endpoint is GET /docs
# (FastAPI's default Swagger path would collide with it).
app = FastAPI(
    title="Enterprise-Safe Agentic RAG Platform",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/swagger",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,  # explicit origins only; never "*" with auth
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(chat.router)    # /chat/query, /actions/pending, /actions/{id}/approve
app.include_router(audit.router)   # /audit/logs, /evals/results


@app.get("/health", tags=["system"])
async def health():
    """Reports each dependency separately so you can see exactly what is down."""
    status = {"api": "up", "mongo": "up", "qdrant": "up"}
    try:
        await get_db().command("ping")
    except Exception as exc:
        status["mongo"] = f"down: {exc.__class__.__name__}"
    try:
        await get_qdrant().get_collections()
    except Exception as exc:
        status["qdrant"] = f"down: {exc.__class__.__name__}"
    healthy = all(v == "up" for v in status.values())
    return JSONResponse(status_code=200 if healthy else 503, content=status)
