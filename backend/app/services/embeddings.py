"""Local CPU embeddings via FastEmbed: dense (semantic) + BM25 (keyword).

Why two vectors per chunk (hybrid search):
  * Dense  -> finds meaning ("time off" ~ "vacation policy") but can miss exact
              identifiers, error codes and names.
  * Sparse -> BM25 finds exact terms ("PCI-DSS", "INC-2041") but not synonyms.
  Fusing both (RRF) is more reliable than either alone. We measure that in Phase 4.

Models download once (~100-200 MB) into a local cache on first run, then work offline.
"""
import logging
import threading

from qdrant_client import models

from app.core.config import settings

log = logging.getLogger(__name__)


class Embedder:
    def __init__(self) -> None:
        self._dense = None
        self._sparse = None
        self._lock = threading.Lock()

    def load(self) -> None:
        """Load models once. Thread-safe; called at startup so first request isn't slow."""
        with self._lock:
            if self._dense is not None:
                return
            # Imported here so importing this module stays cheap (and testable).
            from fastembed import SparseTextEmbedding, TextEmbedding

            log.info("Loading embedding models (first run downloads them)...")
            self._dense = TextEmbedding(model_name=settings.dense_model)
            self._sparse = SparseTextEmbedding(model_name=settings.sparse_model)
            log.info("Embedding models ready")

    @staticmethod
    def _to_sparse(emb) -> models.SparseVector:
        return models.SparseVector(indices=emb.indices.tolist(), values=emb.values.tolist())

    def embed_documents(
        self, texts: list[str]
    ) -> tuple[list[list[float]], list[models.SparseVector]]:
        """Embed chunk texts for storage. CPU-bound: call via asyncio.to_thread."""
        self.load()
        dense = [v.tolist() for v in self._dense.embed(texts, batch_size=32)]
        sparse = [self._to_sparse(e) for e in self._sparse.embed(texts, batch_size=32)]
        return dense, sparse

    def embed_query(self, text: str) -> tuple[list[float], models.SparseVector]:
        """Embed a search query. Uses query_embed: BM25 treats queries differently
        from documents (no length normalisation), so don't reuse embed_documents."""
        self.load()
        dense = next(iter(self._dense.query_embed(text))).tolist()
        sparse = self._to_sparse(next(iter(self._sparse.query_embed(text))))
        return dense, sparse


embedder = Embedder()
