"""Logic for building, editing and versioning the project scope — like controllers/scopeController.js."""

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config.database import release_connection
from app.controllers.brief_controller import ai_failure, get_brief_or_404, require_needs
from app.controllers.progress import run_steps
from app.controllers.question_controller import load_saved_questions
from app.models.scope_version import ScopeVersion
from app.schemas.progress import ProgressEvent
from app.schemas.scope import ProjectScope, ScopeDraft, ScopeVersionSummary
from app.services.llm_service import build_needs_context, build_project_context, research_steps, write_project_scope
from app.services.scope_tools import search_past_projects

MAX_FEATURE_HOURS = 2000  # Per hour field. Catches typos like 4000 instead of 40 in the editor.


# ---------------------------------------------------------------------------
# recalculate_hours  (small helper — never trust an AI, or a form, with arithmetic)
# How it works:
#   1. For each feature: total = frontend + backend + AI/integration hours.
#   2. The high-level total = the sum of every feature's total.
#   This overwrites whatever totals the AI (or the user) wrote, so the numbers always add up.
# ---------------------------------------------------------------------------
def recalculate_hours(draft: ScopeDraft):
    grand_total = 0
    for feature in draft.detailed.features_in_scope:
        feature.total_hrs = feature.frontend_hrs + feature.backend_hrs + feature.ai_or_integration_hrs
        grand_total = grand_total + feature.total_hrs
    draft.high_level.total_effort_hrs = grand_total


# ---------------------------------------------------------------------------
# build_search_query  (small helper)
# How it works:
#   - Joins the goals and must-have features into one sentence we can search
#     past projects with (e.g. "Let members book classes. Class booking, Payments").
# ---------------------------------------------------------------------------
def build_search_query(needs):
    goals_text = ". ".join(needs.goals)  # ". ".join(list) = list.join(". ") in JS
    features_text = ", ".join(needs.must_have_features)
    return f"{goals_text}. {features_text}"


# ===========================================================================
# Versions
# ===========================================================================


# ---------------------------------------------------------------------------
# save_scope_version  (shared helper — call it every time brief.scope changes)
# How it works:
#   1. Finds the highest version number this brief has so far (0 if none).
#   2. Adds a new ScopeVersion row with the next number, the source and the scope.
#   It doesn't commit: the caller commits once, so the brief and its new
#   version are saved together or not at all (one transaction).
# ---------------------------------------------------------------------------
def save_scope_version(db: Session, brief_id: str, scope_dict: dict, source: str, note: str | None = None):
    # SELECT MAX(version) FROM scope_versions WHERE brief_id = ...  — like an aggregate $max in Mongo
    highest = db.query(func.max(ScopeVersion.version)).filter(ScopeVersion.brief_id == brief_id).scalar()
    next_version = (highest or 0) + 1  # `highest or 0` = highest ?? 0 (MAX is NULL when there are no rows)
    db.add(ScopeVersion(brief_id=brief_id, version=next_version, source=source, note=note, scope=scope_dict))
    db.flush()  # Sends the INSERT now (still uncommitted), so a second save in the same transaction sees it


# ---------------------------------------------------------------------------
# keep_original_as_first_version  (helper for briefs planned before versions existed)
# How it works:
#   Briefs scoped before this feature have a scope but no history rows. Before
#   the first edit, we save their current scope as v1 ("ai"), so the
#   original AI scope is never lost.
# ---------------------------------------------------------------------------
def keep_original_as_first_version(db: Session, brief):
    has_versions = db.query(ScopeVersion.id).filter(ScopeVersion.brief_id == brief.id).first()
    if has_versions is None and brief.scope is not None:
        save_scope_version(db, brief.id, brief.scope, "ai")


# ---------------------------------------------------------------------------
# set_current_scope  (shared helper for /plan, edits and restores)
# How it works:
#   1. Saves the scope as the brief's current scope.
#   2. Adds it to the version history.
#   3. Clears both documents: they were written from the OLD scope, so keeping
#      them would let someone download a proposal that no longer matches.
#   4. Commits all of it in one go.
# ---------------------------------------------------------------------------
def set_current_scope(db: Session, brief, scope: ProjectScope, source: str, note: str | None = None):
    scope_dict = scope.model_dump()
    brief.scope = scope_dict
    brief.internal_spec = None
    brief.client_document = None
    save_scope_version(db, brief.id, scope_dict, source, note)
    db.commit()


# ===========================================================================
# POST /plan  (AI scope)
# ===========================================================================


