"""Agent chat endpoint + the human-in-the-loop approval endpoints."""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from app.agent.graph import agent_graph, initial_state
from app.core.config import settings
from app.core.llm import LLMError
from app.core.security import get_current_user, require_roles
from app.db.mongo import get_db
from app.models.schemas import CurrentUser, Role

log = logging.getLogger(__name__)
router = APIRouter(tags=["agent"])


# ------------------------------------------------------------------ schemas
class ChatRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)


class CitationOut(BaseModel):
    chunk_id: str
    doc_id: str
    filename: str
    department: str
    text: str


class ActionOut(BaseModel):
    action_id: str
    status: str
    action_type: str
    summary: str
    department: str


class ChatResponse(BaseModel):
    answer: str
    route: str | None
    outcome: str | None
    citation_verified: bool | None
    citations: list[CitationOut]
    action: ActionOut | None
    rewritten_query: str | None
    retry_count: int
    latency_ms: int
    total_tokens: int
    trace: list[dict]
    audit_id: str


class PendingActionOut(BaseModel):
    action_id: str
    department: str
    requested_by: str
    requested_by_email: str
    action_type: str
    action_summary: str
    status: str
    created_at: datetime


class DecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class DecisionOut(BaseModel):
    action_id: str
    status: str
    decided_by: str
    decided_at: datetime
    note: str | None


# ------------------------------------------------------------------- audit
async def _write_audit(
    user: CurrentUser, query: str, state: dict | None, latency_ms: int, error: str | None
) -> str:
    """Write ONE audit record per run: normal answers, attacks, actions and failures.

    Deliberately NOT stored: the answer text and any chunk text. An admin's queries can
    surface content that managers may not see, and managers can read the audit log, so
    the log keeps ids and metadata only (enough to reconstruct who/what/when).
    Not wrapped in try/except on purpose: if we can't audit, we fail the request.
    """
    state = state or {}
    verification = state.get("verification")
    trace = state.get("trace_steps", [])
    proposal = state.get("action_proposal")
    audit_id = uuid4().hex
    await get_db().audit_logs.insert_one(
        {
            "_id": audit_id,
            "user_id": user.user_id,
            "user_email": user.email,
            "tenant_id": user.tenant_id,
            "role": user.role.value,
            "department": user.department.value,
            "query": query,
            "route": state.get("route"),                      # classifier decision
            "outcome": state.get("outcome", "error" if error else None),
            "route_taken": ">".join(s["node"] for s in trace),  # nodes actually visited, in order
            "rewritten_query": state.get("rewritten_query"),
            "retry_count": state.get("retry_count", 0),
            "retrieved_chunk_ids": [c.chunk_id for c in state.get("retrieved_chunks", [])],
            "cited_chunk_ids": (verification["valid_citations"] + verification["invalid_citations"]) if verification else [],
            "invalid_citation_ids": verification["invalid_citations"] if verification else [],
            "citation_verified": verification["verified"] if verification else None,  # None = never reached verify
            "escalation_reason": state.get("escalation_reason"),
            "action_id": proposal["action_id"] if proposal else None,
            "latency_ms": latency_ms,
            "total_tokens": state.get("total_tokens", 0),
            "trace_steps": trace,
            "error": error,
            "created_at": datetime.now(timezone.utc),
        }
    )
    return audit_id


