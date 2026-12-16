"""Tests for POST /briefs and POST /briefs/{id}/extract. Run from backend/ with:  pytest -v"""

from fpdf import FPDF

from app.config.database import SessionLocal
from app.models.brief import Brief
from app.schemas.brief import ClientNeeds

SAMPLE_BRIEF = (
    "We run a dog walking company in Austin. We want a mobile-friendly web app where dog owners "
    "can book walks and pay online, and our walkers can see their daily schedule. "
    "Must have: a booking calendar, online card payments through Stripe, and a walker schedule view. "
    "Nice to have later: live GPS tracking of walks. "
    "Our budget is around $15,000 and we want to launch by March 2027. "
    "It also needs to sync with our Google Calendar."
)

BRIEF_WITHOUT_BUDGET = (
    "I own a small bakery. I want a simple website where customers can see our menu "
    "and place pickup orders for cakes."
)


def make_pdf_bytes(text):
    """Build a one-page PDF in memory so tests don't need a fixture file."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


def read_brief_row(brief_id):
    db = SessionLocal()
    brief = db.get(Brief, brief_id)
    db.close()
    return brief


# ---------- POST /briefs ----------

def test_create_brief_from_text(client, created_ids):
    # data={...} sends multipart/form-data fields — like FormData.append("text", ...) in the browser
    response = client.post("/briefs", data={"text": SAMPLE_BRIEF})

    assert response.status_code == 201
    brief_id = response.json()["brief_id"]
    created_ids.append(brief_id)

    row = read_brief_row(brief_id)
    assert row.raw_text == SAMPLE_BRIEF
    assert row.needs is None  # Not extracted yet


def test_create_brief_from_pdf(client, created_ids):
    pdf_bytes = make_pdf_bytes(SAMPLE_BRIEF)
    # files={...} sends an uploaded file: (filename, bytes, content type)
    response = client.post("/briefs", files={"file": ("brief.pdf", pdf_bytes, "application/pdf")})

    assert response.status_code == 201
    brief_id = response.json()["brief_id"]
    created_ids.append(brief_id)

    row = read_brief_row(brief_id)
    assert "dog walking company" in row.raw_text


def test_create_brief_rejects_empty_request(client):
    response = client.post("/briefs", data={"text": "   "})
    assert response.status_code == 400


def test_create_brief_rejects_text_and_file_together(client):
    pdf_bytes = make_pdf_bytes(SAMPLE_BRIEF)
    response = client.post(
        "/briefs",
        data={"text": SAMPLE_BRIEF},
        files={"file": ("brief.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 400


def test_create_brief_rejects_non_pdf_file(client):
    response = client.post("/briefs", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 400


def test_create_brief_rejects_broken_pdf(client):
    response = client.post("/briefs", files={"file": ("brief.pdf", b"not really a pdf", "application/pdf")})
    assert response.status_code == 400


def test_create_brief_rejects_huge_pdf(client):
    too_big = b"%PDF-1.4\n" + b"0" * (10 * 1024 * 1024)
    response = client.post("/briefs", files={"file": ("brief.pdf", too_big, "application/pdf")})
    assert response.status_code == 413


def test_create_brief_rejects_text_that_is_too_long(client):
    response = client.post("/briefs", data={"text": "word " * 4000})  # 20,000 characters
    assert response.status_code == 400
    assert "too long" in response.json()["detail"]


# ---------- POST /briefs/{id}/extract ----------

def test_extract_unknown_brief_returns_404(client):
    response = client.post("/briefs/does-not-exist/extract")
    assert response.status_code == 404


def test_extract_returns_and_saves_client_needs(client, created_ids):
    brief_id = client.post("/briefs", data={"text": SAMPLE_BRIEF}).json()["brief_id"]
    created_ids.append(brief_id)

    response = client.post(f"/briefs/{brief_id}/extract")
    assert response.status_code == 200

    # model_validate = ClientNeedsZod.parse(obj) — fails the test if the shape is wrong
    needs = ClientNeeds.model_validate(response.json())
    assert len(needs.goals) > 0
    assert len(needs.target_users) > 0
    assert len(needs.must_have_features) > 0
    assert len(needs.nice_to_have_features) > 0  # GPS tracking was marked "nice to have later"
    assert needs.budget is not None and "15" in needs.budget
    assert needs.deadline is not None and "2027" in needs.deadline
    assert any("calendar" in item.lower() for item in needs.integrations)

    # The same data must be saved in the JSONB column
    row = read_brief_row(brief_id)
    assert row.needs == needs.model_dump()


def test_extract_does_not_invent_budget_or_deadline(client, created_ids):
    brief_id = client.post("/briefs", data={"text": BRIEF_WITHOUT_BUDGET}).json()["brief_id"]
    created_ids.append(brief_id)

    needs = ClientNeeds.model_validate(client.post(f"/briefs/{brief_id}/extract").json())
    assert needs.budget is None
    assert needs.deadline is None