# ---------------------------------------------------------------------------
# check_ready_for_plan  (runs before the stream starts)
# How it works:
#   Checks the brief exists (404) and has extracted needs (400). The stream
#   route runs this as a dependency, BEFORE the 200 status line is sent, so
#   these mistakes still come back as real 404/400 errors instead of an
#   "error" event inside an already-open stream.
# ---------------------------------------------------------------------------
def check_ready_for_plan(db: Session, brief_id: str):
    require_needs(get_brief_or_404(db, brief_id))


# ---------------------------------------------------------------------------
# plan_steps  ->  POST /briefs/{brief_id}/plan   and   POST /briefs/{brief_id}/plan/stream
# How it works (a generator: it yields a ProgressEvent before each step, and the
# finished ProjectScope last — see controllers/progress.py for why):
#   1. Finds the brief (404) and makes sure needs were extracted (400 if not).
#   2. Loads the discovery questions + answers (if any). Unanswered ones become
#      assumptions in the scope.
#   3. "search": looks in Pinecone for up to 3 similar past projects (with real
#      logged hours), so the AI can base its estimates on what similar work
#      actually took. Then gives the DB connection back while the AI works.
#   4. "research" (Groq): the AI uses our tools to pick a stack and estimate
#      hours per feature, then writes research notes. Each tool call it makes
#      is passed on as a live progress update.
#   5. "write" (Groq): the AI turns needs + notes into a structured high-level
#      + detailed scope. If either AI step fails -> 429 (quota) or 502.
#   6. "save": redoes all the hour math in Python, adds the brief id + past
#      project names, saves it as the current scope AND as a new "ai" version.
#      Old documents are cleared, since they were written from the previous scope.
# ---------------------------------------------------------------------------
def plan_steps(db: Session, brief_id: str):
    brief = get_brief_or_404(db, brief_id)
    needs = require_needs(brief)

    questions = []
    if brief.questions is not None:
        questions = load_saved_questions(brief)

    yield ProgressEvent(stage="search", message="Finding similar past projects…")
    past_projects = search_past_projects(build_search_query(needs))
    research_context = build_project_context(needs, questions, past_projects)  # needs + answers + past projects
    needs_context = build_needs_context(needs, questions)  # needs + answers only (shorter prompt for the writer)
    release_connection(db)  # Don't hold a DB connection open during the slow AI calls

    try:
        yield ProgressEvent(stage="research", message="Researching the stack and hours…")
        # `yield from` passes the agent's own progress events through to our caller,
        # then gives us the research notes it returns — like awaiting a sub-task.
        research_notes = yield from research_steps(research_context)

        yield ProgressEvent(stage="write", message="Writing the high-level and detailed scope…")
        draft = write_project_scope(needs_context, research_notes)
    except Exception as error:
        raise ai_failure(error, "scope", "AI scoping failed, please try again")

    yield ProgressEvent(stage="save", message="Checking the hours and saving…")
    recalculate_hours(draft)

    past_project_names = []
    for project in past_projects:
        past_project_names.append(project.get("name", "Unnamed project"))  # dict.get(key, default) ≈ obj.key ?? default

    scope = ProjectScope(
        brief_id=brief.id,
        similar_past_projects=past_project_names,
        high_level=draft.high_level,
        detailed=draft.detailed,
    )
    set_current_scope(db, brief, scope, "ai")

    yield scope


# ---------------------------------------------------------------------------
# create_project_scope  ->  POST /briefs/{brief_id}/plan   (plain JSON version)
# How it works: runs every step of plan_steps and returns only the final scope.
# ---------------------------------------------------------------------------
def create_project_scope(db: Session, brief_id: str):
    return run_steps(plan_steps(db, brief_id))


# ===========================================================================
# Edit + history
# ===========================================================================


# ---------------------------------------------------------------------------
# clean_list  (small helper for edited lists)
# How it works: trims every item and drops empty ones, so a stray blank line
# in the editor doesn't become an empty bullet point.
# ---------------------------------------------------------------------------
def clean_list(items):
    cleaned = []
    for item in items:
        if item.strip():
            cleaned.append(item.strip())
    return cleaned


# ---------------------------------------------------------------------------
# check_edited_draft  (validation the Pydantic types can't express)
# How it works:
#   Pydantic already rejected wrong types (e.g. text in an hours field -> 422).
#   This adds the business rules, each with a clear 400 message:
#     - at least one feature in scope, each with a name;
#     - hours between 0 and MAX_FEATURE_HOURS;
#     - a timeline is filled in.
#   Why not put ge=0 on the schema fields? Those schemas are also sent to Groq
#   as its strict JSON format, and extra rules there can make the AI call fail.
# ---------------------------------------------------------------------------
def check_edited_draft(draft: ScopeDraft):
    features = draft.detailed.features_in_scope
    if len(features) == 0:
        raise HTTPException(status_code=400, detail="Keep at least one feature in scope.")

    for feature in features:
        if not feature.feature_name.strip():
            raise HTTPException(status_code=400, detail="Every feature needs a name.")
        for hours in (feature.frontend_hrs, feature.backend_hrs, feature.ai_or_integration_hrs):
            if hours < 0 or hours > MAX_FEATURE_HOURS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Hours for '{feature.feature_name}' must be between 0 and {MAX_FEATURE_HOURS}.",
                )

    if not draft.high_level.estimated_timeline.strip():
        raise HTTPException(status_code=400, detail="The timeline can't be empty.")


