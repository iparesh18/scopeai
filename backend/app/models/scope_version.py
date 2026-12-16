"""The `scope_versions` table — every scope a brief has ever had, oldest to newest."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

from app.config.database import Base


# ---------------------------------------------------------------------------
# ScopeVersion  (one row = one saved copy of a brief's scope)
# How it works:
#   - The `briefs.scope` column always holds the CURRENT scope, so every other
#     step (documents, downloads, evals) keeps working unchanged.
#   - Each time the scope changes we also add a row here, numbered 1, 2, 3...
#     per brief:
#       source "ai"      -> POST /plan wrote it
#       source "edit"    -> the user saved changes (PUT /scope)
#       source "restore" -> the user brought back an older version
#   - Restoring never deletes or rewrites history: it copies the old scope
#     into a NEW version (like `git revert`, not `git reset`), so you can
#     always get back to anything you had.
#
# Why a separate table, not a column on `briefs`?
#   - History is naturally "many rows per brief" (one-to-many), like a
#     separate Mongoose model that stores a briefId reference.
#   - create_tables() can create a new table on startup, but it can't add a
#     column to a table that already exists. A new table needs no migration.
#
# Prisma equivalent:
#   model ScopeVersion {
#     id         String   @id @default(uuid())
#     brief_id   String
#     brief      Brief    @relation(fields: [brief_id], references: [id], onDelete: Cascade)
#     version    Int
#     source     String
#     note       String?
#     scope      Json
#     created_at DateTime @default(now())
#     @@unique([brief_id, version])
#     @@map("scope_versions")
#   }
# ---------------------------------------------------------------------------
class ScopeVersion(Base):
    __tablename__ = "scope_versions"
    # Two rows can't share the same (brief, version number) — like a compound unique index in Mongoose
    __table_args__ = (UniqueConstraint("brief_id", "version", name="uq_scope_versions_brief_version"),)

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # ForeignKey = a real link to briefs.id (like `ref: "Brief"` in Mongoose, but enforced by Postgres).
    # ondelete="CASCADE": deleting a brief deletes its versions too, so nothing is left orphaned.
    brief_id = Column(String, ForeignKey("briefs.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)  # 1, 2, 3... per brief
    source = Column(String, nullable=False)  # "ai" | "edit" | "restore"
    note = Column(String, nullable=True)  # e.g. "Restored from v2"
    scope = Column(JSONB, nullable=False)  # The full ProjectScope at that moment
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
