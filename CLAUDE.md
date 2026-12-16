Good catch—the earlier file only had the **behavior rules**, not your full project blueprint. 

Below is the **complete, all-in-one `CLAUDE.md`** containing the entire ScopeAI specification (all endpoints, Postgres setup, Pydantic models, High-Level + Detailed scoping rules, Pinecone RAG, evals, Docker/AWS, MERN comments, and `FLOW.md` instructions) in a single file. Once you save this in `scopeai/CLAUDE.md`, Claude Code knows the entire project from start to finish.

---

## Save This as `scopeai/CLAUDE.md`

```markdown
# ScopeAI — Complete Project Blueprint & Claude Code Rules

You MUST follow every specification and rule in this file across all sessions.

## 1. Project Overview & Strict Scoping Rules
ScopeAI is an AI assistant that converts rough client input (call notes, emails, PDF briefs) into structured scoping documents:
1. Extracts structured client needs.
2. Generates clarifying discovery questions for missing details.
3. Retrieves similar past projects from Pinecone (RAG) to ground estimates.
4. Uses Gemini function calling to produce a **High-Level** and **Detailed** project scope.
5. Generates two final documents: `InternalSpec` (technical, for the dev team) and `ClientDocument` (plain language, zero jargon, for client approval), exportable as Markdown or PDF.

**CRITICAL SCOPING BOUNDARY (DO NOT VIOLATE):**
- Leave execution completely to the developer. **Do NOT generate step-by-step coding tasks, sprint plans, or developer implementation guides.**
- `POST /briefs/{id}/plan` must output a `ProjectScope` Pydantic model containing **ONLY**:
  1. **Needs** (goals, target users, constraints)
  2. **What We Build** (in-scope features/deliverables + explicit out-of-scope items)
  3. **Tech Stack + Effort in Hours + Timeline**
- Every scope output MUST include both:
  - **`high_level`**: Executive summary of needs, core deliverables, core stack, total effort in **hours**, and overall timeline window (e.g., `"4-5 weeks"`).
  - **`detailed`**: Full goals/users, constraints, granular feature-by-feature breakdown with **hours** split by Frontend/Backend/AI, explicit out-of-scope items, layer-by-layer tech stack with reasoning, milestone timeline windows, and risks.

---

## 2. Complete Tech Stack
- **Backend Language & API:** Python 3.12, FastAPI, Pydantic v2, Uvicorn
- **Database:** PostgreSQL (hosted on Neon) using `sqlalchemy` and `psycopg[binary]` with `JSONB` columns for nested structured data
- **AI & Agent Layer:** **Groq** (`groq` SDK, default model `openai/gpt-oss-120b`) for ALL text generation: strict JSON-schema structured outputs and a manual tool-calling loop. **Gemini** (`google-genai`, `gemini-embedding-001`) is used ONLY for embeddings (Pinecone RAG). Developer's decision, 2026-12-16.
- **Vector DB (RAG):** Pinecone (`pinecone` SDK) storing past projects with actual logged hours and stack
- **File Storage & PDF:** AWS S3 (`boto3`) for raw briefs & exports; `pypdf` for PDF text extraction; `markdown` / `fpdf2` (or `reportlab`) for PDF export
- **Testing & Evals:** `pytest` (unit tests + 10-brief eval suite)
- **Frontend:** React + Vite (deployed on Vercel)
- **Deployment:** Docker + AWS EC2 (`t3.micro` Ubuntu)

---

## 3. Exact Folder Structure
```text
scopeai/
  CLAUDE.md
  FLOW.md                     # Maintained by Claude Code: sequential build & reading guide
  README.md                   # Setup, Mermaid architecture diagram, eval pass rate
  backend/
    app/                      # MVC layout (mirrors a MERN backend) — chosen by the developer in Stage 2
      main.py                 # ≈ server.js: create app, CORS, mount routers (no route logic here)
      config/
        settings.py           # Loads .env once; exposes DATABASE_URL, GEMINI_API_KEY, GEMINI_MODEL, etc.
        database.py           # SQLAlchemy engine, SessionLocal, Base, get_db, create_tables, check_db_connection
        gemini.py             # Shared Gemini client (with retries) + check_gemini_connection
      models/                 # SQLAlchemy TABLE models only (≈ Mongoose models), one file per table
        brief.py              # Brief table
        scope_version.py      # ScopeVersion table (scope history: ai / edit / restore)
      schemas/                # Pydantic v2 schemas only (≈ Zod), grouped by domain (brief.py, scope.py, documents.py, ...)
      routes/                 # APIRouter per resource (≈ express.Router()); only parse request + call controller
      controllers/            # Request logic: validate, call services, read/write DB, raise HTTPException
      services/               # External integrations: llm_service.py (Gemini), pdf_service.py (pypdf),
                              # rag_service.py (Pinecone), storage_service.py (S3), export_service.py (MD/PDF)
    scripts/
      add_past_projects.py    # `python -m scripts.add_past_projects file.json | --list` — past projects live ONLY in Pinecone
    evals/
      briefs/                 # 10 sample client briefs for automated evaluation
      run_evals.py            # Pytest eval runner checking schema, sections, no jargon, no hallucinations
    tests/
      conftest.py             # Shared fixtures (TestClient, cleanup of created rows)
      test_<resource>.py      # One test file per route group (test_health.py, test_briefs.py, ...)
    Dockerfile
    requirements.txt
    .env                      # Local secrets (NEVER read or commit)
  frontend/                   # React + Vite 4-step UI (Upload -> Questions -> High-Level/Detailed Scope -> Docs)