# ---------------------------------------------------------------------------
# edit_scope  ->  PUT /briefs/{brief_id}/scope
# When: the user changed the AI's scope in the editor (hours, features, wording)
# and pressed Save. No AI call: it's instant and costs no Groq quota.
# How it works:
#   1. Finds the brief (404). If /plan was never run there's nothing to edit (400).
#   2. Checks the business rules (check_edited_draft) and tidies the lists.
#   3. Redoes the hour math, so totals always match the feature rows.
#   4. Keeps the brief id and the past-project names from the current scope
#      (the user can't edit those; the editor never sees the names).
#   5. Saves it as the current scope and as a new "edit" version, and clears
#      the old documents so they get regenerated from the edited scope.
# ---------------------------------------------------------------------------
def edit_scope(db: Session, brief_id: str, draft: ScopeDraft):
    brief = get_brief_or_404(db, brief_id)
    if brief.scope is None:
        raise HTTPException(status_code=400, detail="Scope not created yet. Call POST /briefs/{id}/plan first")

    check_edited_draft(draft)
    high = draft.high_level
    detailed = draft.detailed
    high.summary_needs = clean_list(high.summary_needs)
    high.deliverables = clean_list(high.deliverables)
    high.core_stack = clean_list(high.core_stack)
    high.estimated_timeline = high.estimated_timeline.strip()
    detailed.goals_and_users = clean_list(detailed.goals_and_users)
    detailed.constraints = clean_list(detailed.constraints)
    detailed.features_out_of_scope = clean_list(detailed.features_out_of_scope)
    detailed.timeline_breakdown = clean_list(detailed.timeline_breakdown)
    detailed.risks_and_assumptions = clean_list(detailed.risks_and_assumptions)
    recalculate_hours(draft)

    current = ProjectScope.model_validate(brief.scope)
    scope = ProjectScope(
        brief_id=brief.id,
        similar_past_projects=current.similar_past_projects,
        high_level=draft.high_level,
        detailed=draft.detailed,
    )

    keep_original_as_first_version(db, brief)
    set_current_scope(db, brief, scope, "edit")
    return scope


# ---------------------------------------------------------------------------
# list_scope_versions  ->  GET /briefs/{brief_id}/scope/versions
# How it works:
#   1. Finds the brief (404).
#   2. Loads its versions, newest first.
#   3. Turns each into a short summary (hours, timeline, number of features).
#      The newest one is the current scope.
# ---------------------------------------------------------------------------
def list_scope_versions(db: Session, brief_id: str):
    get_brief_or_404(db, brief_id)
    rows = (
        db.query(ScopeVersion)
        .filter(ScopeVersion.brief_id == brief_id)
        .order_by(ScopeVersion.version.desc())  # Like .sort({ version: -1 }) in Mongoose
        .all()
    )

    summaries = []
    for index, row in enumerate(rows):
        saved = ProjectScope.model_validate(row.scope)
        summaries.append(ScopeVersionSummary(
            version=row.version,
            source=row.source,
            note=row.note,
            total_effort_hrs=saved.high_level.total_effort_hrs,
            estimated_timeline=saved.high_level.estimated_timeline,
            feature_count=len(saved.detailed.features_in_scope),
            created_at=row.created_at,
            is_current=(index == 0),
        ))
    return summaries


# ---------------------------------------------------------------------------
# restore_scope_version  ->  POST /briefs/{brief_id}/scope/versions/{version}/restore
# When: the user prefers an earlier scope (e.g. the AI's original before their edits).
# How it works:
#   1. Finds the brief (404) and the requested version (404 if it doesn't exist).
#   2. Copies that version's scope into a NEW "restore" version, so the
#      history only ever grows and nothing is overwritten.
#   3. It becomes the current scope; old documents are cleared.
# ---------------------------------------------------------------------------
def restore_scope_version(db: Session, brief_id: str, version: int):
    brief = get_brief_or_404(db, brief_id)
    row = (
        db.query(ScopeVersion)
        .filter(ScopeVersion.brief_id == brief_id, ScopeVersion.version == version)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Version {version} not found")

    scope = ProjectScope.model_validate(row.scope)
    set_current_scope(db, brief, scope, "restore", note=f"Restored from v{version}")
    return scope
