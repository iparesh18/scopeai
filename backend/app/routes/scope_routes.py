"""Routes for the project scope — like routes/scopeRoutes.js. Mounted at "/briefs"."""

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse  # Marks a route as a Server-Sent Events stream (text/event-stream)
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.controllers import scope_controller
from app.controllers.progress import stream_steps
from app.schemas.scope import ProjectScope, ScopeDraft, ScopeVersionSummary

router = APIRouter(tags=["scope"])


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/plan
# How it works: the controller runs the two AI steps on Groq (research with tools,
# then structured writing), fixes the hour math, saves and returns the
# ProjectScope with both `high_level` and `detailed`. Takes ~20-60 seconds.
# When to use it: scripts, evals and tests that just want the final JSON.
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/plan", response_model=ProjectScope)
def create_plan(brief_id: str, db: Session = Depends(get_db)):
    return scope_controller.create_project_scope(db, brief_id)


# ---------------------------------------------------------------------------
# plan_ready  (a dependency — runs BEFORE the stream route below starts)
# How it works: 404 / 400 if the brief is missing or not extracted yet. Like an
# Express validation middleware placed in front of a handler.
# ---------------------------------------------------------------------------
def plan_ready(brief_id: str, db: Session = Depends(get_db)):
    scope_controller.check_ready_for_plan(db, brief_id)


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/plan/stream   (Server-Sent Events)
# Why: the same work as /plan, but the browser hears what's happening as it
# happens instead of staring at a spinner for up to a minute.
# How it works:
#   1. plan_ready checks the brief first, so mistakes are still real 404/400s.
#   2. response_class=EventSourceResponse + a function that `yield`s = an SSE
#      stream. FastAPI sends each yielded event straight away (and a keep-alive
#      ping if nothing happens for a while, so proxies don't cut the line).
#   3. Events: "progress" {stage, message} ... then "done" {the ProjectScope},
#      or "error" {status, detail} if a step fails.
#   Express parallel: res.setHeader("Content-Type", "text/event-stream") and
#   res.write(`event: progress\ndata: ${JSON.stringify(x)}\n\n`) for each step.
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/plan/stream", response_class=EventSourceResponse, dependencies=[Depends(plan_ready)])
def stream_plan(brief_id: str, db: Session = Depends(get_db)):
    yield from stream_steps(scope_controller.plan_steps(db, brief_id))


# ---------------------------------------------------------------------------
# PUT /briefs/{brief_id}/scope
# How it works: the body is the edited high_level + detailed (a ScopeDraft,
# validated by Pydantic like a Zod schema). The controller checks the rules,
# redoes the hours, saves it as a new version and returns the ProjectScope.
# ---------------------------------------------------------------------------
@router.put("/{brief_id}/scope", response_model=ProjectScope)
def edit_scope(brief_id: str, draft: ScopeDraft, db: Session = Depends(get_db)):
    return scope_controller.edit_scope(db, brief_id, draft)


# ---------------------------------------------------------------------------
# GET /briefs/{brief_id}/scope/versions
# How it works: returns a short summary of every saved version, newest first.
# ---------------------------------------------------------------------------
@router.get("/{brief_id}/scope/versions", response_model=list[ScopeVersionSummary])
def list_versions(brief_id: str, db: Session = Depends(get_db)):
    return scope_controller.list_scope_versions(db, brief_id)


# ---------------------------------------------------------------------------
# POST /briefs/{brief_id}/scope/versions/{version}/restore
# How it works: `version: int` makes FastAPI reject non-numbers with a 422.
# The controller copies that version into a new one and returns the ProjectScope.
# ---------------------------------------------------------------------------
@router.post("/{brief_id}/scope/versions/{version}/restore", response_model=ProjectScope)
def restore_version(brief_id: str, version: int, db: Session = Depends(get_db)):
    return scope_controller.restore_scope_version(db, brief_id, version)
