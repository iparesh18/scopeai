"""Tests for POST /briefs/{id}/plan. Uses real Groq (+ Gemini embeddings), so the plan is generated ONCE and shared by the tests."""

import pytest

from app.config.database import SessionLocal
from app.models.brief import Brief
from app.schemas.scope import ProjectScope

DOG_WALKING_NEEDS = {
    "goals": ["Let dog owners book and pay for walks online", "Give walkers a clear daily schedule"],
    "target_users": ["Dog owners", "Dog walkers"],
    "must_have_features": ["Walk booking calendar", "Online card payments via Stripe", "Walker daily schedule view"],
    "nice_to_have_features": ["Live GPS tracking of walks"],
    "budget": "around $15,000",
    "deadline": "March 2027",
    "integrations": ["Stripe", "Google Calendar"],
}

ANSWERED_QUESTIONS = [
    {"id": "success_metrics", "question": "How will you measure whether this project is a success after launch?",
     "why_it_matters": "...", "answer": "80% of bookings made online within 3 months."},
]


# ---------------------------------------------------------------------------
# plan_result  (module fixture — calls the real endpoint once)
# How it works: inserts a brief with known needs + one answer, calls POST /plan,
# and shares (brief_id, response) with every test below so we only pay for one plan.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def plan_result(client, make_brief):
    brief_id = make_brief(raw_text="Dog walking app brief", needs=DOG_WALKING_NEEDS, questions=ANSWERED_QUESTIONS)
    response = client.post(f"/briefs/{brief_id}/plan")
    return brief_id, response


def test_plan_unknown_brief_returns_404(client):
    assert client.post("/briefs/does-not-exist/plan").status_code == 404


def test_plan_before_extract_returns_400(client, make_brief):
    brief_id = make_brief(needs=None)
    assert client.post(f"/briefs/{brief_id}/plan").status_code == 400


def test_plan_returns_valid_project_scope(plan_result):
    brief_id, response = plan_result
    assert response.status_code == 200, response.text

    scope = ProjectScope.model_validate(response.json())
    assert scope.brief_id == brief_id
    # RAG: the dog-walking past project must be found in Pinecone and listed
    assert len(scope.similar_past_projects) > 0
    assert "PawTrail - Dog Walking Booking Platform" in scope.similar_past_projects


def test_high_level_sections_are_filled(plan_result):
    scope = ProjectScope.model_validate(plan_result[1].json())
    high = scope.high_level
    assert len(high.summary_needs) > 0
    assert len(high.deliverables) > 0
    assert len(high.core_stack) > 0
    assert high.total_effort_hrs > 0
    assert high.estimated_timeline.strip() != ""


def test_detailed_sections_are_filled(plan_result):
    scope = ProjectScope.model_validate(plan_result[1].json())
    detailed = scope.detailed
    assert len(detailed.goals_and_users) > 0
    assert len(detailed.constraints) > 0
    assert len(detailed.features_in_scope) > 0
    assert len(detailed.features_out_of_scope) > 0
    assert len(detailed.tech_stack) > 0
    assert len(detailed.timeline_breakdown) > 0
    assert len(detailed.risks_and_assumptions) > 0
    for layer in detailed.tech_stack:
        assert layer.reason.strip() != ""


def test_hours_add_up(plan_result):
    scope = ProjectScope.model_validate(plan_result[1].json())
    grand_total = 0
    for feature in scope.detailed.features_in_scope:
        assert feature.total_hrs == feature.frontend_hrs + feature.backend_hrs + feature.ai_or_integration_hrs
        grand_total += feature.total_hrs
    assert scope.high_level.total_effort_hrs == grand_total


def test_nice_to_have_is_out_of_scope(plan_result):
    scope = ProjectScope.model_validate(plan_result[1].json())
    out_of_scope_text = " ".join(scope.detailed.features_out_of_scope).lower()
    assert "gps" in out_of_scope_text

    in_scope_names = " ".join(f.feature_name for f in scope.detailed.features_in_scope).lower()
    assert "gps" not in in_scope_names


def test_plan_has_no_sprint_or_task_lists(plan_result):
    text = plan_result[1].text.lower()
    assert "sprint" not in text


def test_plan_is_saved_to_database(plan_result):
    brief_id, response = plan_result
    db = SessionLocal()
    row = db.get(Brief, brief_id)
    db.close()
    assert row.scope == response.json()
