"""Logic for the two final documents — like controllers/documentController.js."""

from fastapi import HTTPException
from fastapi.responses import Response  # A raw response (custom bytes + headers) — like res.set(...).send(buffer)
from sqlalchemy.orm import Session

from app.controllers.brief_controller import ai_failure, get_brief_or_404
from app.schemas.documents import ClientDocument, DocumentsResponse, InternalSpec
from app.schemas.scope import ProjectScope
from app.services.export_service import build_document_file
from app.config.database import release_connection
from app.controllers.progress import run_steps
from app.schemas.progress import ProgressEvent
from app.services.llm_service import find_banned_terms, write_client_document, write_internal_spec
from app.services.storage_service import upload_file


# ---------------------------------------------------------------------------
# require_scope  (small helper, like require_needs)
# How it works:
#   1. If /plan hasn't been run yet, stops with a 400 telling the caller to run it.
#   2. Otherwise turns the saved JSON back into a ProjectScope object.
# ---------------------------------------------------------------------------
def require_scope(brief):
    if brief.scope is None:
        raise HTTPException(status_code=400, detail="Scope not created yet. Call POST /briefs/{id}/plan first")
    return ProjectScope.model_validate(brief.scope)


# ---------------------------------------------------------------------------
# check_ready_for_documents  (runs before the stream starts)
# How it works: checks the brief exists (404) and has a scope (400), BEFORE the
# stream's 200 status line is sent, so these come back as real error codes.
# ---------------------------------------------------------------------------
def check_ready_for_documents(db: Session, brief_id: str):
    require_scope(get_brief_or_404(db, brief_id))


# ---------------------------------------------------------------------------
# document_steps  ->  POST /briefs/{brief_id}/documents   and   POST /briefs/{brief_id}/documents/stream
# When: after a scope is created, edited or restored (those clear the old
# documents), or any time the user presses "Regenerate" for fresh wording.
# How it works (a generator: a ProgressEvent before each step, the documents
# last — see controllers/progress.py):
#   1. Finds the brief (404) and loads its CURRENT scope (400 if /plan wasn't
#      run), then gives the DB connection back to the pool while the AI works.
#   2. "internal" (Groq): writes the developer spec's words.
#   3. "client" (Groq): writes the client document in plain English.
#   4. "jargon": if the client text contains a banned technical word, we ask
#      the AI ONE more time to rewrite without it. Still there -> 502.
#   5. "save": adds the numbers ourselves from the scope (features + hours,
#      stack, total hours, timeline) and uses one title for both documents.
#   6. If the scope was changed meanwhile (edit/restore in another tab) -> 409.
#      Otherwise saves both into the brief row and yields them.
# ---------------------------------------------------------------------------
def document_steps(db: Session, brief_id: str):
    brief = get_brief_or_404(db, brief_id)
    scope = require_scope(brief)
    release_connection(db)  # Don't hold a DB connection open while the AI works

    try:
        yield ProgressEvent(stage="internal", message="Writing the internal spec for the dev team…")
        internal_draft = write_internal_spec(scope)

        yield ProgressEvent(stage="client", message="Writing the client document in plain English…")
        client_draft = write_client_document(scope)

        yield ProgressEvent(stage="jargon", message="Checking the client copy for jargon…")
        banned_words = find_banned_terms(client_draft.model_dump_json())
        if banned_words:
            print(f"[documents] client draft used banned words {banned_words}, asking the AI to rewrite")
            yield ProgressEvent(stage="jargon", message="Found some jargon, rewriting it in plain English…")
            client_draft = write_client_document(scope, words_to_avoid=banned_words)
    except Exception as error:
        raise ai_failure(error, "documents", "AI document writing failed, please try again")

    banned_words = find_banned_terms(client_draft.model_dump_json())
    if banned_words:
        raise HTTPException(status_code=502, detail=f"Client document still contains technical words: {banned_words}")

    yield ProgressEvent(stage="save", message="Adding the hours and saving…")
    # Words from the AI + numbers from the scope = the final documents.
    # `**draft.model_dump()` spreads the draft's fields in — like { ...draft, otherField } in JS.
    internal_spec = InternalSpec(
        **internal_draft.model_dump(),
        features_in_scope=scope.detailed.features_in_scope,
        tech_stack=scope.detailed.tech_stack,
        total_effort_hrs=scope.high_level.total_effort_hrs,
    )
    client_document = ClientDocument(
        **client_draft.model_dump(),
        project_title=internal_spec.project_title,
        estimated_hours=scope.high_level.total_effort_hrs,
        estimated_timeline=scope.high_level.estimated_timeline,
    )

    # The scope may have been edited or restored in another tab while the AI was
    # writing (release_connection expired the row, so this reads it fresh).
    # Saving now would pair new documents with the wrong scope, so stop with 409 Conflict.
    if brief.scope != scope.model_dump():
        raise HTTPException(status_code=409, detail="The scope changed while the documents were being written. Please create them again.")

    brief.internal_spec = internal_spec.model_dump()
    brief.client_document = client_document.model_dump()
    db.commit()

    yield DocumentsResponse(internal_spec=internal_spec, client_document=client_document)


# ---------------------------------------------------------------------------
# create_documents  ->  POST /briefs/{brief_id}/documents   (plain JSON version)
# How it works: runs every step of document_steps and returns only the documents.
# ---------------------------------------------------------------------------
def create_documents(db: Session, brief_id: str):
    return run_steps(document_steps(db, brief_id))


# ---------------------------------------------------------------------------
# download_document  ->  GET /briefs/{brief_id}/documents/{doc_type}?format=md|pdf
# How it works:
#   1. Finds the brief (404).
#   2. Picks the saved internal spec or client document. If POST /documents
#      hasn't been run yet, it's empty -> 404.
#   3. The export service turns it into Markdown or PDF bytes.
#   4. Keeps a copy in S3 under exports/<brief id>/ (skipped if S3 is off).
#   5. Returns the file with a Content-Disposition header, which tells the
#      browser to download it (like res.download() / res.attachment() in Express).
# ---------------------------------------------------------------------------
def download_document(db: Session, brief_id: str, doc_type: str, file_format: str):
    brief = get_brief_or_404(db, brief_id)

    if doc_type == "internal":
        saved_json = brief.internal_spec
    else:
        saved_json = brief.client_document

    if saved_json is None:
        raise HTTPException(status_code=404, detail="Documents not generated yet. Call POST /briefs/{id}/documents first")

    file_bytes, media_type = build_document_file(doc_type, saved_json, file_format)
    filename = f"scopeai-{doc_type}-{brief.id[:8]}.{file_format}"  # brief.id[:8] = first 8 characters, like .slice(0, 8)
    upload_file(f"exports/{brief.id}/{filename}", file_bytes, media_type)

    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