```

---

## 4. Complete API Endpoints (`backend/app/main.py`)
1. `GET /health` — Verifies API is running and tests PostgreSQL connectivity.
2. `POST /briefs` — Accepts pasted text or uploaded PDF (`multipart/form-data`), uploads raw file to S3, extracts text via `pypdf`, creates a row in Postgres `briefs` table, and returns `{ "brief_id": "..." }`.
3. `POST /briefs/{id}/extract` — Runs Gemini structured extraction on raw text, saves `ClientNeeds` JSONB to Postgres, and returns `ClientNeeds`.
4. `GET /briefs/{id}/questions` — Compares `ClientNeeds` against a discovery checklist (budget, deadline, target users, integrations, success metrics) and returns `list[ClarifyingQuestion]`.
5. `POST /briefs/{id}/answers` — Saves user answers into Postgres `briefs` row.
6. `POST /briefs/{id}/plan` — Embeds client needs, searches Pinecone for top-3 similar past projects, runs Gemini function calling (`search_past_projects`, `estimate_effort`, `pick_stack`), saves `ProjectScope` (both `high_level` and `detailed`) to Postgres, and returns it.
7. `POST /briefs/{id}/documents` — Runs two separate Gemini calls from `ProjectScope` to generate `InternalSpec` and `ClientDocument`, validates both with Pydantic, saves to Postgres, and returns both.
8. `GET /briefs/{id}/documents/{type}` — `type` is `internal` or `client`; query param `format` is `md` or `pdf`. Returns downloadable file.

---

## 5. Exact Data Models (`backend/app/models.py` & Postgres)

### PostgreSQL Table (`briefs` in `db.py`)
- `id` (String / UUID primary key)
- `raw_text` (Text)
- `s3_key` (String, nullable)
- `needs` (JSONB, nullable) — stores `ClientNeeds`
- `questions` (JSONB, nullable) — stores `list[ClarifyingQuestion]` with answers
- `scope` (JSONB, nullable) — stores `ProjectScope`
- `internal_spec` (JSONB, nullable) — stores `InternalSpec`
- `client_document` (JSONB, nullable) — stores `ClientDocument`
- `created_at` (DateTime)

### Pydantic Models (`models.py`)
- **`ClientNeeds`**: `goals: list[str]`, `target_users: list[str]`, `must_have_features: list[str]`, `nice_to_have_features: list[str]`, `budget: str | None`, `deadline: str | None`, `integrations: list[str]`.
- **`ClarifyingQuestion`**: `id: str`, `question: str`, `why_it_matters: str`, `answer: str | None = None`.
- **`FeatureEstimate`**: `feature_name: str`, `description: str`, `frontend_hrs: int`, `backend_hrs: int`, `ai_or_integration_hrs: int`, `total_hrs: int`.
- **`StackLayer`**: `layer: str`, `technology: str`, `reason: str`.
- **`HighLevelScope`**: `summary_needs: list[str]`, `deliverables: list[str]`, `core_stack: list[str]`, `total_effort_hrs: int`, `estimated_timeline: str`.
- **`DetailedScope`**: `goals_and_users: list[str]`, `constraints: list[str]`, `features_in_scope: list[FeatureEstimate]`, `features_out_of_scope: list[str]`, `tech_stack: list[StackLayer]`, `timeline_breakdown: list[str]`, `risks_and_assumptions: list[str]`.
- **`ProjectScope`**: `brief_id: str`, `similar_past_projects: list[str]`, `high_level: HighLevelScope`, `detailed: DetailedScope`.
- **`InternalSpec`**: `project_title: str`, `executive_summary: str`, `goals_and_users: list[str]`, `features_in_scope: list[FeatureEstimate]`, `features_out_of_scope: list[str]`, `tech_stack: list[StackLayer]`, `total_effort_hrs: int`, `timeline_breakdown: list[str]`, `risks_and_assumptions: list[str]`.
- **`ClientDocument`**: `project_title: str`, `overview: str`, `what_we_understand_you_need: list[str]`, `what_we_will_build: list[str]`, `what_is_not_included: list[str]`, `estimated_hours: int`, `estimated_timeline: str`, `next_steps_for_approval: list[str]`.

---

## 6. Evals & AWS Deployment Requirements
- **Evals (`backend/evals/run_evals.py`):** Run 10 sample briefs through extract -> plan -> documents via `pytest`. Assert:
  1. Every response passes Pydantic schema validation.
  2. All required sections are non-empty.
  3. **Plain-language check:** `ClientDocument` contains ZERO banned technical terms (`FastAPI`, `PostgreSQL`, `SQLAlchemy`, `Pinecone`, `Docker`, `Pydantic`, `REST`, `JSONB`, `Uvicorn`, `EC2`, `S3`).
  4. **No invented features:** LLM-as-a-judge confirms all features trace back to the brief or answers.
- **AWS Deployment:**
  - `backend/Dockerfile` running `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
  - S3 bucket for brief uploads and document exports; EC2 (`t3.micro` Ubuntu) deployment instructions in `README.md`.

