"""The single source of truth for "who may see which chunk".

The rule (from the project spec) -- a user may access a chunk ONLY if ALL hold:
    1. chunk.tenant_id == user.tenant_id
    2. user.role in chunk.allowed_roles
    3. chunk.department == "general"  OR  chunk.department == user.department
       OR  user.role == "admin"

The same rule is expressed three ways below (Python / Qdrant / Mongo). They MUST
stay equivalent. Keeping them side by side in one file makes that easy to review.
"""
from qdrant_client import models

from app.models.schemas import CurrentUser, Department, Role


def can_access(
    user: CurrentUser, *, tenant_id: str, department: str, allowed_roles: list[str]
) -> bool:
    """Pure-Python version. Used as a tripwire after retrieval and for citation checks."""
    if tenant_id != user.tenant_id:
        return False
    if user.role.value not in allowed_roles:
        return False
    if user.role is Role.admin:
        return True
    return department in (Department.general.value, user.department.value)


def qdrant_acl_filter(user: CurrentUser) -> models.Filter:
    """Qdrant version. Applied INSIDE every Prefetch branch, before any scoring/fusion.

    Why inside, not after: post-filtering retrieves the top-k first and deletes
    forbidden hits afterwards. That leaks through ranking side effects, returns
    too few results, and one bug away from showing a forbidden chunk. Filtering
    during the vector search means forbidden chunks are never even candidates.
    """
    must: list[models.Condition] = [
        models.FieldCondition(key="tenant_id", match=models.MatchValue(value=user.tenant_id)),
        # `allowed_roles` is an array in the payload; MatchValue matches if ANY element equals it.
        models.FieldCondition(
            key="allowed_roles", match=models.MatchValue(value=user.role.value)
        ),
    ]
    if user.role is not Role.admin:
        # Non-admins see the shared "general" department plus their own.
        departments = sorted({Department.general.value, user.department.value})
        must.append(
            models.FieldCondition(key="department", match=models.MatchAny(any=departments))
        )
    return models.Filter(must=must)


def mongo_acl_query(user: CurrentUser) -> dict:
    """MongoDB version, used to list documents (GET /docs) with the same visibility rule."""
    query: dict = {"tenant_id": user.tenant_id, "allowed_roles": user.role.value}
    if user.role is not Role.admin:
        query["department"] = {"$in": sorted({Department.general.value, user.department.value})}
    return query


def normalise_allowed_roles(roles: list[str]) -> list[str]:
    """Validate, de-duplicate, and ALWAYS include admin.

    Why force admin in: the rule requires `role in allowed_roles` for everyone, so
    without this an admin could be locked out of a document they uploaded.
    """
    valid = {r.value for r in Role}
    cleaned = {r.strip().lower() for r in roles if r.strip()}
    unknown = cleaned - valid
    if unknown:
        raise ValueError(f"Unknown role(s): {', '.join(sorted(unknown))}")
    cleaned.add(Role.admin.value)
    return sorted(cleaned)
