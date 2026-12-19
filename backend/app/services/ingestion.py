"""Document ingestion: extract text -> chunk -> embed -> store with ACL tags.

The security-critical idea: EVERY chunk carries its own access metadata
(tenant_id, department, allowed_roles) in the Qdrant payload. Retrieval later
filters on those fields, so the vector database itself enforces the boundary.
"""
import asyncio
import io
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader
from qdrant_client import models

from app.core.config import settings
from app.db.mongo import get_db
from app.db.qdrant_setup import get_qdrant
from app.models.schemas import Department
from app.services.acl import normalise_allowed_roles
from app.services.embeddings import embedder

ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt"}
UPSERT_BATCH = 64
# Fixed namespace -> the same chunk_id always maps to the same Qdrant point id.
_POINT_NS = uuid.UUID("6f1c2b0e-5a3d-4c57-9a52-1f6e7d3b9a10")


class IngestionError(ValueError):
    """Bad input (unsupported file, empty text...). The API maps this to HTTP 4xx."""


# ---------------------------------------------------------------- extraction
def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)          # collapse runs of spaces/tabs
    text = re.sub(r"\n{3,}", "\n\n", text)       # at most one blank line in a row
    return text.strip()


def extract_text(filename: str, content: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestionError(f"Unsupported file type '{ext}'. Allowed: .pdf, .md, .txt")

    if ext == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise IngestionError("Encrypted PDFs are not supported")
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except IngestionError:
            raise
        except Exception as exc:  # corrupt/odd PDFs raise many different errors
            raise IngestionError(f"Could not read PDF: {exc}") from exc
    else:
        text = content.decode("utf-8", errors="replace")

    text = normalize_text(text)
    if not text:
        raise IngestionError("No extractable text found (scanned PDFs need OCR, not supported)")
    return text


# ------------------------------------------------------------------ chunking
def _hard_split(text: str, size: int) -> list[str]:
    """Last resort for a sentence longer than `size`: pack words, slice giant tokens."""
    out: list[str] = []
    cur = ""
    for word in text.split():
        if len(word) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(word[i : i + size] for i in range(0, len(word), size))
            continue
        cand = f"{cur} {word}" if cur else word
        if len(cand) <= size:
            cur = cand
        else:
            out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out


def _split_long_paragraph(text: str, size: int) -> list[str]:
    """Split an over-long paragraph on sentence boundaries, packing up to `size`."""
    out: list[str] = []
    cur = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(sentence) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(_hard_split(sentence, size))
            continue
        cand = f"{cur} {sentence}" if cur else sentence
        if len(cand) <= size:
            cur = cand
        else:
            out.append(cur)
            cur = sentence
    if cur:
        out.append(cur)
    return out


def _overlap_tail(chunk: str, n: int) -> str:
    """Last ~n characters of a chunk, trimmed to start on a word boundary."""
    if n <= 0 or not chunk:
        return ""
    tail = chunk[-n:]
    if len(chunk) > n and not chunk[-n - 1].isspace():
        m = re.search(r"\s", tail)  # we sliced mid-word: drop the partial word
        tail = tail[m.end():] if m else ""
    return tail.strip()


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Paragraph-aware chunking with overlap.

    Why this design: splitting at paragraph/sentence boundaries keeps each chunk
    a coherent thought (better embeddings, better citations). The overlap repeats
    a little context across the boundary so an answer that straddles two chunks
    is still retrievable. chunk_size/overlap are tunable so Phase 4 can compare
    strategies with real metrics.
    """
    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100 characters")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    # 1) Break the text into units that each fit inside one chunk.
    units: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        units.extend([para] if len(para) <= chunk_size else _split_long_paragraph(para, chunk_size))

    # 2) Greedily pack units into chunks, seeding each new chunk with an overlap tail.
    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        chunks.append(current)
        tail = _overlap_tail(current, chunk_overlap)
        seeded = f"{tail}\n\n{unit}" if tail else unit
        current = seeded if len(seeded) <= chunk_size else unit  # drop overlap if it won't fit
    if current:
        chunks.append(current)
    return chunks


def _prepare(filename: str, content: bytes, size: int, overlap: int) -> list[str]:
    return chunk_text(extract_text(filename, content), size, overlap)


# ----------------------------------------------------------------- ingestion
async def build_chunk_points(
    *,
    tenant_id: str,
    doc_id: str,
    filename: str,
    content: bytes,
    department: Department,
    roles: list[str],
    chunk_size: int,
    chunk_overlap: int,
) -> tuple[list[str], list[models.PointStruct]]:
    """Extract -> chunk -> embed -> build Qdrant points carrying the ACL payload.

    Shared by the real upload path (`ingest_document`) and the evaluation harness, so
    the evals exercise the SAME chunking and payload construction production uses.
    `roles` must already be normalised (see acl.normalise_allowed_roles).
    Returns (chunk_texts, points). Raises ValueError/IngestionError on bad input.
    """
    chunks = await asyncio.to_thread(_prepare, filename, content, chunk_size, chunk_overlap)

    # Embedding is CPU-heavy: run it off the event loop so other requests keep flowing.
    dense, sparse = await asyncio.to_thread(embedder.embed_documents, chunks)

    points: list[models.PointStruct] = []
    for i, (text, d, s) in enumerate(zip(chunks, dense, sparse)):
        chunk_id = f"{doc_id}-c{i:03d}"  # human-readable id the LLM will cite as [chunk_id]
        points.append(
            models.PointStruct(
                id=str(uuid.uuid5(_POINT_NS, chunk_id)),
                vector={"dense": d, "bm25": s},
                payload={
                    # --- ACL metadata: what retrieval filters on ---
                    "tenant_id": tenant_id,
                    "department": department.value,
                    "allowed_roles": roles,
                    # --- identity / provenance ---
                    "doc_id": doc_id,
                    "chunk_id": chunk_id,
                    "chunk_index": i,
                    "filename": filename,
                    "text": text,
                },
            )
        )
    return chunks, points


async def ingest_document(
    *,
    tenant_id: str,
    uploaded_by: str,
    filename: str,
    content: bytes,
    department: Department,
    allowed_roles: list[str],
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> dict:
    """Ingest one document and return its metadata record.

    `tenant_id` always comes from the authenticated user (or the seed script),
    NEVER from request input, so a caller cannot plant chunks in someone else's tenant.
    """
    size = chunk_size or settings.default_chunk_size
    overlap = settings.default_chunk_overlap if chunk_overlap is None else chunk_overlap
    doc_id = uuid.uuid4().hex[:12]
    try:
        roles = normalise_allowed_roles(allowed_roles)
        chunks, points = await build_chunk_points(
            tenant_id=tenant_id, doc_id=doc_id, filename=filename, content=content,
            department=department, roles=roles, chunk_size=size, chunk_overlap=overlap,
        )
    except ValueError as exc:  # includes IngestionError
        raise IngestionError(str(exc)) from exc

    record = {
        "_id": doc_id,
        "tenant_id": tenant_id,
        "filename": filename,
        "department": department.value,
        "allowed_roles": roles,
        "uploaded_by": uploaded_by,
        "chunk_count": len(chunks),
        "char_count": sum(len(c) for c in chunks),
        "chunk_size": size,
        "chunk_overlap": overlap,
        "status": "ready",
        "created_at": datetime.now(timezone.utc),
    }

    qdrant = get_qdrant()
    try:
        for start in range(0, len(points), UPSERT_BATCH):
            await qdrant.upsert(
                collection_name=settings.qdrant_collection,
                points=points[start : start + UPSERT_BATCH],
                wait=True,
            )
        await get_db().documents.insert_one(record)
    except Exception:
        # Two stores can't share a transaction, so if the second write fails we
        # delete the first one's points. Otherwise we'd leave "ghost" chunks that
        # are searchable but appear in no document list.
        await qdrant.delete(
            collection_name=settings.qdrant_collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))]
                )
            ),
        )
        raise

    record["doc_id"] = doc_id
    return record
