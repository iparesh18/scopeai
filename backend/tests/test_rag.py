"""Tests for Pinecone RAG (rag_service + the search_past_projects tool).

Past projects live ONLY in Pinecone (not on the server), so these tests read them back from there.
Searches use Gemini *embeddings* (a separate, much larger quota than text generation).
"""

import pytest

from app.services import rag_service
from app.services.scope_tools import search_past_projects

REQUIRED_KEYS = ["id", "name", "client_type", "summary", "features", "stack",
                 "estimated_hrs", "logged_hrs", "duration_weeks", "lessons_learned"]

# A tiny made-up project for the no-network test (real ones live only in Pinecone)
SAMPLE_PROJECT = {
    "id": "sample", "name": "Sample - Florist Ordering", "client_type": "Florist",
    "summary": "Online bouquet ordering with delivery dates.",
    "features": [{"name": "Bouquet catalogue", "frontend_hrs": 10, "backend_hrs": 6, "ai_or_integration_hrs": 0}],
    "stack": ["React", "FastAPI"], "estimated_hrs": 14, "logged_hrs": 16, "duration_weeks": 2,
    "lessons_learned": ["Photos took longer than planned."],
}


# ---------------------------------------------------------------------------
# stored_projects  (module fixture)
# How it works: reads every past project back from Pinecone ONCE for this file.
# Fails loudly if the index is empty, because then /plan would have nothing
# to ground its estimates on.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def stored_projects():
    projects = rag_service.list_stored_projects()
    assert len(projects) >= 6, "Pinecone is missing past projects - add them with scripts.add_past_projects"
    return projects


# ---------- Stored data (Pinecone reads, no embeddings) ----------

def test_stored_projects_have_all_fields(stored_projects):
    for project in stored_projects:
        for key in REQUIRED_KEYS:
            assert key in project, f"{project.get('id')} is missing {key}"


def test_logged_hours_match_feature_hours(stored_projects):
    for project in stored_projects:
        total = 0
        for feature in project["features"]:
            total += feature["frontend_hrs"] + feature["backend_hrs"] + feature["ai_or_integration_hrs"]
        assert total == project["logged_hrs"], project["id"]


def test_project_to_text_describes_the_project():
    text = rag_service.project_to_text(SAMPLE_PROJECT)
    assert SAMPLE_PROJECT["name"] in text
    assert "Bouquet catalogue" in text


# ---------- Pinecone search (network) ----------

def test_pet_booking_query_finds_dog_walking_project(stored_projects):
    results = rag_service.search_similar_projects("Booking app for a pet care business with online payments")
    assert len(results) > 0
    assert results[0]["name"] == "PawTrail - Dog Walking Booking Platform"


def test_results_are_best_first_and_above_threshold(stored_projects):
    results = rag_service.search_similar_projects("Physio clinic appointment booking with SMS reminders")
    assert len(results) <= rag_service.TOP_K
    scores = [r["similarity"] for r in results]
    assert scores == sorted(scores, reverse=True)  # Best match first
    for score in scores:
        assert score >= rag_service.MIN_SIMILARITY
    assert results[0]["name"] == "MediQ - Clinic Appointment Portal"


def test_results_include_real_logged_hours(stored_projects):
    result = rag_service.search_similar_projects("Online cake ordering for a small bakery")[0]
    assert result["logged_hrs"] > 0
    for feature in result["features_with_logged_hours"]:
        assert feature["total_hrs"] == feature["frontend_hrs"] + feature["backend_hrs"] + feature["ai_or_integration_hrs"]


def test_unrelated_query_returns_no_weak_matches(stored_projects):
    results = rag_service.search_similar_projects("Satellite telemetry ingestion pipeline for a space agency")
    assert results == []


def test_agent_tool_uses_pinecone(stored_projects):
    results = search_past_projects("dog walking booking with walker schedules")
    assert results[0]["name"] == "PawTrail - Dog Walking Booking Platform"
