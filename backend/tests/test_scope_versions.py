"""Tests for editing the scope and its version history (no AI calls, so they cost nothing).

PUT  /briefs/{id}/scope
GET  /briefs/{id}/scope/versions
POST /briefs/{id}/scope/versions/{version}/restore
"""

import copy

from app.config.database import SessionLocal
from app.models.brief import Brief

SCOPE = {
    "brief_id": "x",
    "similar_past_projects": ["Private Past Project"],
    "high_level": {
        "summary_needs": ["Order ahead online"],
        "deliverables": ["Ordering web app"],
        "core_stack": ["React", "FastAPI"],
        "total_effort_hrs": 40,
        "estimated_timeline": "2 weeks",
    },
    "detailed": {
        "goals_and_users": ["Shorter queues"],
        "constraints": [],
        "features_in_scope": [
            {"feature_name": "Online ordering", "description": "Browse and order.",
             "frontend_hrs": 20, "backend_hrs": 15, "ai_or_integration_hrs": 5, "total_hrs": 40},
        ],
        "features_out_of_scope": ["Loyalty card"],
        "tech_stack": [{"layer": "Frontend", "technology": "React", "reason": "Fast."}],
        "timeline_breakdown": ["Weeks 1-2: ordering ready"],
        "risks_and_assumptions": ["No deadline given"],
    },
}
DOCUMENT = {"project_title": "Old document"}


# ---------------------------------------------------------------------------
# edited_draft  (helper)
# How it works: copies the scope's high_level + detailed (the editable part)
# and adds a second feature with a wrong total and a blank list item, like a
# real form submit might.
# ---------------------------------------------------------------------------
def edited_draft():
    draft = copy.deepcopy({"high_level": SCOPE["high_level"], "detailed": SCOPE["detailed"]})
    draft["detailed"]["features_in_scope"].append(
        {"feature_name": "Staff screen", "description": "See new orders.",
         "frontend_hrs": 10, "backend_hrs": 10, "ai_or_integration_hrs": 0, "total_hrs": 0}
    )
    draft["detailed"]["risks_and_assumptions"].append("   ")
    return draft


def test_edit_saves_recalculated_scope_and_clears_documents(client, make_brief):
    brief_id = make_brief(scope=SCOPE, internal_spec=DOCUMENT, client_document=DOCUMENT)

    response = client.put(f"/briefs/{brief_id}/scope", json=edited_draft())
    assert response.status_code == 200, response.text
    scope = response.json()
    assert scope["detailed"]["features_in_scope"][1]["total_hrs"] == 20
    assert scope["high_level"]["total_effort_hrs"] == 60  # 40 + 20, recalculated
    assert scope["detailed"]["risks_and_assumptions"] == ["No deadline given"]  # Blank item dropped
    assert scope["similar_past_projects"] == ["Private Past Project"]  # Kept from the old scope
    assert scope["brief_id"] == brief_id

    db = SessionLocal()
    brief = db.get(Brief, brief_id)
    assert brief.scope["high_level"]["total_effort_hrs"] == 60
    assert brief.internal_spec is None and brief.client_document is None  # Stale documents cleared
    db.close()


def test_first_edit_keeps_the_original_scope_as_v1(client, make_brief):
    brief_id = make_brief(scope=SCOPE)  # A brief planned before versions existed (no history rows)
    client.put(f"/briefs/{brief_id}/scope", json=edited_draft())

    versions = client.get(f"/briefs/{brief_id}/scope/versions").json()
    assert [(v["version"], v["source"], v["is_current"]) for v in versions] == [(2, "edit", True), (1, "ai", False)]
    assert versions[0]["total_effort_hrs"] == 60
    assert versions[1]["total_effort_hrs"] == 40
    assert versions[0]["feature_count"] == 2


def test_restore_copies_an_old_version_into_a_new_one(client, make_brief):
    brief_id = make_brief(scope=SCOPE, client_document=DOCUMENT)
    client.put(f"/briefs/{brief_id}/scope", json=edited_draft())  # v1 ai (40 h), v2 edit (60 h)

    response = client.post(f"/briefs/{brief_id}/scope/versions/1/restore")
    assert response.status_code == 200
    assert response.json()["high_level"]["total_effort_hrs"] == 40

    versions = client.get(f"/briefs/{brief_id}/scope/versions").json()
    assert [(v["version"], v["source"]) for v in versions] == [(3, "restore"), (2, "edit"), (1, "ai")]
    assert versions[0]["note"] == "Restored from v1"


def test_restore_unknown_version_is_404(client, make_brief):
    brief_id = make_brief(scope=SCOPE)
    assert client.post(f"/briefs/{brief_id}/scope/versions/7/restore").status_code == 404


def test_edit_before_plan_is_400(client, make_brief):
    brief_id = make_brief(scope=None)
    assert client.put(f"/briefs/{brief_id}/scope", json=edited_draft()).status_code == 400


def test_edit_rejects_broken_values(client, make_brief):
    brief_id = make_brief(scope=SCOPE)

    no_features = edited_draft()
    no_features["detailed"]["features_in_scope"] = []
    assert client.put(f"/briefs/{brief_id}/scope", json=no_features).status_code == 400

    negative = edited_draft()
    negative["detailed"]["features_in_scope"][0]["backend_hrs"] = -5
    response = client.put(f"/briefs/{brief_id}/scope", json=negative)
    assert response.status_code == 400
    assert "between 0 and" in response.json()["detail"]

    blank_name = edited_draft()
    blank_name["detailed"]["features_in_scope"][0]["feature_name"] = "  "
    assert client.put(f"/briefs/{brief_id}/scope", json=blank_name).status_code == 400

    text_hours = edited_draft()
    text_hours["detailed"]["features_in_scope"][0]["frontend_hrs"] = "lots"
    assert client.put(f"/briefs/{brief_id}/scope", json=text_hours).status_code == 422  # Pydantic type check


def test_versions_for_unknown_brief_is_404(client):
    assert client.get("/briefs/does-not-exist/scope/versions").status_code == 404