---

## 7. Mandatory Coding Style & MERN-to-Python Teaching Rules
1. **Simple, Beginner-Friendly Code:** Write clean, straightforward functions without clever one-liners or heavy abstractions.
2. **MERN-to-Python Inline Comments:** The developer knows MERN (Node, Express, React, MongoDB, Mongoose, Zod) and is learning Python, FastAPI, Pydantic, and PostgreSQL.
   - Add concise 1-line inline comments explaining new Python/FastAPI/SQLAlchemy/Pydantic concepts using MERN analogies (e.g., `# FastAPI equivalent of: const app = express()`, `# Pydantic BaseModel — works like a Zod or Mongoose schema`, `# JSONB column — stores nested JSON inside Postgres just like a Mongo document`, `# uvicorn app.main:app --reload — Python's equivalent of "npm run dev"`).
   - Comment each new concept once per file so the code stays clean.
3. **"How it works" Blocks:** Above every function and class in controllers, routes, services, schemas, models, config, and tests/conftest, add a comment block in plain, easy English:
   ```python
   # ---------------------------------------------------------------------------
   # function_name  ->  METHOD /endpoint   (endpoint only for controllers/routes)
   # How it works:
   #   1. First step in simple words.
   #   2. Next step ...
   # ---------------------------------------------------------------------------
   ```

---

## 8. Mandatory `FLOW.md` Sequential Reading Guide
- Maintain `scopeai/FLOW.md` in the root folder and update it **after every build step**.
- Organize `FLOW.md` in the **exact chronological order** the app is built:
  1. **Step # & Title**
  2. **Exact File Reading Order:** Numbered list of files (`1. backend/app/db.py` -> `2. backend/app/models.py` -> ...) so the developer can open them in sequence and read the MERN comments like a story.
  3. **How Data Flows (Express/Mongo Parallel):** Plain-English explanation of what happens when the endpoint runs.
  4. **Run & Verify Command:** Exact terminal command (`uvicorn` or `pytest`) to test that step.

