"""Pydantic schemas for discovery questions and the client's answers (Pydantic BaseModel ≈ a Zod schema)."""

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# ClarifyingQuestion
# How it works:
#   - One question we need the client to answer before we can scope properly.
#   - `id` is a fixed topic name like "budget", so answers can point back to it.
#   - `answer` starts empty (None) and gets filled in by POST /answers.
# ---------------------------------------------------------------------------
class ClarifyingQuestion(BaseModel):
    id: str
    question: str
    why_it_matters: str
    answer: str | None = None  # `= None` gives a default value, like { type: String, default: null }


# ---------------------------------------------------------------------------
# Answer + AnswersRequest  (the JSON body of POST /briefs/{id}/answers)
# How it works:
#   - The client sends a list of { question_id, answer } pairs.
#   - min_length=1 rejects empty answers / an empty list with a 422 error,
#     like z.string().min(1) and z.array(...).min(1).
# Example body:  {"answers": [{"question_id": "budget", "answer": "About $20k"}]}
# ---------------------------------------------------------------------------
class Answer(BaseModel):
    question_id: str
    answer: str = Field(min_length=1)


class AnswersRequest(BaseModel):
    answers: list[Answer] = Field(min_length=1)
