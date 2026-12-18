"""Password hashing, JWT handling, and the FastAPI auth dependencies.

Security model in one paragraph: the JWT only proves WHO the caller is. On every
request we reload the user from MongoDB and use the DB's role/department/tenant,
not the token's copies. So demoting or deactivating a user takes effect on their
very next request, even though their old token hasn't expired.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.core.config import settings
from app.db.mongo import get_db
from app.models.schemas import CurrentUser, Department, Role

# tokenUrl makes the "Authorize" button in Swagger UI log in via /auth/login.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


# ---------- Passwords ----------
def hash_password(plain: str) -> str:
    # bcrypt is deliberately slow (cost 12) so stolen hashes are expensive to crack.
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:  # malformed hash or over-long password
        return False


# Verified against when an email doesn't exist, so "unknown email" and "wrong
# password" take the same time. Otherwise response timing reveals which emails
# are registered (user enumeration).
DUMMY_HASH = hash_password("timing-equalizer-not-a-real-password")


async def hash_password_async(plain: str) -> str:
    # bcrypt is CPU-bound (~0.2s); run it in a thread so the event loop keeps serving.
    return await asyncio.to_thread(hash_password, plain)


async def verify_password_async(plain: str, hashed: str) -> bool:
    return await asyncio.to_thread(verify_password, plain, hashed)


# ---------- JWT ----------
def create_access_token(user_doc: dict) -> tuple[str, int]:
    """Return (token, expires_in_seconds). Claims mirror what the spec requires."""
    now = datetime.now(timezone.utc)
    expires = timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": user_doc["_id"],  # user_id
        "tenant_id": user_doc["tenant_id"],
        "role": user_doc["role"],
        "department": user_doc["department"],
        "iat": now,
        "exp": now + expires,
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, int(expires.total_seconds())


def decode_access_token(token: str) -> dict:
    # `algorithms=[...]` is pinned: never let the token choose its own algorithm
    # (the classic "alg: none" / algorithm-confusion attack).
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


# ---------- Dependencies ----------
async def get_current_user(token: str = Depends(oauth2_scheme)) -> CurrentUser:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise unauthorized

    user_id = payload.get("sub")
    if not user_id:
        raise unauthorized

    # Authoritative lookup: DB values win over token claims (see module docstring).
    doc = await get_db().users.find_one({"_id": user_id, "is_active": True})
    if not doc or doc["tenant_id"] != payload.get("tenant_id"):
        raise unauthorized

    return CurrentUser(
        user_id=doc["_id"],
        tenant_id=doc["tenant_id"],
        email=doc["email"],
        full_name=doc["full_name"],
        role=Role(doc["role"]),
        department=Department(doc["department"]),
    )


def require_roles(*allowed: Role):
    """Dependency factory: `Depends(require_roles(Role.admin, Role.manager))`.

    401 = "we don't know who you are"; 403 = "we know you, and the answer is no".
    """

    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {', '.join(r.value for r in allowed)}",
            )
        return user

    return checker