---

## 9. Execution & Security Rules
1. **Never read, print, or commit `.env` or `*.pem` files.** Load all keys with `python-dotenv` + `os.getenv()`.
2. **Build Sequentially in Clean Stages:** Do not dump 20 files at once. Build one stage at a time in this exact order:
   - **Stage 1:** Backend setup, Neon Postgres (`db.py`), `GET /health`, and Gemini connection check (`llm.py`).
   - **Stage 2:** Pydantic schemas (`models.py`), `POST /briefs` (PDF/text intake), and `POST /briefs/{id}/extract`.
   - **Stage 3:** `GET /briefs/{id}/questions`, `POST /briefs/{id}/answers`, and `POST /briefs/{id}/plan` (High-Level + Detailed `ProjectScope` with Gemini function calling).
   - **Stage 4:** Pinecone RAG (`rag.py` + 6 sample past projects in `data/past_projects/`) wired into `POST /briefs/{id}/plan`.
   - **Stage 5:** Dual document generation (`POST /briefs/{id}/documents`) and Markdown/PDF export (`GET /briefs/{id}/documents/{type}`).
   - **Stage 6:** React + Vite frontend (`frontend/`) with 4-step workflow and High-Level/Detailed scope toggle.
   - **Stage 7:** AWS S3 integration (`storage.py`), `Dockerfile`, 10-brief `pytest` eval suite (`evals/`), and `README.md`.
3. **At Every Stage:** Present a 3–5 bullet plan first -> write the code -> run `pytest` to prove it works -> update `FLOW.md` -> pause for my confirmation before starting the next stage.
```

---



## Current Progress
_Last updated: 2026-12-16 (update at the end of every stage)_

- [x] **Stage 1** — Backend setup, Neon Postgres, `GET /health`, Gemini connection check
- [x] **Stage 2** — Pydantic schemas, `POST /briefs` (text/PDF intake), `POST /briefs/{id}/extract` (MVC layout adopted)
- [x] **Stage 3** — `GET /questions`, `POST /answers`, `POST /plan` (High-Level + Detailed scope via Gemini function calling)
- [x] **Stage 4** — Pinecone RAG with 6 past projects, wired into `/plan` (now Pinecone-only: `python -m scripts.add_past_projects`)
- [x] **Stage 5** — `POST /briefs/{id}/documents` (InternalSpec + ClientDocument, jargon check) and `GET /briefs/{id}/documents/{type}?format=md|pdf` — 55 tests
- [x] **Groq switch** — text generation moved from Gemini to Groq; Gemini kept for embeddings only
- [x] **Stage 6** — React + Vite frontend, 4-step workflow, High-Level/Detailed toggle; 8 mocked Playwright tests + live run
- [x] **Stage 7** — S3 (`storage_service.py`, optional), Dockerfile (built + health-checked), 10-brief eval suite (`evals/`, 9/10 passed), README — 60 backend tests
- [x] **Step 8** — past projects Pinecone-only (no local `data/`), past-project names never shown in UI or AI text, cream/serif UI redesign with AI loading panel, JSON retry + 429 on daily quota
- [x] **Step 9** — local audit: split `/health` (+ `/health/live` for Docker), brief size limits, S3-or-local storage, `ALLOWED_ORIGINS`, `backend/.env.example`, React key + stale-state fixes (no deploy)
- [x] **Step 10** — live progress over SSE (`/plan/stream`, `/documents/stream`), scope editor + `scope_versions` history (edit/restore), Regenerate documents, 409 on stale docs — 92 backend tests, 12 mocked UI tests
- [ ] **Next (optional)** — real AWS deploy (EC2 + S3 bucket + HTTPS) and Vercel frontend deploy

**Notes:** Groq free tier = 100 requests/day and 8K tokens/minute per model (prompt + `max_completion_tokens` is
reserved, so keep `max_completion_tokens` small). Out of 120b quota? Calls fall back to `gpt-oss-20b` automatically (also 100 requests/day); when both are used up the API returns 429.
A full 10-brief eval run costs ~75 Groq requests; use `EVAL_LIMIT=N`.
