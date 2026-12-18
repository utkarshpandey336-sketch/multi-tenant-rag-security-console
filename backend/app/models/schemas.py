"""Shared enums and API schemas.

Why enums: roles and departments are the vocabulary of our security model.
Making them closed enums means a typo like "managr" is rejected at the API edge
instead of becoming a silent hole in an access-control rule.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, EmailStr, Field, field_validator


class Role(str, Enum):
    admin = "admin"
    manager = "manager"
    employee = "employee"


class Department(str, Enum):
    engineering = "engineering"
    finance = "finance"
    hr = "hr"
    general = "general"


class CurrentUser(BaseModel):
    """The authenticated caller, rebuilt from the DB on every request."""

    user_id: str
    tenant_id: str
    email: str
    full_name: str
    role: Role
    department: Department


# ---------- Auth ----------
def _check_password(v: str) -> str:
    # bcrypt only looks at the first 72 BYTES; longer inputs are rejected so a
    # user can't believe a 100-char password is fully used when it isn't.
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes")
    return v


class RegisterRequest(BaseModel):
    """Self-service signup creates a NEW tenant; the caller becomes its admin."""

    tenant_name: str = Field(min_length=2, max_length=60)
    full_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8)

    _pw = field_validator("password")(_check_password)


class CreateUserRequest(BaseModel):
    """Admin-only: add a teammate to the admin's own tenant."""

    full_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8)
    role: Role = Role.employee
    department: Department = Department.general

    _pw = field_validator("password")(_check_password)


class UserOut(BaseModel):
    user_id: str
    tenant_id: str
    email: str
    full_name: str
    role: Role
    department: Department


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


# ---------- Documents ----------
class DocumentOut(BaseModel):
    doc_id: str
    filename: str
    department: Department
    allowed_roles: list[str]
    chunk_count: int
    uploaded_by: str
    created_at: datetime


# ---------- Search ----------
class RetrievedChunk(BaseModel):
    chunk_id: str
    doc_id: str
    filename: str
    department: str
    score: float
    text: str


class SearchResponse(BaseModel):
    query: str
    mode: str
    latency_ms: int
    results: list[RetrievedChunk]
