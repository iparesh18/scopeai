"""Shared setup for the eval suite (pytest loads this automatically, like a Jest setup file)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config.database import SessionLocal
from app.main import app
from app.models.brief import Brief

RESULTS_FILE = Path(__file__).parent / "results.json"


# ---------------------------------------------------------------------------
# client  (fixture — one TestClient for the whole eval run)
# How it works: starts the app in-process (like supertest) so evals call the
# real endpoints, with real Groq, Gemini embeddings, Pinecone and Postgres.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# eval_results  (fixture — collects every brief's results for the report)
# How it works:
#   1. Each eval test appends a dict with its brief name and check results.
#   2. When the whole run ends, writes evals/results.json, prints a summary
#      with the pass rate, and deletes the brief rows the evals created.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def eval_results():
    results = []
    yield results  # All eval tests run here

    passed = 0
    for result in results:
        if result["passed"]:
            passed = passed + 1
    total = len(results)

    summary = {"passed": passed, "total": total, "pass_rate": f"{passed}/{total}", "briefs": results}
    RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n\n===== ScopeAI eval summary =====")
    for result in results:
        mark = "PASS" if result["passed"] else "FAIL"
        failed_checks = [name for name, check in result["checks"].items() if not check["passed"]]
        extra = f"  (failed: {', '.join(failed_checks)})" if failed_checks else ""
        print(f"  {mark}  {result['brief']}  {result.get('total_hrs', '?')} hrs, {result.get('timeline', '?')}{extra}")
    print(f"Pass rate: {passed}/{total}   (details in evals/results.json)")

    db = SessionLocal()
    for result in results:
        if result.get("brief_id"):
            brief = db.get(Brief, result["brief_id"])
            if brief is not None:
                db.delete(brief)
    db.commit()
    db.close()
