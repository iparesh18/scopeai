"""Routes for creating briefs and extracting needs — like routes/briefRoutes.js. Mounted at "/briefs".

Each route only reads the request (form fields, files, path params) and calls a controller.
Routes are plain `def` (not async) because our DB driver is synchronous; FastAPI runs them in a
thread pool so they don't block other requests.
"""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.controllers import brief_controller
from app.schemas.brief import BriefCreatedResponse, ClientNeeds

router = APIRouter(tags=["briefs"])


# ---------------------------------------------------------------------------
# POST /briefs   (multipart/form-data: `text` OR `file`)
# How it works:
#   1. FastAPI reads the optional `text` field and optional `file` upload.
#   2. Depends(get_db) gives us a DB session for this request.
#   3. The controller validates, saves the brief, and returns { brief_id }.
#   4. response_model checks the reply matches BriefCreatedResponse; status 201 = "created".
# ---------------------------------------------------------------------------
# response_model validates/serializes the return value with a Pydantic schema — like validating res.json with Zod
@router.post("", response_model=BriefCreatedResponse, status_code=201)
def create_brief(
    text: str | None = Form(None),  # Form(...) reads a multipart form field — like req.body.text with multer
    file: UploadFile | None = File(None),  # File(...) reads an uploaded file — like req.file with multer
    db: Session = Depends(get_db),  # Depends = "run get_db first and inject its result" — like middleware
):
    return brief_controller.create_brief(db, text, file)


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/extract
# How it works: passes the id from the URL to the controller, which asks the AI (Groq)
# for structured ClientNeeds, saves them, and returns them.
# ---------------------------------------------------------------------------
# {brief_id} in the path is like "/:briefId" in Express; FastAPI passes it in as an argument
@router.post("/{brief_id}/extract", response_model=ClientNeeds)
def extract_needs(brief_id: str, db: Session = Depends(get_db)):
    return brief_controller.extract_brief_needs(db, brief_id)
