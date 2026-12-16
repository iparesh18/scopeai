"""Logic for discovery questions and answers — like controllers/questionController.js."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.controllers.brief_controller import get_brief_or_404, require_needs
from app.schemas.question import AnswersRequest, ClarifyingQuestion
from app.services.question_service import build_clarifying_questions


# ---------------------------------------------------------------------------
# load_saved_questions  (small helper)
# How it works:
#   - The `questions` column stores plain JSON. This turns each item back into
#     a ClarifyingQuestion object so we get validation and dot-access (q.answer).
# ---------------------------------------------------------------------------
def load_saved_questions(brief):
    questions = []
    for item in brief.questions:
        questions.append(ClarifyingQuestion.model_validate(item))
    return questions


# ---------------------------------------------------------------------------
# get_questions  ->  GET /briefs/{brief_id}/questions
# How it works:
#   1. Finds the brief (404) and makes sure needs were extracted (400 if not).
#   2. If questions were already made before, returns the saved ones
#      (including any answers), so the list never changes under the user.
#   3. Otherwise checks the needs against our checklist (budget, deadline,
#      users, features, integrations, success metrics), saves the questions,
#      and returns them.
# ---------------------------------------------------------------------------
def get_questions(db: Session, brief_id: str):
    brief = get_brief_or_404(db, brief_id)
    needs = require_needs(brief)

    if brief.questions is not None:
        return load_saved_questions(brief)

    questions = build_clarifying_questions(needs)

    question_dicts = []
    for question in questions:
        question_dicts.append(question.model_dump())
    brief.questions = question_dicts
    db.commit()

    return questions


# ---------------------------------------------------------------------------
# save_answers  ->  POST /briefs/{brief_id}/answers
# How it works:
#   1. Finds the brief (404) and makes sure questions exist (400 if not).
#   2. Checks every answer points to a real question id (400 if one doesn't).
#   3. Copies each answer onto its matching question.
#   4. Saves the updated list back to the `questions` column.
#   5. Returns all questions, now with their answers filled in.
#   You can call this more than once; a newer answer replaces the older one.
# ---------------------------------------------------------------------------
def save_answers(db: Session, brief_id: str, request: AnswersRequest):
    brief = get_brief_or_404(db, brief_id)
    if brief.questions is None:
        raise HTTPException(status_code=400, detail="No questions yet. Call GET /briefs/{id}/questions first")

    questions = load_saved_questions(brief)

    known_ids = []
    for question in questions:
        known_ids.append(question.id)

    for item in request.answers:
        if item.question_id not in known_ids:
            raise HTTPException(status_code=400, detail=f"Unknown question id: {item.question_id}")

    for question in questions:
        for item in request.answers:
            if item.question_id == question.id:
                question.answer = item.answer.strip()

    # Important: assign a brand-new list. SQLAlchemy doesn't notice changes made *inside* a JSONB
    # value, only when the column is given a new value (a bit like Mongoose needing markModified()).
    question_dicts = []
    for question in questions:
        question_dicts.append(question.model_dump())
    brief.questions = question_dicts
    db.commit()

    return questions
