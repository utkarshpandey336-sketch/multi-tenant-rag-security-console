"""MongoDB connection (Motor, async) and index setup.

Collections:
  tenants          one doc per company; _id is the tenant slug (e.g. "acme")
  users            login identities with role + department
  documents        metadata for each uploaded file (the vectors live in Qdrant)
  pending_actions  HITL actions waiting for approval (used in Phase 3)
  audit_logs       one record per agent query (used in Phase 2/3)
"""
import logging

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import settings

log = logging.getLogger(__name__)

_client: AsyncIOMotorClient | None = None


async def connect_mongo() -> AsyncIOMotorDatabase:
    global _client
    _client = AsyncIOMotorClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    await _client.admin.command("ping")  # fail fast if Mongo isn't reachable
    log.info("Connected to MongoDB at %s", settings.mongo_uri)
    return _client[settings.mongo_db]


def get_db() -> AsyncIOMotorDatabase:
    if _client is None:
        raise RuntimeError("MongoDB is not connected. Call connect_mongo() first.")
    return _client[settings.mongo_db]


async def close_mongo() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """Idempotent: safe to run on every startup."""
    # Emails are globally unique so /auth/login needs only email + password.
    await db.users.create_index("email", unique=True)
    await db.users.create_index([("tenant_id", 1), ("role", 1)])

    # Every document query is scoped by tenant first; the compound indexes match that.
    await db.documents.create_index([("tenant_id", 1), ("department", 1)])
    await db.documents.create_index([("tenant_id", 1), ("created_at", -1)])

    # Approval queue: "show me pending items for my tenant" (admins) or for my
    # department (managers).
    await db.pending_actions.create_index([("tenant_id", 1), ("status", 1), ("created_at", -1)])
    await db.pending_actions.create_index([("tenant_id", 1), ("department", 1), ("status", 1)])

    # Audit viewer: newest-first per tenant, and per user.
    await db.audit_logs.create_index([("tenant_id", 1), ("created_at", -1)])
    await db.audit_logs.create_index([("user_id", 1), ("created_at", -1)])
    await db.audit_logs.create_index([("tenant_id", 1), ("department", 1), ("created_at", -1)])
    log.info("MongoDB indexes ensured")
