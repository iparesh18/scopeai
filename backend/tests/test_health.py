"""Tests for the health endpoints. Run from backend/ with:  pytest -v"""

from sqlalchemy import inspect

from app.config.database import engine


# pytest runs every function named test_* — like it("...") blocks in Jest.
# `client` is the fixture from conftest.py, injected just by naming it.
def test_health_checks_database(client):
    response = client.get("/health")

    assert response.status_code == 200  # assert = Jest's expect(...).toBe(...)
    assert response.json() == {"status": "ok", "database": "ok"}


def test_full_health_also_checks_ai_services(client):
    body = client.get("/health?full=true").json()

    assert set(body.keys()) == {"status", "database", "groq", "groq_model", "embeddings"}
    assert body["groq"] == "ok", f"Groq check failed: {body['groq']}"
    assert body["embeddings"] == "ok", f"Gemini embeddings check failed: {body['embeddings']}"
    assert body["status"] == "ok"


def test_liveness_check_needs_nothing_external(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_briefs_table_exists(client):
    assert "briefs" in inspect(engine).get_table_names()
