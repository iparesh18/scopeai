"""Routes for discovery questions and answers — like routes/questionRoutes.js. Mounted at "/briefs"."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.controllers import question_controller
from app.schemas.question import AnswersRequest, ClarifyingQuestion

router = APIRouter(tags=["questions"])


# ---------------------------------------------------------------------------
# GET /briefs/{brief_id}/questions
# How it works: the controller compares the extracted needs to our checklist
# and returns a question for each missing detail (saved, so it stays the same).
# ---------------------------------------------------------------------------
@router.get("/{brief_id}/questions", response_model=list[ClarifyingQuestion])
def get_questions(brief_id: str, db: Session = Depends(get_db)):
    return question_controller.get_questions(db, brief_id)


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/answers   (JSON body)
# How it works:
#   1. FastAPI parses + validates the JSON body as AnswersRequest automatically
#      (bad shape -> 422 error before our code even runs) — like Zod in a middleware.
#   2. The controller saves each answer onto its question and returns them all.
# Example body: {"answers": [{"question_id": "budget", "answer": "About $20k"}]}
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/answers", response_model=list[ClarifyingQuestion])
def save_answers(brief_id: str, request: AnswersRequest, db: Session = Depends(get_db)):
    # A parameter typed as a Pydantic model = read it from the JSON body (like req.body)
    return question_controller.save_answers(db, brief_id, request)
