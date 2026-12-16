"""Routes for the final documents — like routes/documentRoutes.js. Mounted at "/briefs"."""

from fastapi import APIRouter, Depends, Query
from fastapi.sse import EventSourceResponse  # Marks a route as a Server-Sent Events stream
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.controllers import document_controller
from app.controllers.progress import stream_steps
from app.schemas.documents import DocumentsResponse, DocumentType, ExportFormat

router = APIRouter(tags=["documents"])


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/documents
# How it works: the controller makes two Groq calls (dev spec + client doc),
# checks the client doc has no jargon, adds the numbers from the scope,
# saves both and returns them. Takes ~10-30 seconds.
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/documents", response_model=DocumentsResponse)
def create_documents(brief_id: str, db: Session = Depends(get_db)):
    return document_controller.create_documents(db, brief_id)


# ---------------------------------------------------------------------------
# documents_ready  (a dependency — runs BEFORE the stream route below starts)
# How it works: 404 / 400 if the brief is missing or has no scope yet.
# ---------------------------------------------------------------------------
def documents_ready(brief_id: str, db: Session = Depends(get_db)):
    document_controller.check_ready_for_documents(db, brief_id)


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/documents/stream   (Server-Sent Events)
# How it works: the same work as POST /documents, sent as live events —
# "progress" {stage, message} for each step, then "done" {internal_spec,
# client_document}, or "error" {status, detail}. See scope_routes.stream_plan.
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/documents/stream", response_class=EventSourceResponse, dependencies=[Depends(documents_ready)])
def stream_documents(brief_id: str, db: Session = Depends(get_db)):
    yield from stream_steps(document_controller.document_steps(db, brief_id))


# ---------------------------------------------------------------------------
# GET /briefs/{brief_id}/documents/{doc_type}?format=md|pdf
# How it works:
#   1. doc_type must be "internal" or "client", format must be "md" or "pdf";
#      FastAPI rejects anything else with a 422 (the Literal types do this).
#   2. The controller builds the file and returns it as a download.
# ---------------------------------------------------------------------------
@router.get("/{brief_id}/documents/{doc_type}")
def download_document(
    brief_id: str,
    doc_type: DocumentType,
    # Query(...) reads ?format=... from the URL — like req.query.format. alias lets the URL say "format"
    # while our variable is file_format (format is a built-in Python function name).
    file_format: ExportFormat = Query("md", alias="format"),
    db: Session = Depends(get_db),
):
    return document_controller.download_document(db, brief_id, doc_type, file_format)
