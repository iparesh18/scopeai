"""Logic for creating briefs and extracting needs — like controllers/briefController.js.

Routes parse the request and hand plain values (plus a DB session) to these functions.
Controllers do the work: validate, call services, read/write the database, and return data.
"""

import uuid

from fastapi import HTTPException
from groq import RateLimitError  # Groq's "too many requests" (HTTP 429) error
from sqlalchemy.orm import Session

from app.models.brief import Brief
from app.schemas.brief import BriefCreatedResponse, ClientNeeds
from app.config.database import release_connection
from app.services.llm_service import extract_client_needs
from app.services.pdf_service import extract_text_from_pdf
from app.services.storage_service import upload_file

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB
# Groq's free tier allows ~8,000 tokens per minute, and one token is ~4 characters.
# 15,000 characters leaves room for our instructions and the AI's reply.
MAX_BRIEF_CHARS = 15_000  # Underscores in numbers are just for readability, like 15_000 in modern JS


# ---------------------------------------------------------------------------
# get_brief_or_404  (shared helper, used by every /briefs/{id}/... controller)
# How it works:
#   1. Looks up the brief row by its id.
#   2. If there's no such row, stops the request with a 404 error.
#   3. Otherwise returns the row.
# ---------------------------------------------------------------------------
def get_brief_or_404(db: Session, brief_id: str):
    brief = db.get(Brief, brief_id)  # = Brief.findById(id) in Mongoose = prisma.brief.findUnique({ where: { id } })
    if brief is None:
        # Raising HTTPException ends the request with that status code — like throwing to an error middleware
        raise HTTPException(status_code=404, detail="Brief not found")
    return brief


# ---------------------------------------------------------------------------
# require_needs  (shared helper for steps that need extraction done first)
# How it works:
#   1. If the brief has no extracted needs yet, stops with a 400 telling
#      the caller to run /extract first.
#   2. Otherwise turns the saved JSON back into a ClientNeeds object and returns it.
# ---------------------------------------------------------------------------
def require_needs(brief: Brief):
    if brief.needs is None:
        raise HTTPException(status_code=400, detail="Needs not extracted yet. Call POST /briefs/{id}/extract first")
    # model_validate turns a plain dict into a validated Pydantic object — like Zod's schema.parse(obj)
    return ClientNeeds.model_validate(brief.needs)


# ---------------------------------------------------------------------------
# create_brief  ->  POST /briefs
# How it works:
#   1. Checks the caller sent exactly one thing: pasted text OR a PDF file.
#   2. If it's a PDF: checks the extension and size (413 over 10 MB), then
#      pulls the text out. A broken or image-only PDF gets a 400.
#   3. Rejects briefs longer than MAX_BRIEF_CHARS (400), since the AI step
#      would fail on them anyway.
#   4. Picks the new brief's id and saves the raw input to storage (S3, or the
#      local folder when S3 is off) as briefs/<id>/original.pdf or brief.txt.
#   5. Saves a new row in the `briefs` table and returns its id.
# ---------------------------------------------------------------------------
def create_brief(db: Session, text: str | None, file):
    has_text = text is not None and text.strip() != ""
    has_file = file is not None and file.filename

    if has_text and has_file:
        raise HTTPException(status_code=400, detail="Send either text or a PDF file, not both")
    if not has_text and not has_file:
        raise HTTPException(status_code=400, detail="Send either text or a PDF file")

    if has_file:
        if not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are supported")
        file_bytes = file.file.read(MAX_PDF_BYTES + 1)  # Read the raw bytes (like req.file.buffer with multer)
        if len(file_bytes) > MAX_PDF_BYTES:
            raise HTTPException(status_code=413, detail="PDF is too large (max 10 MB)")
        try:
            raw_text = extract_text_from_pdf(file_bytes)
        except Exception as error:
            print(f"[briefs] PDF read failed: {error}")
            raise HTTPException(status_code=400, detail="Could not read this PDF file")
        if raw_text == "":
            raise HTTPException(status_code=400, detail="No readable text found in this PDF (is it a scanned image?)")
    else:
        raw_text = text.strip()

    if len(raw_text) > MAX_BRIEF_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Brief is too long ({len(raw_text):,} characters). Please trim it to under {MAX_BRIEF_CHARS:,}.",
        )

    brief_id = str(uuid.uuid4())  # Make the id ourselves so the S3 file can be named after it
    if has_file:
        s3_key = upload_file(f"briefs/{brief_id}/original.pdf", file_bytes, "application/pdf")
    else:
        s3_key = upload_file(f"briefs/{brief_id}/brief.txt", raw_text.encode("utf-8"), "text/plain; charset=utf-8")

    # Creating + saving a row — like `new Brief({...}).save()` or `prisma.brief.create({ data: { raw_text } })`
    brief = Brief(id=brief_id, raw_text=raw_text, s3_key=s3_key)
    db.add(brief)
    db.commit()  # commit() actually writes to Postgres (nothing is saved until you commit)
    db.refresh(brief)  # Reload the row so generated values (id, created_at) are filled in

    return BriefCreatedResponse(brief_id=brief.id)


# ---------------------------------------------------------------------------
# extract_brief_needs  ->  POST /briefs/{brief_id}/extract
# How it works:
#   1. Finds the brief (404 if it doesn't exist), copies its text, and gives
#      the DB connection back to the pool while the AI works.
#   2. Sends its raw text to the AI (Groq), which returns structured ClientNeeds.
#      If the AI call fails, we return a 502 ("the AI service had a problem").
#   3. Saves the needs into the brief's `needs` column.
#   4. Clears questions/scope/documents, because they were built from the old
#      needs and would now be out of date.
#   5. Returns the needs.
# ---------------------------------------------------------------------------
def extract_brief_needs(db: Session, brief_id: str):
    brief = get_brief_or_404(db, brief_id)
    raw_text = brief.raw_text
    release_connection(db)  # Don't hold a DB connection open while the AI works

    try:
        needs = extract_client_needs(raw_text)
    except Exception as error:
        raise ai_failure(error, "briefs", "AI extraction failed, please try again")

    # model_dump() turns the Pydantic object into a plain dict — like doc.toObject() in Mongoose
    brief.needs = needs.model_dump()
    brief.questions = None
    brief.scope = None
    brief.internal_spec = None
    brief.client_document = None
    # Set fields, then commit = prisma.brief.update({ where: { id }, data: { needs, questions: null, ... } })
    db.commit()

    return needs


# ---------------------------------------------------------------------------
# ai_failure  (shared by every controller that calls the AI)
# How it works:
#   1. Logs the real error to the server console (never shown to the user).
#   2. If Groq said the DAILY free quota is used up (on the main AND the
#      fallback model), returns a 429 with a clear "try again later" message,
#      because pressing "try again" right away would just fail again.
#   3. Anything else becomes a 502 with the given friendly message.
#   The caller does `raise ai_failure(...)` — like `throw makeError(...)` in Express.
# ---------------------------------------------------------------------------
def ai_failure(error, log_tag, message):
    print(f"[{log_tag}] {message}: {error}")
    if isinstance(error, RateLimitError) and "per day" in str(error):
        return HTTPException(
            status_code=429,
            detail="Today's free AI quota is used up. Please try again in a little while.",
        )
    return HTTPException(status_code=502, detail=message)
