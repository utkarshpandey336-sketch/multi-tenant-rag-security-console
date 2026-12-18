"""Document endpoints: upload (admin/manager) and list (visibility-filtered)."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pathlib import Path

from app.core.config import settings
from app.core.security import get_current_user, require_roles
from app.db.mongo import get_db
from app.models.schemas import CurrentUser, Department, DocumentOut, Role
from app.services.acl import mongo_acl_query
from app.services.ingestion import IngestionError, ingest_document

router = APIRouter(prefix="/docs", tags=["documents"])


def _doc_out(d: dict) -> DocumentOut:
    return DocumentOut(
        doc_id=d["_id"],
        filename=d["filename"],
        department=d["department"],
        allowed_roles=d["allowed_roles"],
        chunk_count=d["chunk_count"],
        uploaded_by=d["uploaded_by"],
        created_at=d["created_at"],
    )


@router.post("/upload", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(..., description=".pdf, .md or .txt"),
    department: Department = Form(..., description="Which department owns this document"),
    allowed_roles: str = Form(
        "admin,manager,employee", description="Comma-separated roles that may read it"
    ),
    chunk_size: int | None = Form(None, ge=100, le=4000),
    chunk_overlap: int | None = Form(None, ge=0, le=1000),
    user: CurrentUser = Depends(require_roles(Role.admin, Role.manager)),
):
    # Managers can only publish to their own department or the shared "general" one.
    # Otherwise a finance manager could upload "HR policy" documents into HR's space.
    if user.role is Role.manager and department not in (Department.general, user.department):
        raise HTTPException(
            403, f"Managers can only upload to 'general' or their own department ({user.department.value})"
        )

    # Read at most limit+1 bytes: enough to detect "too big" without loading a huge body.
    max_bytes = settings.max_upload_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB limit")

    try:
        record = await ingest_document(
            tenant_id=user.tenant_id,  # from the authenticated identity, never from the form
            uploaded_by=user.user_id,
            filename=Path(file.filename or "upload").name,  # strip any path components
            content=content,
            department=department,
            allowed_roles=[r for r in allowed_roles.split(",")],
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
    except IngestionError as exc:
        raise HTTPException(422, str(exc))
    return _doc_out(record)


@router.get("", response_model=list[DocumentOut])
async def list_documents(user: CurrentUser = Depends(get_current_user)):
    """Same visibility rule as retrieval, expressed as a Mongo query."""
    cursor = get_db().documents.find(mongo_acl_query(user)).sort("created_at", -1).limit(200)
    return [_doc_out(d) async for d in cursor]
