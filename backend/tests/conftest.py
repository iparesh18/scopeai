"""Shared test setup. pytest loads conftest.py automatically — like Jest's globalSetup / setup files.

A "fixture" is a reusable piece of setup that a test asks for by naming it as a parameter.
"""

import pytest
from fastapi.testclient import TestClient  # Like supertest(app) — calls routes without starting a real server

from app.config.database import SessionLocal
from app.main import app
from app.models.brief import Brief


# ---------------------------------------------------------------------------
# delete_briefs  (plain helper)
# How it works: opens a DB session, deletes each brief id that still exists, saves.
# ---------------------------------------------------------------------------
def delete_briefs(brief_ids):
    db = SessionLocal()
    for brief_id in brief_ids:
        brief = db.get(Brief, brief_id)
        if brief is not None:
            db.delete(brief)
    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# local_storage_in_temp_folder  (autouse fixture — runs for EVERY test automatically)
# How it works: when S3 is off, uploads go to LOCAL_STORAGE_DIR. This points that
# folder at a throwaway temp folder, so tests never leave files in backend/.
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def local_storage_in_temp_folder(monkeypatch, tmp_path):
    from app.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "local_storage"))


# ---------------------------------------------------------------------------
# client  (fixture — one TestClient for the whole test run)
# How it works: `with TestClient(app)` runs the app's startup (creates tables)
# before the tests and its shutdown after. scope="session" = like a top-level beforeAll.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# created_ids  (fixture — cleanup list for one test)
# How it works: the test appends ids of briefs it created through the API;
# after the test finishes, those rows are deleted (like afterEach cleanup).
# ---------------------------------------------------------------------------
@pytest.fixture
def created_ids():
    ids = []
    yield ids  # The test runs here
    delete_briefs(ids)


# ---------------------------------------------------------------------------
# make_brief  (fixture — a "factory" that inserts brief rows directly)
# How it works:
#   1. Tests call make_brief(needs={...}) to put a row straight into the DB,
#      skipping AI steps (faster, free, predictable). They can also pre-fill
#      scope / internal_spec / client_document to start at a later step.
#   2. Every id it creates is remembered and deleted when the test module ends.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def make_brief():
    ids = []

    def _make_brief(raw_text="Test brief", needs=None, questions=None, scope=None, internal_spec=None, client_document=None):
        db = SessionLocal()
        brief = Brief(
            raw_text=raw_text,
            needs=needs,
            questions=questions,
            scope=scope,
            internal_spec=internal_spec,
            client_document=client_document,
        )
        db.add(brief)
        db.commit()
        brief_id = brief.id
        db.close()
        ids.append(brief_id)
        return brief_id

    yield _make_brief  # Tests receive the function itself
    delete_briefs(ids)
