"""Secure hybrid retrieval: dense + BM25 fused with Reciprocal Rank Fusion (RRF).

Two modes:
  "hybrid"      -> production path (what the agent will use)
  "dense_only"  -> baseline for the Phase 4 evaluation ("hybrid improved recall by X%")
"""
import asyncio
import logging

from qdrant_client import models

from app.core.config import settings
from app.db.qdrant_setup import get_qdrant
from app.models.schemas import CurrentUser, RetrievedChunk
from app.services.acl import can_access, qdrant_acl_filter
from app.services.embeddings import embedder

log = logging.getLogger(__name__)


def _tenant_idf_params(tenant_id: str) -> models.SearchParams | None:
    """Scope BM25's IDF statistics to the caller's tenant (Qdrant 1.19+).

    Why it matters: IDF = how rare a word is across the corpus. By default that is
    computed over ALL tenants, so another company's documents would shift this
    tenant's keyword ranking (a subtle cross-tenant side channel, and also just
    worse relevance: Acme's rare word may be common at Globex). Passing a corpus
    filter makes rarity be computed from this tenant's documents only.
    """
    if not hasattr(models, "IdfCorpusParams"):  # older client: degrade gracefully
        log.warning("qdrant-client too old for per-tenant IDF; using collection-wide IDF")
        return None
    return models.SearchParams(
        idf=models.IdfCorpusParams(
            corpus=models.Filter(
                must=[
                    models.FieldCondition(
                        key="tenant_id", match=models.MatchValue(value=tenant_id)
                    )
                ]
            )
        )
    )


async def hybrid_search(
    query: str,
    user: CurrentUser,
    top_k: int = 5,
    mode: str = "hybrid",
    collection: str | None = None,
) -> list[RetrievedChunk]:
    """`collection` defaults to the live collection; only the eval harness overrides it."""
    if mode not in ("hybrid", "dense_only"):
        raise ValueError("mode must be 'hybrid' or 'dense_only'")

    # The ACL filter is built from the AUTHENTICATED user, never from request params.
    acl = qdrant_acl_filter(user)
    dense_vec, sparse_vec = await asyncio.to_thread(embedder.embed_query, query)
    client = get_qdrant()
    collection = collection or settings.qdrant_collection

    # A query made only of stop-words yields an empty sparse vector; fall back to dense.
    use_hybrid = mode == "hybrid" and len(sparse_vec.indices) > 0

    if not use_hybrid:
        response = await client.query_points(
            collection_name=collection,
            query=dense_vec,
            using="dense",
            query_filter=acl,
            limit=top_k,
            with_payload=True,
        )
    else:
        # Each branch fetches more candidates than we return, so RRF has overlap to work with.
        branch_limit = max(top_k * 4, 20)
        response = await client.query_points(
            collection_name=collection,
            prefetch=[
                # Branch 1: semantic. The ACL filter is INSIDE the branch.
                models.Prefetch(
                    query=dense_vec, using="dense", filter=acl, limit=branch_limit
                ),
                # Branch 2: keyword (BM25). SAME filter, plus tenant-scoped IDF.
                models.Prefetch(
                    query=sparse_vec,
                    using="bm25",
                    filter=acl,
                    limit=branch_limit,
                    params=_tenant_idf_params(user.tenant_id),
                ),
            ],
            # RRF combines the two RANKED lists: score = sum(1 / (k + rank)). It only
            # uses ranks, so we never have to reconcile cosine scores with BM25 scores.
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            # Belt and braces: the filter again on the fused result. It cannot add
            # anything (both branches were already filtered) but costs nothing.
            query_filter=acl,
            limit=top_k,
            with_payload=True,
        )

    chunks: list[RetrievedChunk] = []
    for point in response.points:
        p = point.payload or {}
        # TRIPWIRE, not a filter: the Qdrant filter should make this impossible.
        # If it ever fires, a bug let a forbidden chunk through. Fail loudly
        # rather than return data the user may not see.
        if not can_access(
            user,
            tenant_id=p.get("tenant_id", ""),
            department=p.get("department", ""),
            allowed_roles=p.get("allowed_roles", []),
        ):
            log.critical("ACL tripwire: chunk %s returned to %s", p.get("chunk_id"), user.email)
            raise RuntimeError("Access-control violation detected in retrieval results")
        chunks.append(
            RetrievedChunk(
                chunk_id=p["chunk_id"],
                doc_id=p["doc_id"],
                filename=p["filename"],
                department=p["department"],
                score=float(point.score),
                text=p["text"],
            )
        )
    return chunks
