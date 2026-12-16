"""Tests for POST /briefs/{id}/documents and GET /briefs/{id}/documents/{type}.

- The generation tests use real Groq, but start from a hand-written scope (no /plan needed),
  so the whole file costs only ~2 Groq requests.
- The export tests use hand-written documents, so they cost nothing.
"""

import pytest

from app.config.database import SessionLocal
from app.models.brief import Brief
from app.schemas.documents import ClientDocument, DocumentsResponse, InternalSpec
from app.services.export_service import make_pdf_safe, sections_to_markdown
from app.services.llm_service import find_banned_terms

SAMPLE_SCOPE = {
    "brief_id": "sample",
    "similar_past_projects": ["PawTrail - Dog Walking Booking Platform"],
    "high_level": {
        "summary_needs": ["Dog owners book and pay for walks online", "Walkers see a clear daily schedule"],
        "deliverables": ["Booking web app", "Walker schedule view", "Card payments"],
        "core_stack": ["React + Vite", "FastAPI", "PostgreSQL", "Stripe"],
        "total_effort_hrs": 150,
        "estimated_timeline": "3-4 weeks",
    },
    "detailed": {
        "goals_and_users": ["Goal: move bookings online", "Users: dog owners and dog walkers"],
        "constraints": ["Budget around $15,000", "Launch by March 2027"],
        "features_in_scope": [
            {"feature_name": "Walk booking calendar", "description": "Owners pick a date, time and walker.",
             "frontend_hrs": 30, "backend_hrs": 25, "ai_or_integration_hrs": 0, "total_hrs": 55},
            {"feature_name": "Card payments", "description": "Owners pay by card with Stripe when booking.",
             "frontend_hrs": 10, "backend_hrs": 15, "ai_or_integration_hrs": 20, "total_hrs": 45},
            {"feature_name": "Walker daily schedule", "description": "Walkers see today's walks in order.",
             "frontend_hrs": 25, "backend_hrs": 25, "ai_or_integration_hrs": 0, "total_hrs": 50},
        ],
        "features_out_of_scope": ["Live GPS tracking of walks (later phase)"],
        "tech_stack": [
            {"layer": "Frontend", "technology": "React + Vite", "reason": "Fast, mobile-friendly web app."},
            {"layer": "Backend", "technology": "FastAPI", "reason": "Simple, quick API development."},
            {"layer": "Database", "technology": "PostgreSQL", "reason": "Reliable for bookings and payments."},
            {"layer": "Hosting", "technology": "Docker on AWS EC2", "reason": "Low-cost and easy to scale."},
        ],
        "timeline_breakdown": ["Weeks 1-2: Booking calendar ready for review", "Weeks 3-4: Payments and schedule ready for review"],
        "risks_and_assumptions": ["Assumes the client already has a Stripe account"],
    },
}

SAMPLE_INTERNAL_SPEC = {
    "project_title": "PawWalk Booking Platform",
    "executive_summary": "A booking app for dog owners — built with React and FastAPI → Stripe for payments.",
    "goals_and_users": ["Move bookings online", "Dog owners and walkers"],
    "features_in_scope": SAMPLE_SCOPE["detailed"]["features_in_scope"],
    "features_out_of_scope": ["Live GPS tracking"],
    "tech_stack": [
        {"layer": "Frontend", "technology": "React + Vite", "reason": "Fast, mobile-friendly web app."},
        {"layer": "Payments", "technology": "Stripe", "reason": "Cards | Apple Pay supported."},  # "|" inside a table cell
    ],
    "total_effort_hrs": 150,
    "timeline_breakdown": ["Weeks 1-2: Booking calendar ready for review"],
    "risks_and_assumptions": ["Stripe account is the owner’s responsibility"],
}

SAMPLE_CLIENT_DOCUMENT = {
    "project_title": "PawWalk Booking Platform",
    "overview": "Your customers will be able to book and pay for dog walks online — any time, from their phone.",
    "what_we_understand_you_need": ["More bookings made online"],
    "what_we_will_build": ["Customers can book a walk in a few taps"],
    "what_is_not_included": ["Live map tracking of walks"],
    "estimated_hours": 150,
    "estimated_timeline": "3-4 weeks",
    "next_steps_for_approval": ["Reply to confirm the features above"],
}


# ===========================================================================
# Plain-language check + PDF character safety (no AI, no database)
# ===========================================================================

def test_find_banned_terms_catches_tech_words():
    assert find_banned_terms("We store data in PostgreSQL on EC2") == ["PostgreSQL", "EC2"]
    assert find_banned_terms("built with fastapi") == ["FastAPI"]  # case-insensitive


def test_find_banned_terms_ignores_normal_english():
    assert find_banned_terms("We handle the rest of the setup for you") == []  # "rest" is not "REST"
    assert find_banned_terms("Restaurants can order in bulk") == []  # whole words only


def test_make_pdf_safe_replaces_fancy_punctuation():
    assert make_pdf_safe("Weeks 1–2 — owner’s “plan” → done…") == 'Weeks 1-2 - owner\'s "plan" -> done...'
    assert make_pdf_safe("pick\u2011up in 5\u202fmin") == "pick-up in 5 min"  # Non-breaking hyphen + narrow space
    assert "?" not in make_pdf_safe("Caf\u00e9\u2011style \u201cmenu\u201d\u00a0\u2014 2\u2009hrs")


# ===========================================================================
# POST /briefs/{id}/documents
# ===========================================================================

