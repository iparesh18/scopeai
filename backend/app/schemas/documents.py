"""Pydantic schemas for the two final documents (the output of POST /briefs/{id}/documents).

- InternalSpec    -> technical, for the dev team.
- ClientDocument  -> plain language, zero jargon, for the client to approve.

Same "draft" idea as ScopeDraft: the AI writes only the WORDS (the *Draft classes).
Our code copies the NUMBERS (hours, timeline, feature table, stack) straight from the saved
ProjectScope, so the documents can never disagree with the scope the developer reviewed.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.scope import FeatureEstimate, StackLayer


# ---------------------------------------------------------------------------
# InternalSpecDraft  (exactly what the AI fills in for the dev-team document)
# How it works:
#   - The AI rewrites the scope's words for developers: title, summary,
#     goals/users, out-of-scope list, milestones, risks.
#   - features_in_scope, tech_stack and total_effort_hrs are NOT here —
#     the controller copies those from the scope.
# ---------------------------------------------------------------------------
class InternalSpecDraft(BaseModel):
    project_title: str = Field(description="Short product-style project title, e.g. 'PawWalk Booking Platform'. No technology names.")
    executive_summary: str = Field(description="3-5 sentences for the dev team: what we are building, for whom, and the main technical shape.")
    goals_and_users: list[str] = Field(description="Business goals and user types, one per item.")
    features_out_of_scope: list[str] = Field(description="Everything explicitly NOT included, copied from the scope.")
    timeline_breakdown: list[str] = Field(description="Milestone windows from the scope, e.g. 'Weeks 1-2: Booking flow ready for review'. No task lists.")
    risks_and_assumptions: list[str] = Field(description="Technical and delivery risks plus assumptions, from the scope.")


# ---------------------------------------------------------------------------
# InternalSpec  (the full dev-team document saved in `internal_spec`)
# ---------------------------------------------------------------------------
class InternalSpec(BaseModel):
    project_title: str
    executive_summary: str
    goals_and_users: list[str]
    features_in_scope: list[FeatureEstimate]
    features_out_of_scope: list[str]
    tech_stack: list[StackLayer]
    total_effort_hrs: int
    timeline_breakdown: list[str]
    risks_and_assumptions: list[str]


# ---------------------------------------------------------------------------
# ClientDocumentDraft  (exactly what the AI fills in for the client)
# How it works:
#   - Only plain-English sentences — no hours, no timeline, no title.
#   - The controller adds the title (from the internal spec, so both match)
#     and the hours + timeline (from the scope).
# ---------------------------------------------------------------------------
class ClientDocumentDraft(BaseModel):
    overview: str = Field(description="2-4 friendly sentences explaining what this project is and why it helps the client's business.")
    what_we_understand_you_need: list[str] = Field(description="The client's goals and needs in their own everyday words.")
    what_we_will_build: list[str] = Field(description="Exactly one item per in-scope feature, in the same order, described by what people can DO with it. Nothing extra. No technical words.")
    what_is_not_included: list[str] = Field(description="Things not included in this project (e.g. ideas saved for a later phase), in plain words.")
    next_steps_for_approval: list[str] = Field(description="Simple steps the client takes to approve and start, e.g. 'Reply to confirm the features above'.")


# ---------------------------------------------------------------------------
# ClientDocument  (the full client document saved in `client_document`)
# ---------------------------------------------------------------------------
class ClientDocument(BaseModel):
    project_title: str
    overview: str
    what_we_understand_you_need: list[str]
    what_we_will_build: list[str]
    what_is_not_included: list[str]
    estimated_hours: int
    estimated_timeline: str
    next_steps_for_approval: list[str]


# ---------------------------------------------------------------------------
# DocumentsResponse  (what POST /briefs/{id}/documents returns)
# ---------------------------------------------------------------------------
class DocumentsResponse(BaseModel):
    internal_spec: InternalSpec
    client_document: ClientDocument


# Literal = "only these exact values are allowed" — like z.enum(["internal", "client"]) in Zod.
# FastAPI uses these to reject anything else with a 422 before our code even runs.
DocumentType = Literal["internal", "client"]
ExportFormat = Literal["md", "pdf"]
