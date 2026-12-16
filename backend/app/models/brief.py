"""The `briefs` table — like models/Brief.js with mongoose.model("Brief", briefSchema)."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB

from app.config.database import Base


# ---------------------------------------------------------------------------
# Brief  (one row = one client project going through ScopeAI)
# How it works:
#   - Each step of the workflow fills in one more column on the same row:
#       POST /briefs            -> raw_text and s3_key
#       POST /extract           -> needs
#       GET  /questions         -> questions   (POST /answers fills in the answers)
#       POST /plan              -> scope
#       POST /documents         -> internal_spec + client_document
#   - The JSONB columns hold nested JSON, so one row is like one Mongo document.
#
# Prisma equivalent of this class (what you'd write in schema.prisma):
#   model Brief {
#     id             String   @id @default(uuid())
#     raw_text       String
#     s3_key         String?
#     needs          Json?
#     questions      Json?
#     scope          Json?
#     internal_spec  Json?
#     client_document Json?
#     created_at     DateTime @default(now())
#     @@map("briefs")
#   }
# ---------------------------------------------------------------------------
# A SQLAlchemy model = one Postgres table. Each Column is like a field in a Mongoose schema.
class Brief(Base):
    __tablename__ = "briefs"  # The actual table name in Postgres (like the Mongo collection name)

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))  # Like Mongo's _id, but a UUID string
    raw_text = Column(Text, nullable=False)  # Text = unlimited-length string; nullable=False = required: true
    s3_key = Column(String, nullable=True)  # Storage key of the raw upload (S3, or the local folder); nullable=True = optional

    # JSONB column — stores nested JSON inside Postgres just like a Mongo document
    needs = Column(JSONB, nullable=True)  # ClientNeeds
    questions = Column(JSONB, nullable=True)  # list[ClarifyingQuestion] with answers
    scope = Column(JSONB, nullable=True)  # ProjectScope (high_level + detailed)
    internal_spec = Column(JSONB, nullable=True)  # InternalSpec
    client_document = Column(JSONB, nullable=True)  # ClientDocument

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))  # Like timestamps: true
