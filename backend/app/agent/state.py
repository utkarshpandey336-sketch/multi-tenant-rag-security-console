"""Typed state that flows through the LangGraph agent.

LangGraph model in one paragraph: the graph holds ONE state dict. Each node reads
it and returns a PARTIAL update; LangGraph merges that update into the state.
Plain fields are overwritten. Fields declared with a reducer (`operator.add`) are
accumulated instead, which is how `trace_steps` and `total_tokens` grow as the run
passes through nodes (including loops).
"""
import operator
from typing import Annotated, TypedDict

from app.models.schemas import CurrentUser, RetrievedChunk


class AgentState(TypedDict, total=False):
    # ---- inputs (set once, never changed by nodes) ----
    # `user` is the exact Phase 1 CurrentUser object (user_id, tenant_id, email,
    # full_name, role, department). Nodes read it; the LLM never sees or edits it.
    user: CurrentUser
    original_query: str

    # ---- routing ----
    route: str                       # "question" | "action_request" | "attack_attempt"
    rewritten_query: str             # current search phrasing (changes on each retry)

    # ---- retrieval / grading loop ----
    retrieved_chunks: list[RetrievedChunk]  # latest retrieval only (already ACL-filtered)
    grade_passed: bool | None        # None until grade runs; then True/False
    retry_count: int                 # number of FAILED grades so far (see graph.py table)

    # ---- generation / verification ----
    draft_answer: str                # raw LLM answer, untrusted until verified
    verification: dict               # output of services.verifier.verify_citations

    # ---- action (HITL) path ----
    action_summary: str              # what classify understood the user wants done
    action_proposal: dict | None     # set when a pending_approval ticket is created

    # ---- result ----
    final_answer: str
    outcome: str                     # answered | escalated | refused | action_pending | action_denied
    escalation_reason: str           # insufficient_evidence | verification_failed | model_declined

    # ---- observability (accumulated across nodes by reducers) ----
    trace_steps: Annotated[list[dict], operator.add]
    total_tokens: Annotated[int, operator.add]
