"""Pydantic schemas for the project scope (the output of POST /briefs/{id}/plan).

The Field descriptions matter: the AI reads them to know what to put in each field.
"""

from datetime import datetime

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# FeatureEstimate  (one row of the feature-by-feature breakdown)
# How it works:
#   - Hours are split by who does the work: frontend, backend, AI/integrations.
#   - total_hrs is always recalculated in Python after the AI answers
#     (frontend + backend + ai_or_integration), so the math is never wrong.
# ---------------------------------------------------------------------------
class FeatureEstimate(BaseModel):
    feature_name: str = Field(description="Short name of the feature, e.g. 'Class booking calendar'.")
    description: str = Field(description="One or two sentences on what the feature does for the user.")
    frontend_hrs: int = Field(description="Hours of frontend (UI) work.")
    backend_hrs: int = Field(description="Hours of backend (API, database, business rules) work.")
    ai_or_integration_hrs: int = Field(description="Hours for AI features or third-party integrations. 0 if none.")
    total_hrs: int = Field(description="frontend_hrs + backend_hrs + ai_or_integration_hrs.")


# ---------------------------------------------------------------------------
# StackLayer  (one layer of the tech stack and WHY we picked it)
# ---------------------------------------------------------------------------
class StackLayer(BaseModel):
    layer: str = Field(description="Layer name, e.g. 'Frontend', 'Backend', 'Database', 'Payments', 'Hosting'.")
    technology: str = Field(description="The chosen technology, e.g. 'React + Vite'.")
    reason: str = Field(description="One sentence on why this fits this specific project.")


# ---------------------------------------------------------------------------
# HighLevelScope  (the executive summary — what a busy decision-maker reads)
# ---------------------------------------------------------------------------
class HighLevelScope(BaseModel):
    summary_needs: list[str] = Field(description="3-5 short bullets summarising what the client needs.")
    deliverables: list[str] = Field(description="The core things we will deliver.")
    core_stack: list[str] = Field(description="Main technologies only, e.g. ['React + Vite', 'FastAPI', 'PostgreSQL'].")
    total_effort_hrs: int = Field(description="Total hours across all in-scope features.")
    estimated_timeline: str = Field(description="Overall calendar window, e.g. '4-5 weeks'.")


# ---------------------------------------------------------------------------
# DetailedScope  (the full breakdown — what the dev lead reads)
# ---------------------------------------------------------------------------
class DetailedScope(BaseModel):
    goals_and_users: list[str] = Field(description="Business goals and who the users are.")
    constraints: list[str] = Field(description="Budget, deadline, platform, compliance or other limits.")
    features_in_scope: list[FeatureEstimate] = Field(description="Every feature we will build, with hours.")
    features_out_of_scope: list[str] = Field(description="Things explicitly NOT included (e.g. nice-to-haves deferred to a later phase).")
    tech_stack: list[StackLayer] = Field(description="Each layer of the stack with the reason it was chosen.")
    timeline_breakdown: list[str] = Field(description="Milestone windows, e.g. 'Weeks 1-2: Booking and accounts ready for review'. Milestones only, no task lists.")
    risks_and_assumptions: list[str] = Field(description="Risks, open questions and assumptions made where info was missing.")


# ---------------------------------------------------------------------------
# ScopeDraft  (exactly what the AI fills in)
# How it works:
#   - The AI only writes high_level + detailed.
#   - Our code adds brief_id and similar_past_projects itself (the AI should
#     never make those up), turning the draft into a full ProjectScope.
# ---------------------------------------------------------------------------
class ScopeDraft(BaseModel):
    high_level: HighLevelScope
    detailed: DetailedScope


# ---------------------------------------------------------------------------
# ProjectScope  (what POST /plan returns and what gets saved in the `scope` column)
# ---------------------------------------------------------------------------
class ProjectScope(BaseModel):
    brief_id: str
    similar_past_projects: list[str]
    high_level: HighLevelScope
    detailed: DetailedScope


# ---------------------------------------------------------------------------
# ScopeVersionSummary  (one row of GET /briefs/{id}/scope/versions)
# How it works:
#   - A short summary of a saved version, enough for a history list
#     ("v3 · Edited · 212 hrs · 4-5 weeks"), without sending the whole scope.
#   - is_current marks the version that's in use right now (always the newest one).
# ---------------------------------------------------------------------------
class ScopeVersionSummary(BaseModel):
    version: int
    source: str  # "ai" | "edit" | "restore"
    note: str | None
    total_effort_hrs: int
    estimated_timeline: str
    feature_count: int
    created_at: datetime
    is_current: bool
