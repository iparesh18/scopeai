"""Tests for GET /briefs/{id}/questions and POST /briefs/{id}/answers. No AI calls — runs fast."""

from app.config.database import SessionLocal
from app.models.brief import Brief

# Needs with budget, deadline and integrations missing
INCOMPLETE_NEEDS = {
    "goals": ["Let customers order cakes online"],
    "target_users": ["Bakery customers"],
    "must_have_features": ["Menu page", "Pickup ordering"],
    "nice_to_have_features": [],
    "budget": None,
    "deadline": None,
    "integrations": [],
}

# Needs where every checklist item is already filled in
COMPLETE_NEEDS = {
    "goals": ["Let members book classes"],
    "target_users": ["Studio members", "Trainers"],
    "must_have_features": ["Class booking", "Payments"],
    "nice_to_have_features": ["Referral program"],
    "budget": "$20,000",
    "deadline": "June 2027",
    "integrations": ["Stripe"],
}


def question_ids(response):
    ids = []
    for question in response.json():
        ids.append(question["id"])
    return ids


# ---------- GET /questions ----------

def test_questions_unknown_brief_returns_404(client):
    assert client.get("/briefs/does-not-exist/questions").status_code == 404


def test_questions_before_extract_returns_400(client, make_brief):
    brief_id = make_brief(needs=None)
    assert client.get(f"/briefs/{brief_id}/questions").status_code == 400


def test_questions_ask_about_missing_details(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    response = client.get(f"/briefs/{brief_id}/questions")

    assert response.status_code == 200
    ids = question_ids(response)
    assert "budget" in ids
    assert "deadline" in ids
    assert "integrations" in ids
    assert "success_metrics" in ids
    assert "target_users" not in ids  # Already known, so we don't ask
    assert "core_features" not in ids

    for question in response.json():
        assert question["question"] != ""
        assert question["why_it_matters"] != ""
        assert question["answer"] is None


def test_complete_needs_only_ask_success_metrics(client, make_brief):
    brief_id = make_brief(needs=COMPLETE_NEEDS)
    response = client.get(f"/briefs/{brief_id}/questions")
    assert question_ids(response) == ["success_metrics"]


def test_questions_are_saved_and_stay_the_same(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    first = client.get(f"/briefs/{brief_id}/questions").json()
    second = client.get(f"/briefs/{brief_id}/questions").json()
    assert first == second

    db = SessionLocal()
    row = db.get(Brief, brief_id)
    db.close()
    assert row.questions == first


# ---------- POST /answers ----------

def test_answers_before_questions_returns_400(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    response = client.post(f"/briefs/{brief_id}/answers", json={"answers": [{"question_id": "budget", "answer": "$5k"}]})
    assert response.status_code == 400


def test_answers_are_saved(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    client.get(f"/briefs/{brief_id}/questions")

    # json={...} sends a JSON body — like axios.post(url, {...})
    response = client.post(f"/briefs/{brief_id}/answers", json={"answers": [
        {"question_id": "budget", "answer": "  Around $8,000  "},
        {"question_id": "deadline", "answer": "Before Christmas"},
    ]})
    assert response.status_code == 200

    answers = {}
    for question in response.json():
        answers[question["id"]] = question["answer"]
    assert answers["budget"] == "Around $8,000"  # Extra spaces trimmed
    assert answers["deadline"] == "Before Christmas"
    assert answers["success_metrics"] is None  # Not answered yet

    # Answers are persisted: GET /questions now returns them too
    saved = client.get(f"/briefs/{brief_id}/questions").json()
    assert saved == response.json()


def test_answering_again_replaces_old_answer(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    client.get(f"/briefs/{brief_id}/questions")
    client.post(f"/briefs/{brief_id}/answers", json={"answers": [{"question_id": "budget", "answer": "$5k"}]})
    response = client.post(f"/briefs/{brief_id}/answers", json={"answers": [{"question_id": "budget", "answer": "$9k"}]})

    budget = [q for q in response.json() if q["id"] == "budget"][0]
    assert budget["answer"] == "$9k"


def test_unknown_question_id_returns_400(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    client.get(f"/briefs/{brief_id}/questions")
    response = client.post(f"/briefs/{brief_id}/answers", json={"answers": [{"question_id": "favorite_color", "answer": "blue"}]})
    assert response.status_code == 400


def test_empty_answer_body_returns_422(client, make_brief):
    brief_id = make_brief(needs=INCOMPLETE_NEEDS)
    client.get(f"/briefs/{brief_id}/questions")
    # 422 = FastAPI's automatic "request body failed validation" error (like a Zod error)
    assert client.post(f"/briefs/{brief_id}/answers", json={"answers": []}).status_code == 422