# --------------------------------------------------------------------- chat
@router.post("/chat/query", response_model=ChatResponse)
async def chat_query(body: ChatRequest, user: CurrentUser = Depends(get_current_user)):
    query = body.query.strip()
    started = time.perf_counter()
    state: dict | None = None
    error: str | None = None

    try:
        # ainvoke runs the whole graph (all nodes, loops included) and returns final state.
        state = await asyncio.wait_for(
            agent_graph.ainvoke(initial_state(user, query), config={"recursion_limit": 30}),
            timeout=settings.chat_timeout_seconds,
        )
    except LLMError as exc:
        error = f"llm_error: {exc}"
    except asyncio.TimeoutError:
        error = "timeout"

    latency_ms = int((time.perf_counter() - started) * 1000)
    audit_id = await _write_audit(user, query, state, latency_ms, error)

    if error:
        code = 504 if error == "timeout" else 503
        raise HTTPException(code, f"The assistant is temporarily unavailable ({error.split(':')[0]}). Reference: {audit_id}")

    verification = state.get("verification")
    valid = set(verification["valid_citations"]) if verification and verification["verified"] else set()
    citations = [
        CitationOut(chunk_id=c.chunk_id, doc_id=c.doc_id, filename=c.filename, department=c.department, text=c.text)
        for c in state.get("retrieved_chunks", [])
        if c.chunk_id in valid
    ]
    proposal = state.get("action_proposal")
    return ChatResponse(
        answer=state["final_answer"],
        route=state.get("route"),
        outcome=state.get("outcome"),
        citation_verified=verification["verified"] if verification else None,
        citations=citations,
        action=ActionOut(**proposal) if proposal else None,
        rewritten_query=state.get("rewritten_query"),
        retry_count=state.get("retry_count", 0),
        latency_ms=latency_ms,
        total_tokens=state.get("total_tokens", 0),
        trace=state.get("trace_steps", []),
        audit_id=audit_id,
    )


# ------------------------------------------------------- HITL: pending actions
def _approver_scope(user: CurrentUser) -> dict:
    """Admins see the whole tenant; managers only their department + 'general'."""
    scope: dict = {"tenant_id": user.tenant_id}  # tenant scope is ALWAYS applied
    if user.role is Role.manager:
        scope["department"] = {"$in": [user.department.value, "general"]}
    return scope


def _pending_out(d: dict) -> PendingActionOut:
    return PendingActionOut(
        action_id=d["_id"], department=d["department"], requested_by=d["requested_by"],
        requested_by_email=d["requested_by_email"], action_type=d["action_type"],
        action_summary=d["action_summary"], status=d["status"], created_at=d["created_at"],
    )


@router.get("/actions/pending", response_model=list[PendingActionOut])
async def list_pending_actions(user: CurrentUser = Depends(require_roles(Role.admin, Role.manager))):
    query = {**_approver_scope(user), "status": "pending_approval"}
    cursor = get_db().pending_actions.find(query).sort("created_at", -1).limit(100)
    return [_pending_out(d) async for d in cursor]


@router.post("/actions/{action_id}/approve", response_model=DecisionOut)
async def decide_action(
    action_id: str,
    body: DecisionRequest,
    user: CurrentUser = Depends(require_roles(Role.admin, Role.manager)),
):
    """Approve or reject a pending action.

    This build RECORDS the human decision (who, when, why). It does not call any
    external ticketing system; an integration would hook in right after the update.

    One atomic find_one_and_update does the status check AND the authorisation
    scope together. Two people clicking Approve at once can't both win: only one
    matches `status == pending_approval`, the other gets 409.
    """
    flt = {**_approver_scope(user), "_id": action_id, "status": "pending_approval"}
    if not settings.allow_self_approval:
        flt["requested_by"] = {"$ne": user.user_id}  # two-person rule

    now = datetime.now(timezone.utc)
    updated = await get_db().pending_actions.find_one_and_update(
        flt,
        {"$set": {"status": body.decision, "decided_by": user.user_id, "decided_at": now, "decision_note": body.note}},
        return_document=ReturnDocument.AFTER,
    )
    if updated:
        return DecisionOut(
            action_id=action_id, status=updated["status"], decided_by=user.user_id,
            decided_at=now, note=body.note,
        )

    # No match: work out why, so the caller gets an accurate status code.
    existing = await get_db().pending_actions.find_one({"_id": action_id, "tenant_id": user.tenant_id})
    if not existing:
        raise HTTPException(404, "Action not found")  # also what other tenants' ids look like
    if existing["status"] != "pending_approval":
        raise HTTPException(409, f"Action already {existing['status']}")
    if not settings.allow_self_approval and existing["requested_by"] == user.user_id:
        raise HTTPException(403, "You cannot approve your own request; ask another approver")
    raise HTTPException(403, "This action belongs to a department you can't approve for")
