"""Auth endpoints: register (new tenant), login, me, and admin user creation."""
import re
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pymongo.errors import DuplicateKeyError

from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    get_current_user,
    hash_password_async,
    require_roles,
    verify_password_async,
)
from app.db.mongo import get_db
from app.models.schemas import (
    CreateUserRequest,
    CurrentUser,
    Department,
    RegisterRequest,
    Role,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,29}$")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-")


def _user_out(doc: dict) -> UserOut:
    return UserOut(
        user_id=doc["_id"],
        tenant_id=doc["tenant_id"],
        email=doc["email"],
        full_name=doc["full_name"],
        role=doc["role"],
        department=doc["department"],
    )


def _new_user_doc(*, tenant_id, email, full_name, password_hash, role, department) -> dict:
    return {
        "_id": uuid4().hex,
        "tenant_id": tenant_id,
        "email": email.lower(),
        "full_name": full_name,
        "password_hash": password_hash,
        "role": role.value,
        "department": department.value,
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    }


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest):
    """Create a NEW company (tenant) and its first admin.

    Why this can't pick a role or join an existing tenant: if registration accepted
    a `role` or `tenant_id`, anyone could sign up as admin of someone else's company.
    Adding teammates is a separate, admin-only endpoint (POST /auth/users).
    """
    db = get_db()
    tenant_id = slugify(body.tenant_name)
    if not _SLUG_RE.match(tenant_id):
        raise HTTPException(422, "Tenant name must contain 2-30 letters/numbers")

    if await db.users.find_one({"email": body.email.lower()}, {"_id": 1}):
        raise HTTPException(409, "Email already registered")

    try:
        await db.tenants.insert_one(
            {"_id": tenant_id, "name": body.tenant_name, "created_at": datetime.now(timezone.utc)}
        )
    except DuplicateKeyError:
        raise HTTPException(409, "Tenant name already taken")

    user = _new_user_doc(
        tenant_id=tenant_id,
        email=body.email,
        full_name=body.full_name,
        password_hash=await hash_password_async(body.password),
        role=Role.admin,
        department=Department.general,
    )
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:  # lost a race on the email index; undo the tenant
        await db.tenants.delete_one({"_id": tenant_id})
        raise HTTPException(409, "Email already registered")
    return _user_out(user)


@router.post("/login", response_model=TokenResponse)
async def login(form: OAuth2PasswordRequestForm = Depends()):
    """OAuth2 password flow: Swagger's Authorize button sends `username` = email."""
    doc = await get_db().users.find_one({"email": form.username.strip().lower(), "is_active": True})

    # Always run one bcrypt verification, even for unknown emails (see DUMMY_HASH).
    ok = await verify_password_async(form.password, doc["password_hash"] if doc else DUMMY_HASH)
    if not doc or not ok:
        # Same message for "no such user" and "wrong password": don't reveal which.
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(doc)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser = Depends(get_current_user)):
    return UserOut(**user.model_dump())


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest, admin: CurrentUser = Depends(require_roles(Role.admin))
):
    """Admin adds a teammate. The tenant is taken from the ADMIN'S identity, never the
    request body, so an admin can only ever add users to their own company."""
    user = _new_user_doc(
        tenant_id=admin.tenant_id,
        email=body.email,
        full_name=body.full_name,
        password_hash=await hash_password_async(body.password),
        role=body.role,
        department=body.department,
    )
    try:
        await get_db().users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "Email already registered")
    return _user_out(user)
