"""ScopeAI eval suite: runs sample client briefs through the WHOLE pipeline and grades the output.

    extract -> questions -> plan -> documents      (real Groq + Gemini embeddings + Pinecone + Postgres)

Checks for every brief:
  1. schema        - every response passes Pydantic validation
  2. sections      - every required section is non-empty
  3. hours_add_up  - feature totals and the grand total are consistent everywhere
  4. no_jargon     - the ClientDocument contains none of the banned technical words
  5. no_invented   - an AI judge confirms every feature traces back to the brief

Run from backend/:
    pytest evals/run_evals.py -v -s                  # all 10 briefs
    EVAL_LIMIT=2 pytest evals/run_evals.py -v -s     # only the first 2 (saves quota)
Each brief costs about 7-8 Groq requests. Groq's free tier allows 100 requests and ~200K tokens
per model per day, so a full 10-brief run needs the Developer plan or two days.
"""

import os
from pathlib import Path

import pytest
from pydantic import BaseModel, Field

from app.config.settings import GROQ_JUDGE_MODEL
from app.schemas.brief import ClientNeeds
from app.schemas.documents import DocumentsResponse
from app.schemas.question import ClarifyingQuestion
from app.schemas.scope import ProjectScope
from app.services.llm_service import find_banned_terms, generate_json

BRIEFS_DIR = Path(__file__).parent / "briefs"


# ---------------------------------------------------------------------------
# load_brief_files
# How it works: lists evals/briefs/*.txt in name order; EVAL_LIMIT=N keeps the first N.
# ---------------------------------------------------------------------------
def load_brief_files():
    files = sorted(BRIEFS_DIR.glob("*.txt"))
    limit = os.getenv("EVAL_LIMIT")
    if limit:
        files = files[: int(limit)]
    return files


# ---------------------------------------------------------------------------
# JudgeVerdict  (what the AI judge must answer with)
# ---------------------------------------------------------------------------
class JudgeVerdict(BaseModel):
    invented_features: list[str] = Field(
        description="Features in the scope or client document that the brief did NOT ask for and that are not "
                    "necessary supporting work for something it asked for. Empty list if none."
    )
    reasoning: str = Field(description="One or two sentences explaining the verdict.")


JUDGE_INSTRUCTIONS = """You are a strict reviewer checking an agency's project scope against the client's original brief.
List every feature or promise in the SCOPE FEATURES or CLIENT PROMISES that the brief did not ask for.

Allowed (do NOT list these):
- Anything stated or clearly implied in the brief or the client's answers.
- Necessary supporting work for a requested feature (e.g. user accounts or login when users must book or pay,
  an admin screen to manage content the client asked to publish, basic hosting/setup).
- Items the scope explicitly marks as out of scope or a later phase.

List only genuine additions (e.g. a chat feature, an analytics dashboard, or extra notifications nobody asked for).
"""


# ---------------------------------------------------------------------------
# judge_invented_features  (LLM-as-a-judge)
# How it works:
#   1. Shows a second model (GROQ_JUDGE_MODEL, a different one from the writer)
#      the brief, the in-scope features and what the client document promises.
#   2. Gets back a JudgeVerdict listing anything that was invented.
# ---------------------------------------------------------------------------
def judge_invented_features(brief_text, scope, client_document):
    feature_lines = []
    for feature in scope.detailed.features_in_scope:
        feature_lines.append(f"- {feature.feature_name}: {feature.description}")
    promise_lines = []
    for item in client_document.what_we_will_build:
        promise_lines.append(f"- {item}")

    prompt = (
        f"CLIENT BRIEF:\n{brief_text}\n\n"
        f"SCOPE FEATURES (in scope):\n" + "\n".join(feature_lines) + "\n\n"
        f"OUT OF SCOPE:\n" + "\n".join(f"- {item}" for item in scope.detailed.features_out_of_scope) + "\n\n"
        f"CLIENT PROMISES (what we will build):\n" + "\n".join(promise_lines)
    )
    return generate_json(JUDGE_INSTRUCTIONS, prompt, JudgeVerdict, temperature=0, max_tokens=1500, model=GROQ_JUDGE_MODEL)


# ---------------------------------------------------------------------------
# check  (tiny helper to build one check result)
# ---------------------------------------------------------------------------
def check(passed, detail=""):
    return {"passed": bool(passed), "detail": detail}


# ---------------------------------------------------------------------------
# empty_sections  (helper)
# How it works: returns the names of any fields in `values` that are empty
# (empty string, empty list or 0), so the report says exactly what's missing.
# ---------------------------------------------------------------------------
def empty_sections(prefix, values):
    missing = []
    for name, value in values.items():
        if value in ("", [], 0, None) or (isinstance(value, str) and value.strip() == ""):
            missing.append(f"{prefix}.{name}")
    return missing


