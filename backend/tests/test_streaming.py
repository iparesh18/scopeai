"""Tests for the live progress streams: POST /briefs/{id}/plan/stream and /documents/stream.

The AI calls are replaced with fakes (monkeypatch), so these tests are fast, free
and predictable, and don't use any Groq quota. They check the plumbing: event
order, the final result, error events, and that results are really saved.
"""

import json

from app.config.database import SessionLocal
from app.controllers import document_controller, scope_controller
from app.models.brief import Brief
from app.models.scope_version import ScopeVersion
from app.schemas.documents import ClientDocumentDraft, InternalSpecDraft
from app.schemas.progress import ProgressEvent
from app.schemas.scope import ScopeDraft

NEEDS = {
    "goals": ["Let customers order online"],
    "target_users": ["Café customers"],
    "must_have_features": ["Online ordering"],
    "nice_to_have_features": [],
    "budget": None,
    "deadline": None,
    "integrations": [],
}

DRAFT = {
    "high_level": {
        "summary_needs": ["Order ahead online"],
        "deliverables": ["Ordering web app"],
        "core_stack": ["React", "FastAPI"],
        "total_effort_hrs": 999,  # Wrong on purpose: the controller must recalculate it
        "estimated_timeline": "2 weeks",
    },
    "detailed": {
        "goals_and_users": ["Shorter queues"],
        "constraints": [],
        "features_in_scope": [
            {"feature_name": "Online ordering", "description": "Browse and order.",
             "frontend_hrs": 20, "backend_hrs": 15, "ai_or_integration_hrs": 5, "total_hrs": 1},
        ],
        "features_out_of_scope": ["Loyalty card"],
        "tech_stack": [{"layer": "Frontend", "technology": "React", "reason": "Fast."}],
        "timeline_breakdown": ["Weeks 1-2: ordering ready"],
        "risks_and_assumptions": ["No deadline given"],
    },
}

SCOPE = {"brief_id": "x", "similar_past_projects": [], **DRAFT}

INTERNAL_DRAFT = InternalSpecDraft(
    project_title="Order Ahead",
    executive_summary="A small ordering app.",
    goals_and_users=["Shorter queues"],
    features_out_of_scope=["Loyalty card"],
    timeline_breakdown=["Weeks 1-2: ordering ready"],
    risks_and_assumptions=["No deadline given"],
)


# ---------------------------------------------------------------------------
# client_draft  (helper)
# How it works: builds a fake client document; `overview` lets a test sneak in a banned word.
# ---------------------------------------------------------------------------
def client_draft(overview="Order from your phone and skip the queue."):
    return ClientDocumentDraft(
        overview=overview,
        what_we_understand_you_need=["Fewer people waiting"],
        what_we_will_build=["Customers can order in a few taps"],
        what_is_not_included=["A loyalty card"],
        next_steps_for_approval=["Reply to confirm"],
    )


# ---------------------------------------------------------------------------
# read_events  (helper — a tiny SSE parser, like the one in frontend/src/api.js)
# How it works:
#   1. An SSE body is blocks separated by a blank line ("\n\n").
#   2. In each block, "event: name" gives the event name and "data: {...}" the JSON.
#   3. Blocks starting with ":" are keep-alive comments and are skipped.
#   Returns a list of (event_name, data) pairs in the order they arrived.
# ---------------------------------------------------------------------------
def read_events(body):
    events = []
    for block in body.split("\n\n"):
        name = None
        data = None
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data = json.loads(line[len("data:"):].strip())
        if name is not None:
            events.append((name, data))
    return events


# ---------------------------------------------------------------------------
# fake_plan_ai  (helper)
# How it works: swaps Pinecone + both Groq steps for fakes. The fake research is
# a generator, like the real one: it yields one tool update and returns notes.
# ---------------------------------------------------------------------------
def fake_plan_ai(monkeypatch):
    def fake_research(context_text):
        yield ProgressEvent(stage="research", message="Picking the right stack…")
        return "research notes"

    monkeypatch.setattr(scope_controller, "search_past_projects", lambda query: [])
    monkeypatch.setattr(scope_controller, "research_steps", fake_research)
    monkeypatch.setattr(scope_controller, "write_project_scope", lambda needs, notes: ScopeDraft.model_validate(DRAFT))


def test_plan_stream_unknown_brief_is_a_real_404(client):
    response = client.post("/briefs/does-not-exist/plan/stream")
    assert response.status_code == 404


def test_plan_stream_before_extract_is_a_real_400(client, make_brief):
    brief_id = make_brief(needs=None)
    assert client.post(f"/briefs/{brief_id}/plan/stream").status_code == 400