def test_documents_unknown_brief_returns_404(client):
    assert client.post("/briefs/does-not-exist/documents").status_code == 404


def test_documents_before_plan_returns_400(client, make_brief):
    brief_id = make_brief(needs={"goals": []}, scope=None)
    assert client.post(f"/briefs/{brief_id}/documents").status_code == 400


# ---------------------------------------------------------------------------
# documents_result  (module fixture — calls the real endpoint once)
# How it works: inserts a brief with SAMPLE_SCOPE already saved, calls
# POST /documents (2 Groq calls), and shares the result with the tests below.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def documents_result(client, make_brief):
    brief_id = make_brief(raw_text="Dog walking app brief", scope=SAMPLE_SCOPE)
    response = client.post(f"/briefs/{brief_id}/documents")
    return brief_id, response


def test_documents_return_valid_schemas(documents_result):
    response = documents_result[1]
    assert response.status_code == 200, response.text
    DocumentsResponse.model_validate(response.json())


def test_internal_spec_sections_are_filled(documents_result):
    spec = InternalSpec.model_validate(documents_result[1].json()["internal_spec"])
    assert spec.project_title.strip() != ""
    assert spec.executive_summary.strip() != ""
    assert len(spec.goals_and_users) > 0
    assert len(spec.features_out_of_scope) > 0
    assert len(spec.timeline_breakdown) > 0
    assert len(spec.risks_and_assumptions) > 0


def test_client_document_sections_are_filled(documents_result):
    doc = ClientDocument.model_validate(documents_result[1].json()["client_document"])
    assert doc.overview.strip() != ""
    assert len(doc.what_we_understand_you_need) > 0
    assert len(doc.what_we_will_build) > 0
    assert len(doc.what_is_not_included) > 0
    assert len(doc.next_steps_for_approval) > 0


def test_numbers_come_from_the_scope(documents_result):
    body = documents_result[1].json()
    spec = InternalSpec.model_validate(body["internal_spec"])
    doc = ClientDocument.model_validate(body["client_document"])

    assert spec.total_effort_hrs == 150
    assert [f.model_dump() for f in spec.features_in_scope] == SAMPLE_SCOPE["detailed"]["features_in_scope"]
    assert [layer.model_dump() for layer in spec.tech_stack] == SAMPLE_SCOPE["detailed"]["tech_stack"]
    assert doc.estimated_hours == 150
    assert doc.estimated_timeline == "3-4 weeks"
    assert doc.project_title == spec.project_title  # One title for both documents


def test_client_document_has_no_jargon(documents_result):
    client_json_text = documents_result[1].text.split('"client_document"')[1]
    assert find_banned_terms(client_json_text) == []


def test_gps_stays_out_of_what_we_build(documents_result):
    doc = ClientDocument.model_validate(documents_result[1].json()["client_document"])
    built_text = " ".join(doc.what_we_will_build).lower()
    assert "gps" not in built_text


def test_documents_are_saved_to_database(documents_result):
    brief_id, response = documents_result
    db = SessionLocal()
    row = db.get(Brief, brief_id)
    db.close()
    assert row.internal_spec == response.json()["internal_spec"]
    assert row.client_document == response.json()["client_document"]


# ===========================================================================
# GET /briefs/{id}/documents/{type}?format=md|pdf   (no AI — uses saved samples)
# ===========================================================================

@pytest.fixture(scope="module")
def exported_brief_id(make_brief):
    return make_brief(scope=SAMPLE_SCOPE, internal_spec=SAMPLE_INTERNAL_SPEC, client_document=SAMPLE_CLIENT_DOCUMENT)


def test_export_internal_markdown(client, exported_brief_id):
    response = client.get(f"/briefs/{exported_brief_id}/documents/internal?format=md")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    assert response.text.startswith("# PawWalk Booking Platform")
    assert "| Walk booking calendar |" in response.text  # Feature table row
    assert "Total effort: 150 hours." in response.text
    assert "Cards \\| Apple Pay" in response.text  # A "|" inside a cell is escaped so the table doesn't break


def test_export_client_markdown(client, exported_brief_id):
    response = client.get(f"/briefs/{exported_brief_id}/documents/client")  # format defaults to md
    assert response.status_code == 200
    assert "## What We Will Build" in response.text
    assert "About 150 hours of work, delivered over 3-4 weeks." in response.text


def test_export_pdfs(client, exported_brief_id):
    for doc_type in ["internal", "client"]:
        response = client.get(f"/briefs/{exported_brief_id}/documents/{doc_type}?format=pdf")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF")  # Every PDF file begins with these bytes
        assert f'scopeai-{doc_type}-' in response.headers["content-disposition"]


def test_export_rejects_bad_type_or_format(client, exported_brief_id):
    assert client.get(f"/briefs/{exported_brief_id}/documents/summary").status_code == 422
    assert client.get(f"/briefs/{exported_brief_id}/documents/client?format=docx").status_code == 422


def test_export_before_documents_returns_404(client, make_brief):
    brief_id = make_brief(scope=SAMPLE_SCOPE)
    assert client.get(f"/briefs/{brief_id}/documents/client?format=md").status_code == 404


def test_markdown_table_cells_stay_on_one_line():
    table = {"columns": ["Feature", "Why"], "rows": [["Booking", "Line one\nline two | more"]], "widths": [50, 50]}
    markdown = sections_to_markdown("Title", [{"heading": "Table", "table": table}])
    assert "| Booking | Line one line two \\| more |" in markdown
