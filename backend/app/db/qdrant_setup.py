"""Qdrant client + collection setup.

One collection holds every tenant's chunks. Isolation comes from a payload
filter that is ALWAYS applied at query time (see services/acl.py), not from
separate collections. `is_tenant=True` tells Qdrant to physically co-locate each
tenant's vectors, so tenant-filtered queries stay fast as the data grows.
"""
import logging

from qdrant_client import AsyncQdrantClient, models

from app.core.config import settings

log = logging.getLogger(__name__)

_client: AsyncQdrantClient | None = None


async def init_qdrant() -> AsyncQdrantClient:
    global _client
    _client = AsyncQdrantClient(url=settings.qdrant_url)
    await ensure_collection(_client)
    return _client


def get_qdrant() -> AsyncQdrantClient:
    if _client is None:
        raise RuntimeError("Qdrant is not initialised. Call init_qdrant() first.")
    return _client


async def close_qdrant() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


async def ensure_collection(client: AsyncQdrantClient, name: str | None = None) -> None:
    """Create the collection (default: the live one) with the same schema and indexes.

    `name` lets the evaluation harness build throw-away collections with an identical
    schema without ever touching the live `enterprise_chunks` collection.
    """
    name = name or settings.qdrant_collection

    if not await client.collection_exists(name):
        await client.create_collection(
            collection_name=name,
            # Dense semantic vectors: cosine similarity suits normalised BGE embeddings.
            vectors_config={
                "dense": models.VectorParams(
                    size=settings.dense_dim, distance=models.Distance.COSINE
                )
            },
            # Sparse BM25 keyword vectors. Modifier.IDF makes Qdrant apply
            # inverse-document-frequency weighting at query time, so rare words
            # ("PCI-DSS") outrank common ones ("the"). Retrieval can then scope IDF
            # statistics per tenant (see services/retriever.py).
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        log.info("Created Qdrant collection '%s'", name)

    # Payload indexes make filtered search fast. Qdrant ignores re-creating one
    # that already exists, so this block is safe on every startup.
    await client.create_payload_index(
        collection_name=name,
        field_name="tenant_id",
        field_schema=models.KeywordIndexParams(
            type=models.KeywordIndexType.KEYWORD, is_tenant=True
        ),
    )
    for field in ("allowed_roles", "department", "doc_id"):
        await client.create_payload_index(
            collection_name=name,
            field_name=field,
            field_schema=models.PayloadSchemaType.KEYWORD,
        )