# ---------------------------------------------------------------------------
# test_brief  (one test per brief file)
# How it works:
#   1. Sends the brief through POST /briefs -> /extract -> GET /questions ->
#      /plan -> /documents (questions are left unanswered, so the scope must
#      list assumptions instead).
#   2. Runs the 5 checks and records them in eval_results (for results.json).
#   3. Fails the test if any check failed, naming which ones.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("brief_file", load_brief_files(), ids=lambda path: path.stem)
def test_brief(client, eval_results, brief_file):
    brief_text = brief_file.read_text(encoding="utf-8")
    result = {"brief": brief_file.stem, "checks": {}, "passed": False}
    eval_results.append(result)

    # --- 1. Run the pipeline through the real API ---
    created = client.post("/briefs", data={"text": brief_text})
    assert created.status_code == 201, created.text
    brief_id = created.json()["brief_id"]
    result["brief_id"] = brief_id

    steps = [
        ("extract", client.post(f"/briefs/{brief_id}/extract")),
        ("questions", client.get(f"/briefs/{brief_id}/questions")),
        ("plan", client.post(f"/briefs/{brief_id}/plan")),
        ("documents", client.post(f"/briefs/{brief_id}/documents")),
    ]
    responses = {}
    for name, response in steps:
        if response.status_code != 200:
            result["checks"]["pipeline"] = check(False, f"{name} returned {response.status_code}: {response.text[:300]}")
            pytest.fail(f"{name} failed: {response.text[:300]}")
        responses[name] = response.json()
    result["checks"]["pipeline"] = check(True)

    # --- Check 1: schema validation ---
    try:
        needs = ClientNeeds.model_validate(responses["extract"])
        questions = [ClarifyingQuestion.model_validate(item) for item in responses["questions"]]
        scope = ProjectScope.model_validate(responses["plan"])
        documents = DocumentsResponse.model_validate(responses["documents"])
        result["checks"]["schema"] = check(True)
    except Exception as error:
        result["checks"]["schema"] = check(False, str(error)[:300])
        pytest.fail(f"Schema validation failed: {error}")

    result["total_hrs"] = scope.high_level.total_effort_hrs
    result["timeline"] = scope.high_level.estimated_timeline
    result["similar_past_projects"] = scope.similar_past_projects
    result["unanswered_questions"] = len(questions)

    # --- Check 2: required sections are non-empty ---
    spec = documents.internal_spec
    doc = documents.client_document
    missing = []
    missing += empty_sections("needs", {"goals": needs.goals, "must_have_features": needs.must_have_features})
    missing += empty_sections("high_level", scope.high_level.model_dump())
    missing += empty_sections("detailed", {
        "goals_and_users": scope.detailed.goals_and_users,
        "features_in_scope": scope.detailed.features_in_scope,
        "tech_stack": scope.detailed.tech_stack,
        "timeline_breakdown": scope.detailed.timeline_breakdown,
        "risks_and_assumptions": scope.detailed.risks_and_assumptions,
    })
    missing += empty_sections("internal_spec", {
        "project_title": spec.project_title,
        "executive_summary": spec.executive_summary,
        "features_in_scope": spec.features_in_scope,
        "tech_stack": spec.tech_stack,
    })
    missing += empty_sections("client_document", {
        "overview": doc.overview,
        "what_we_understand_you_need": doc.what_we_understand_you_need,
        "what_we_will_build": doc.what_we_will_build,
        "next_steps_for_approval": doc.next_steps_for_approval,
    })
    result["checks"]["sections"] = check(not missing, ", ".join(missing))

    # --- Check 3: hours are consistent everywhere ---
    feature_sum = 0
    bad_rows = []
    for feature in scope.detailed.features_in_scope:
        feature_sum += feature.total_hrs
        if feature.total_hrs != feature.frontend_hrs + feature.backend_hrs + feature.ai_or_integration_hrs:
            bad_rows.append(feature.feature_name)
    hours_ok = (
        not bad_rows
        and scope.high_level.total_effort_hrs == feature_sum
        and spec.total_effort_hrs == feature_sum
        and doc.estimated_hours == feature_sum
    )
    result["checks"]["hours_add_up"] = check(hours_ok, f"feature sum {feature_sum}, bad rows {bad_rows}")

    # --- Check 4: plain language (no banned technical words for the client) ---
    banned = find_banned_terms(doc.model_dump_json())
    result["checks"]["no_jargon"] = check(not banned, ", ".join(banned))

    # --- Check 5: nothing invented (LLM-as-a-judge) ---
    verdict = judge_invented_features(brief_text, scope, doc)
    result["checks"]["no_invented"] = check(not verdict.invented_features,
                                            "; ".join(verdict.invented_features) or verdict.reasoning)

    failed = [name for name, item in result["checks"].items() if not item["passed"]]
    result["passed"] = not failed
    assert not failed, f"Failed checks: {failed} -> " + str({name: result['checks'][name]['detail'] for name in failed})
