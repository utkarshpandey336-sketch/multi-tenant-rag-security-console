"""Debug search endpoint so you can SEE access control working before the agent exists.

Phase 2 will route this through the audit log; the agent (Phase 3) calls the same
`hybrid_search` function directly.
"""
import time
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.core.security import get_current_user
from app.models.schemas import CurrentUser, SearchResponse
from app.services.retriever import hybrid_search

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse)
async def search(
    q: str = Query(..., min_length=2, max_length=500, description="Search query"),
    mode: Literal["hybrid", "dense_only"] = "hybrid",
    top_k: int = Query(5, ge=1, le=20),
    user: CurrentUser = Depends(get_current_user),
):
    started = time.perf_counter()
    results = await hybrid_search(q, user, top_k=top_k, mode=mode)
    return SearchResponse(
        query=q,
        mode=mode,
        latency_ms=int((time.perf_counter() - started) * 1000),
        results=results,
    )
