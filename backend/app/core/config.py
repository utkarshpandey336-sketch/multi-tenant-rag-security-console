"""Central settings, loaded once from environment variables / backend/.env.

Why: keeping every tunable in one validated object means a missing or weak
secret fails loudly at startup instead of silently at 2 a.m. in production.
"""
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory. Resolving .env relative to this file means the app finds
# its config no matter which directory you launch uvicorn from.
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Databases ---
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "enterprise_rag"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "enterprise_chunks"

    # --- Auth ---
    # Required (no default) and >= 32 chars: a guessable JWT secret lets anyone
    # forge an admin token, which would defeat every other security layer.
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # --- LLM (used from Phase 3) ---
    gemini_api_key: str = ""
    llm_model: str = ""

    # --- Embeddings (local CPU via FastEmbed) ---
    dense_model: str = "BAAI/bge-small-en-v1.5"
    dense_dim: int = 384  # must match the dense model's output size
    sparse_model: str = "Qdrant/bm25"

    # --- Ingestion defaults ---
    default_chunk_size: int = 800      # characters
    default_chunk_overlap: int = 100   # characters
    max_upload_mb: int = 10

    # --- CORS (comma separated) ---
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