def test_plan_stream_sends_progress_then_the_saved_scope(client, make_brief, monkeypatch):
    fake_plan_ai(monkeypatch)
    brief_id = make_brief(needs=NEEDS)

    response = client.post(f"/briefs/{brief_id}/plan/stream")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    events = read_events(response.text)
    names = [name for name, data in events]
    stages = [data["stage"] for name, data in events if name == "progress"]
    assert names[-1] == "done"
    assert stages == ["search", "research", "research", "write", "save"]
    assert "Picking the right stack…" in [data["message"] for name, data in events if name == "progress"]

    scope = events[-1][1]
    assert scope["brief_id"] == brief_id
    assert scope["detailed"]["features_in_scope"][0]["total_hrs"] == 40  # 20 + 15 + 5, not the AI's 1
    assert scope["high_level"]["total_effort_hrs"] == 40

    db = SessionLocal()
    saved = db.get(Brief, brief_id)
    versions = db.query(ScopeVersion).filter(ScopeVersion.brief_id == brief_id).all()
    db.close()
    assert saved.scope["high_level"]["total_effort_hrs"] == 40
    assert [(v.version, v.source) for v in versions] == [(1, "ai")]


def test_plan_json_endpoint_uses_the_same_steps(client, make_brief, monkeypatch):
    fake_plan_ai(monkeypatch)
    brief_id = make_brief(needs=NEEDS)

    response = client.post(f"/briefs/{brief_id}/plan")
    assert response.status_code == 200
    assert response.json()["high_level"]["total_effort_hrs"] == 40


def test_plan_stream_ai_failure_becomes_an_error_event(client, make_brief, monkeypatch):
    fake_plan_ai(monkeypatch)

    def broken_research(context_text):
        raise RuntimeError("Groq is down")
        yield  # Never reached; the `yield` just makes this a generator like the real one

    monkeypatch.setattr(scope_controller, "research_steps", broken_research)
    brief_id = make_brief(needs=NEEDS)

    events = read_events(client.post(f"/briefs/{brief_id}/plan/stream").text)
    assert events[-1] == ("error", {"status": 502, "detail": "AI scoping failed, please try again"})

    db = SessionLocal()
    assert db.get(Brief, brief_id).scope is None  # Nothing half-done was saved
    db.close()


def test_documents_stream_before_plan_is_a_real_400(client, make_brief):
    brief_id = make_brief(needs=NEEDS)
    assert client.post(f"/briefs/{brief_id}/documents/stream").status_code == 400


def test_documents_stream_sends_progress_then_both_documents(client, make_brief, monkeypatch):
    monkeypatch.setattr(document_controller, "write_internal_spec", lambda scope: INTERNAL_DRAFT)
    monkeypatch.setattr(document_controller, "write_client_document", lambda scope, words_to_avoid=None: client_draft())
    brief_id = make_brief(needs=NEEDS, scope=SCOPE)

    events = read_events(client.post(f"/briefs/{brief_id}/documents/stream").text)
    stages = [data["stage"] for name, data in events if name == "progress"]
    assert stages == ["internal", "client", "jargon", "save"]
    assert events[-1][0] == "done"
    assert events[-1][1]["client_document"]["estimated_timeline"] == "2 weeks"

    db = SessionLocal()
    assert db.get(Brief, brief_id).client_document["project_title"] == "Order Ahead"
    db.close()


def test_documents_stream_reports_the_jargon_rewrite(client, make_brief, monkeypatch):
    drafts = [client_draft("Built with Docker."), client_draft()]  # First has jargon, second is clean
    monkeypatch.setattr(document_controller, "write_internal_spec", lambda scope: INTERNAL_DRAFT)
    monkeypatch.setattr(document_controller, "write_client_document", lambda scope, words_to_avoid=None: drafts.pop(0))
    brief_id = make_brief(needs=NEEDS, scope=SCOPE)

    events = read_events(client.post(f"/briefs/{brief_id}/documents/stream").text)
    messages = [data["message"] for name, data in events if name == "progress"]
    assert "Found some jargon, rewriting it in plain English…" in messages
    assert events[-1][0] == "done"


def test_documents_are_not_saved_if_the_scope_changed_meanwhile(client, make_brief, monkeypatch):
    brief_id = make_brief(needs=NEEDS, scope=SCOPE)

    # While the "AI" writes the client document, someone edits the scope in another tab
    def write_while_scope_changes(scope, words_to_avoid=None):
        db = SessionLocal()
        brief = db.get(Brief, brief_id)
        changed = json.loads(json.dumps(SCOPE))  # Deep copy, like structuredClone()
        changed["high_level"]["estimated_timeline"] = "6 weeks"
        brief.scope = changed
        db.commit()
        db.close()
        return client_draft()

    monkeypatch.setattr(document_controller, "write_internal_spec", lambda scope: INTERNAL_DRAFT)
    monkeypatch.setattr(document_controller, "write_client_document", write_while_scope_changes)

    events = read_events(client.post(f"/briefs/{brief_id}/documents/stream").text)
    assert events[-1][0] == "error"
    assert events[-1][1]["status"] == 409

    db = SessionLocal()
    assert db.get(Brief, brief_id).client_document is None
    db.close()
