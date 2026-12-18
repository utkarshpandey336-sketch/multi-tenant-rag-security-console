"""Audit log viewer and eval results."""
import json

from fastapi import APIRouter, Depends, Query

from app.core.config import BACKEND_DIR
from app.core.security import require_roles
from app.db.mongo import get_db
from app.models.schemas import CurrentUser, Role

router = APIRouter(tags=["audit"])

EVAL_RESULTS_PATH = BACKEND_DIR / "evals" / "results.json"


@router.get("/audit/logs")
async def audit_logs(
    route: str | None = Query(None, description="question | action_request | attack_attempt"),
    outcome: str | None = Query(None, description="answered | escalated | refused | action_pending | action_denied | error"),
    user_id: str | None = None,
    verified: bool | None = Query(None, description="filter on citation_verified"),
    limit: int = Query(50, ge=1, le=100),
    skip: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_roles(Role.admin, Role.manager)),
):
    # Tenant scope is ALWAYS applied first: nobody can read another company's logs.
    flt: dict = {"tenant_id": user.tenant_id}
    if user.role is Role.manager:
        # Managers see their department + 'general', but never admins' records: an
        # admin (department 'general') can query content managers aren't cleared for.
        flt["department"] = {"$in": [user.department.value, "general"]}
        flt["role"] = {"$ne": Role.admin.value}
    if route:
        flt["route"] = route
    if outcome:
        flt["outcome"] = outcome
    if user_id:
        flt["user_id"] = user_id
    if verified is not None:
        flt["citation_verified"] = verified

    col = get_db().audit_logs
    total = await col.count_documents(flt)
    items = []
    async for d in col.find(flt).sort("created_at", -1).skip(skip).limit(limit):
        d["audit_id"] = d.pop("_id")
        items.append(d)
    return {"total": total, "limit": limit, "skip": skip, "items": items}


@router.get("/evals/results")
async def eval_results(user: CurrentUser = Depends(require_roles(Role.admin, Role.manager))):
    """Serves backend/evals/results.json once the Phase 4 benchmark has produced it."""
    if not EVAL_RESULTS_PATH.exists():
        return {"status": "not_run", "results": []}
    try:
        return json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "error", "results": [], "detail": "results.json is unreadable"}
