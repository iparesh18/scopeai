# ScopeAI — Build Flow & Reading Guide

Read this top to bottom. Each step lists the files in the order to open them, so the MERN comments
inside read like a story. Every step adds onto the one before it.

---

## Folder Map (MVC — same idea as a MERN backend)

```text
backend/
  app/
    main.py              ≈ server.js       create app, CORS, mount routers
    config/
      settings.py        ≈ config/env.js   reads .env once (DATABASE_URL, GROQ_API_KEY, GEMINI_API_KEY, ...)
      database.py        ≈ config/db.js    Postgres engine, session, get_db, create_tables
      groq_client.py     ≈ config/ai.js    one shared Groq client (text generation, with retries) + health check
      gemini_embeddings.py                 one shared Gemini client used ONLY for embeddings (RAG) + health check
    models/              ≈ models/         DATABASE TABLES (SQLAlchemy) — like Mongoose models
      brief.py           ≈ models/Brief.js
    schemas/             ≈ validators/     DATA SHAPES (Pydantic) — like Zod schemas
      brief.py                             ClientNeeds, BriefCreatedResponse
      question.py                          ClarifyingQuestion, AnswersRequest
      scope.py                             FeatureEstimate, StackLayer, HighLevelScope, DetailedScope, ProjectScope
      documents.py                         InternalSpec, ClientDocument (+ the *Draft shapes the AI fills)
    routes/              ≈ routes/         URL → controller wiring (APIRouter = express.Router())
      health_routes.py                     GET /health
      brief_routes.py                      POST /briefs, POST /briefs/{id}/extract
      question_routes.py                   GET /briefs/{id}/questions, POST /briefs/{id}/answers
      scope_routes.py                      POST /briefs/{id}/plan
      document_routes.py                   POST /briefs/{id}/documents, GET /briefs/{id}/documents/{type}
    controllers/         ≈ controllers/    request logic: validate, call services, read/write DB
      health_controller.py
      brief_controller.py
      question_controller.py
      scope_controller.py
      document_controller.py
    services/            ≈ services/       business rules + outside things (Groq, Gemini embeddings, PDF, Pinecone, S3)
      llm_service.py                       every Groq text-generation call
      pdf_service.py                       PDF → text
      question_service.py                  discovery checklist → questions (no AI)
      scope_tools.py                       the 3 tools the AI can call while scoping
      rag_service.py                       embeddings + Pinecone: add, list and search past projects
      export_service.py                    saved documents → Markdown or PDF files (fpdf2)
      storage_service.py                   optional AWS S3 uploads (raw briefs + exported files)
  scripts/               ≈ "scripts" in package.json
    add_past_projects.py                   python -m scripts.add_past_projects file.json | --list  (Pinecone is the only copy)
  tests/                 ≈ __tests__/      pytest (conftest.py = shared Jest setup)
  evals/                                   10 sample briefs + run_evals.py (graded end-to-end runs)
  Dockerfile, .dockerignore                the production image (secrets come from --env-file, never baked in)
frontend/                ≈ a Vite React app (it IS one)
  src/api.js                               every fetch() to the backend in one place
  src/App.jsx                              the 4-step state machine (upload → questions → scope → documents)
  src/components/*.jsx                     one component per step + Stepper + BusyBanner
  e2e/                                     Playwright tests (mocked API + an optional live run)
```

> **AI providers (changed after Step 5):** text generation (extract, scope, documents, eval judge) runs on
> **Groq** (`openai/gpt-oss-120b`). **Gemini** is used only for **embeddings** (Pinecone RAG). Where Steps 1–5
> below say "Gemini" for writing text, read "Groq"; see "Switch to Groq" after Step 5 for what changed.

**Reading tip:** every function has a `# How it works:` comment block above it with numbered steps in
plain English. Read those first, then the code underneath.

**Why both `models/` and `schemas/`?** In MERN, a Mongoose schema does two jobs: it defines the
database document *and* validates its shape. In Python those jobs are split. `models/` holds the
SQLAlchemy tables (what's stored in Postgres). `schemas/` holds the Pydantic classes, which validate
API input and output and also tell the AI what JSON to return.

**Request path:** `main.py` → `routes/*` → `controllers/*` → `services/*` and `models/*` → response.

**Auto-generated (never edit, all git-ignored):** `__pycache__/` (compiled bytecode cache),
`.venv/` (≈ `node_modules`), `.pytest_cache/` (pytest's cache).

### Prisma ↔ SQLAlchemy Cheat Sheet (we use SQLAlchemy — Python's main ORM)
| What you want | Prisma (Node) | SQLAlchemy (this project) |
|---|---|---|
| Define a table | `model Brief { ... }` in `schema.prisma` | `class Brief(Base)` in `app/models/brief.py` |
| Optional field | `s3_key String?` | `Column(String, nullable=True)` |
| JSON field | `needs Json?` | `Column(JSONB, nullable=True)` |
| Create tables | `npx prisma db push` | `create_tables()` at startup (`Base.metadata.create_all`) |
| Versioned migrations | `npx prisma migrate dev` | Alembic (not added yet) |
| Client / connection | `const prisma = new PrismaClient()` | `engine` + `SessionLocal()` in `config/database.py` |
| Find by id | `prisma.brief.findUnique({ where: { id } })` | `db.get(Brief, id)` |
| Create | `prisma.brief.create({ data: {...} })` | `db.add(Brief(...))` then `db.commit()` |
| Update | `prisma.brief.update({ where: { id }, data: {...} })` | `brief.needs = {...}` then `db.commit()` |
| Delete | `prisma.brief.delete({ where: { id } })` | `db.delete(brief)` then `db.commit()` |
| Find many | `prisma.brief.findMany({ where: {...} })` | `db.query(Brief).filter(Brief.x == y).all()` |

Big difference: Prisma saves on every call. SQLAlchemy collects your changes in the session and only
writes them to Postgres when you call `db.commit()`. Like batching several Prisma calls in `prisma.$transaction`.

---

## Step 1 — Backend Setup, Neon Postgres, `GET /health`, Gemini Connection Check

### Exact File Reading Order
1. `backend/requirements.txt` — the Python version of `package.json` dependencies (installed with `pip`).
2. `backend/app/config/settings.py` — `load_dotenv()` (≈ `require("dotenv").config()`) and reads every env var once.
3. `backend/app/config/database.py` — `create_engine` (≈ `mongoose.connect`), `SessionLocal`, `Base`, `get_db`, `create_tables`, `check_db_connection`.
4. `backend/app/models/brief.py` — the `briefs` table (≈ `mongoose.model("Brief", schema)`), with JSONB columns for the nested data later steps will save.
5. `backend/app/config/groq_client.py` — `get_client()` (one shared Groq client with automatic retries) and `check_groq_connection()`.
   Then `backend/app/config/gemini_embeddings.py` — the Gemini client, used only for embeddings.
6. `backend/app/controllers/health_controller.py` — runs both checks and builds the JSON.
7. `backend/app/routes/health_routes.py` — `router.get("/health")`.
8. `backend/app/main.py` — `app = FastAPI()` (≈ `const app = express()`), CORS, startup hook that creates tables, and `include_router` (≈ `app.use`).
9. `backend/pytest.ini`, `backend/tests/conftest.py`, `backend/tests/test_health.py` — test config, shared fixtures, health tests.

### How Data Flows (Express/Mongo Parallel)
- **Startup:** `uvicorn` imports `main.py`, which imports the config. `.env` is loaded and the engine is built. The `lifespan` hook runs `create_tables()` → `CREATE TABLE IF NOT EXISTS briefs (...)`. Mongo creates collections on first write; Postgres needs the table first.
- **`GET /health`:** route → `get_health()` controller. It runs `SELECT 1` on Neon (≈ a Mongo ping) lists Groq's models (proves the key works and `GROQ_MODEL` exists) and looks up the Gemini embedding model. Neither generates text, so no quota is used. Then it returns:
  ```json
  {"status": "ok", "database": "ok", "groq": "ok", "groq_model": "openai/gpt-oss-120b", "embeddings": "ok"}
  ```
  If a check fails, `status` becomes `"degraded"` and that field shows only the error type. The full error goes to the server console.

### Run & Verify Command
```bash
cd backend
py -3.12 -m venv .venv                  # one-time: create the virtual env (≈ a project-local node_modules)
.venv\Scripts\Activate.ps1              # PowerShell (cmd: .venv\Scripts\activate)
pip install -r requirements-dev.txt     # ≈ npm install (runtime deps + pytest/httpx/moto)

pytest tests/test_health.py -v          # ≈ npm test
uvicorn app.main:app --reload           # ≈ npm run dev → http://127.0.0.1:8000/health
```
`backend/.env` needs `DATABASE_URL`, `GROQ_API_KEY`, `GEMINI_API_KEY` (embeddings) and `PINECONE_API_KEY` (Step 4). Optional: `GROQ_MODEL` (default `openai/gpt-oss-120b`), `GROQ_JUDGE_MODEL`, `ALLOWED_ORIGINS` (old name `FRONTEND_ORIGINS` still works), `AWS_S3_BUCKET`, `AWS_REGION`, `LOCAL_STORAGE_DIR`.
Interactive API docs (a built-in Swagger/Postman): http://127.0.0.1:8000/docs

---

## Step 2 — Pydantic Schemas, `POST /briefs` (Text/PDF Intake), `POST /briefs/{id}/extract`

### Exact File Reading Order
1. `backend/app/schemas/brief.py` — `BriefCreatedResponse` and `ClientNeeds` (Pydantic ≈ Zod). The `Field(description=...)` text is what Gemini reads to fill each field.
2. `backend/app/services/pdf_service.py` — `extract_text_from_pdf()` with `pypdf` (≈ `pdf-parse`).
3. `backend/app/services/llm_service.py` — now read `EXTRACT_INSTRUCTIONS` and `extract_client_needs()`: Gemini structured output with `response_schema=ClientNeeds`.
4. `backend/app/controllers/brief_controller.py` — `get_brief_or_404`, `create_brief`, `extract_brief_needs`.
5. `backend/app/routes/brief_routes.py` — `Form`/`File`/`UploadFile` (≈ multer), `Depends(get_db)` (≈ middleware injection), path params.
6. `backend/app/main.py` — `app.include_router(brief_routes.router, prefix="/briefs")` (≈ `app.use("/briefs", briefRoutes)`).
7. `backend/tests/conftest.py` — the `created_ids` fixture that deletes test rows afterwards.
8. `backend/tests/test_briefs.py` — intake tests (text, PDF, bad input) and extraction tests (real Gemini).

### How Data Flows (Express/Mongo Parallel)
- **`POST /briefs`** (`multipart/form-data`, field `text` **or** `file`):
  route reads the form fields, like `upload.single("file")` + `req.body` with multer → `create_brief()` controller:
  1. Rejects the request with 400 if both fields or neither are sent, if the file isn't a `.pdf`, or if the PDF is broken or has no text.
  2. For a PDF it reads the bytes, then `pdf_service` pulls out the text.
  3. `Brief(raw_text=...)` → `db.add()` → `db.commit()` (≈ `new Brief({...}).save()`).
  4. Returns `201 {"brief_id": "<uuid>"}`.
  (`s3_key` stays empty until Stage 7 adds S3.)
- **`POST /briefs/{brief_id}/extract`:** route → `extract_brief_needs()` controller:
  1. `db.get(Brief, id)` (≈ `Brief.findById`) → 404 if missing.
  2. `llm_service.extract_client_needs(raw_text)` sends the brief to Gemini with `response_schema=ClientNeeds`, so Gemini must return JSON in exactly that shape. `ClientNeeds.model_validate_json` then validates it (≈ `Zod.parse`).
  3. `brief.needs = needs.model_dump()` stores it in the JSONB column (≈ setting a nested object on a Mongo doc), then `db.commit()`.
  4. Returns the `ClientNeeds` JSON. If Gemini fails → 502.
  Example output:
  ```json
  {"goals": ["Allow members to book classes and purchase class packs", "..."],
   "target_users": ["Studio members", "Trainers"],
   "must_have_features": ["Class booking", "Payment processing for class packs", "Trainer view of booked members"],
   "nice_to_have_features": ["Referral program"],
   "budget": null, "deadline": "before summer 2027", "integrations": []}
  ```

### Run & Verify Command
```bash
cd backend
pip install -r requirements.txt         # new packages: python-multipart, pypdf, fpdf2
pytest -v                               # → 11 passed (health + briefs)

uvicorn app.main:app --reload
# In another terminal (Git Bash / curl):
curl -X POST http://127.0.0.1:8000/briefs -F "text=Bakery wants an online cake ordering site, launch by June."
curl -X POST http://127.0.0.1:8000/briefs -F "file=@path/to/brief.pdf"
curl -X POST http://127.0.0.1:8000/briefs/<brief_id>/extract
```
Or click through both endpoints at http://127.0.0.1:8000/docs ("Try it out").

---

## Step 3 — Discovery Questions, Answers, and `POST /plan` (High-Level + Detailed Scope with Gemini Function Calling)

### Exact File Reading Order
1. `backend/app/schemas/question.py` — `ClarifyingQuestion` (one question and its answer) and `AnswersRequest` (the JSON body for `/answers`).
2. `backend/app/schemas/scope.py` — `FeatureEstimate`, `StackLayer`, `HighLevelScope`, `DetailedScope`, `ScopeDraft` (what Gemini fills in) and `ProjectScope` (what we return and save).
3. `backend/app/services/question_service.py` — `build_clarifying_questions()`: plain `if` checks against the discovery checklist. No AI.
4. `backend/app/services/scope_tools.py` — the 3 tools Gemini may call: `search_past_projects` (empty until Step 4), `estimate_effort` (baseline hours table), `pick_stack` (agency standard stack). Read the module docstring first; it explains function calling.
5. `backend/app/services/llm_service.py` — now read the STEP 3 section: `SCOPING_RULES`, `build_project_context()`, `run_scope_research()` (AI call #1, with tools), `write_project_scope()` (AI call #2, structured JSON). The retry settings live in `config/gemini.py`.
6. `backend/app/controllers/brief_controller.py` — the new shared helper `require_needs()`, and `extract_brief_needs` now clears out-of-date questions and scope.
7. `backend/app/controllers/question_controller.py` — `get_questions()` and `save_answers()` (note the JSONB "assign a new list" comment).
8. `backend/app/controllers/scope_controller.py` — `create_project_scope()` runs the whole plan; `recalculate_hours()` fixes the math.
9. `backend/app/routes/question_routes.py` and `backend/app/routes/scope_routes.py` — thin routes; a body typed as a Pydantic model works like `req.body` checked with Zod.
10. `backend/app/main.py` — two more `include_router(..., prefix="/briefs")` lines.
11. `backend/tests/conftest.py` (new `make_brief` factory), `tests/test_questions.py`, `tests/test_plan.py`.

### How Data Flows (Express/Mongo Parallel)
- **`GET /briefs/{id}/questions`:** controller → `Brief.findById` → 400 if `needs` is empty. If questions were already saved, they're returned unchanged. Otherwise `question_service` checks the needs: missing budget, deadline, users, core features or integrations each produce a question, and `success_metrics` is always asked. The list is saved to the `questions` JSONB column and returned.
- **`POST /briefs/{id}/answers`** body `{"answers": [{"question_id": "budget", "answer": "$20k"}]}`:
  FastAPI validates the body first (wrong shape → 422, like a Zod middleware). The controller checks every `question_id` exists (400 if not), copies each answer onto its question, and saves the list back.
  **Gotcha:** SQLAlchemy only notices a JSONB change when you assign a *new* value to the column. Editing items inside it isn't detected. This is similar to Mongoose's `markModified()`.
- **`POST /briefs/{id}/plan`:** controller:
  1. Loads the needs (400 if missing) and the questions/answers. Unanswered questions become assumptions.
  2. `search_past_projects(...)` gets the top-3 similar projects. It returns `[]` until Step 4 adds Pinecone.
  3. **AI call #1 — research (function calling):** Gemini gets the context and our 3 Python functions as tools. It calls `pick_stack` once and `estimate_effort` for each feature. The SDK runs our real functions and feeds the results back, and the `[agent tool] ...` lines show up in the uvicorn console. Gemini then writes plain-text notes.
  4. **AI call #2 — writing:** Gemini turns the notes into `ScopeDraft` JSON (`response_schema`).
  5. `recalculate_hours()`: each feature's total = frontend + backend + AI/integration, and the high-level total = sum of the features. The AI's arithmetic is never trusted.
  6. Adds `brief_id` and the past-project names, saves to the `scope` column, and returns `ProjectScope`.
  The prompt rules forbid sprint plans and coding tasks, send nice-to-haves to out-of-scope, and allow no invented features. Timeline = total hours ÷ 60 hrs/week (2 developers), given as a range.
  Shape returned:
  ```json
  {"brief_id": "...", "similar_past_projects": [],
   "high_level": {"summary_needs": [...], "deliverables": [...], "core_stack": [...],
                  "total_effort_hrs": 0, "estimated_timeline": "x-y weeks"},
   "detailed": {"goals_and_users": [...], "constraints": [...],
                "features_in_scope": [{"feature_name": "...", "description": "...", "frontend_hrs": 0,
                                       "backend_hrs": 0, "ai_or_integration_hrs": 0, "total_hrs": 0}],
                "features_out_of_scope": [...], "tech_stack": [{"layer": "...", "technology": "...", "reason": "..."}],
                "timeline_breakdown": [...], "risks_and_assumptions": [...]}}
  ```

### Free-Tier Quota (important — now Groq, see "Switch to Groq")
Groq's free tier allows **100 requests/day and 8,000 tokens/minute per model** (it was ~20/day on Gemini). One `/plan` uses about
5–8 requests, because every round of tool calls counts as one. `/extract` uses 1. `/health` uses none.
If you get `502 "AI scoping failed"`, check the uvicorn console:
- `429 rate_limit_exceeded` = a per-minute or daily limit was hit. The client already retries 6 times with back-off. For the daily limit, wait for the reset or switch models with `GROQ_MODEL=openai/gpt-oss-20b` (each model has its own quota).

### Run & Verify Command
```bash
cd backend
pytest tests/test_questions.py -v       # no AI calls → fast (10 passed)
pytest tests/test_plan.py -v -s         # real Gemini; -s shows the [agent tool] calls (9 passed)
pytest -v                               # everything (30 tests)

uvicorn app.main:app --reload
# then (Git Bash / curl):
curl -X POST http://127.0.0.1:8000/briefs -F "text=<paste a brief>"
curl -X POST http://127.0.0.1:8000/briefs/<id>/extract
curl http://127.0.0.1:8000/briefs/<id>/questions
curl -X POST http://127.0.0.1:8000/briefs/<id>/answers -H "Content-Type: application/json" \
     -d '{"answers": [{"question_id": "success_metrics", "answer": "100 bookings a week"}]}'
curl -X POST http://127.0.0.1:8000/briefs/<id>/plan
```
Or use http://127.0.0.1:8000/docs. Endpoints are grouped as health / briefs / questions / scope.

---

## Step 4 — Pinecone RAG: Past Projects Ground the Estimates

### Exact File Reading Order
1. Past projects — since Step 8 they live **only in Pinecone** (run `python -m scripts.add_past_projects --list` to see them). Each past project has per-feature **logged** hours, `estimated_hrs` vs `logged_hrs`, stack, duration and lessons learned. This is the "memory" the AI searches.
2. `backend/app/config/settings.py` — new `GEMINI_EMBED_MODEL`, `PINECONE_API_KEY`, `PINECONE_INDEX_NAME`.
3. `backend/app/config/gemini_embeddings.py` — the shared Gemini client used for embeddings (see the "circular import" note below).
4. `backend/app/services/rag_service.py` — read top to bottom: `embed_texts` → `get_index` → `load_project_files` → `project_to_text` → `upsert_past_projects` → `list_stored_projects` → `search_similar_projects`.
5. `backend/scripts/add_past_projects.py` — the upload script (≈ `npm run seed`, but you pass the files to add).
6. `backend/app/services/scope_tools.py` — `search_past_projects` now calls Pinecone instead of returning `[]`.
7. `backend/app/services/llm_service.py` — `RESEARCH_INSTRUCTIONS` now tells Gemini to prefer real logged hours over baselines.
8. `backend/tests/test_rag.py`, then `backend/tests/test_plan.py` (now checks `similar_past_projects`).

### How Data Flows (Express/Mongo Parallel)
- **What RAG means here:** Pinecone is like a Mongo collection you search by **meaning** instead of by field values. Each past project is turned into a vector, a list of 768 numbers that captures what the project is about. Similar projects have similar numbers.
- **Adding past projects (`python -m scripts.add_past_projects a.json b.json`):**
  1. Read and check the JSON files you pass in, and build one descriptive paragraph per project.
  2. One Gemini **embedding** request turns all the paragraphs into vectors (`task_type="RETRIEVAL_DOCUMENT"`).
  3. Create the Pinecone index on first run (768 dimensions, cosine similarity, AWS us-east-1 free tier).
  4. **Upsert** each vector with id = file name. Upsert = insert or overwrite, so re-running is safe (like `updateOne(..., { upsert: true })`). The full project is stored as JSON text in metadata.
- **During `POST /briefs/{id}/plan`:**
  1. The controller joins goals + must-have features into a query. `search_past_projects` embeds it (`RETRIEVAL_QUERY`) and asks Pinecone for the 3 closest vectors.
  2. Matches below `MIN_SIMILARITY = 0.65` are dropped. Measured: unrelated projects score about 0.55–0.63 and real matches about 0.67–0.75.
  3. The matches, with real logged hours, go into the prompt. Their names fill `similar_past_projects`.
  4. During research, Gemini can call `search_past_projects` again for one specific feature. In the test it searched "Google Calendar sync" and found MediQ, whose calendar sync took 30 hours against 18 estimated.
  5. If Pinecone or the embedding call fails, the search logs the error and returns `[]`. The plan is still made, just without past-project grounding.
- **Circular import gotcha (and the fix):** `llm_service` imports `scope_tools`, which imports `rag_service`. If `rag_service` imported `llm_service` back, Python would crash on startup, just like a circular `require` in Node can give you an empty `{}`. The fix was to keep shared clients in `config/` (`groq_client.py`, `gemini_embeddings.py`), so services import them from there.
- **Quota note:** embeddings have a separate, much larger free quota than text generation. A search costs 1 embedding request.

### Run & Verify Command
```bash
cd backend
pip install -r requirements.txt               # new package: pinecone
python -m scripts.add_past_projects --list    # the past projects stored in Pinecone
pytest tests/test_rag.py -v                   # 8 passed (Pinecone contents + search)
pytest tests/test_plan.py -v -s               # 9 passed; -s shows "[agent tool] ... -> found: [...]"
pytest -v                                     # everything (38 tests at this step)
```
Then `uvicorn app.main:app --reload`, run a brief through `/extract` → `/plan`, and look at `similar_past_projects`
and the `[agent tool]` lines in the console.

---

## Step 5 — Two Final Documents (`POST /documents`) + Markdown/PDF Export (`GET /documents/{type}`)

### Exact File Reading Order
1. `backend/app/schemas/documents.py` — `InternalSpec` (for devs) and `ClientDocument` (for the client), plus the two **Draft** shapes Gemini actually fills. Same trick as `ScopeDraft`: Gemini writes the *words*, our code fills in the *numbers*. Also `DocumentType` / `ExportFormat` (`Literal` ≈ `z.enum`).
2. `backend/app/services/llm_service.py` — scroll to **STEP 5**: `BANNED_CLIENT_TERMS`, the two instruction prompts, `write_internal_spec`, `write_client_document`, `find_banned_terms`.
3. `backend/app/services/export_service.py` — `internal_spec_sections` / `client_document_sections` → `sections_to_markdown` / `sections_to_pdf` → `build_document_file`.
4. `backend/app/controllers/document_controller.py` — `require_scope` → `create_documents` → `download_document`.
5. `backend/app/routes/document_routes.py` — the two routes; note `Query("md", alias="format")`.
6. `backend/app/main.py` — one new `include_router` line.
7. `backend/app/controllers/scope_controller.py` — re-running `/plan` now clears old documents (they'd be out of date).
8. `backend/tests/conftest.py` (`make_brief` can now pre-fill `scope` / `internal_spec` / `client_document`), then `backend/tests/test_documents.py`.

### How Data Flows (Express/Mongo Parallel)
- **`POST /briefs/{id}/documents`** (like `router.post("/:id/documents", documentController.create)`):
  1. Load the brief (`findById` → 404) and its saved `scope` (400 "call /plan first" if empty).
  2. **Gemini call #1** reads the scope JSON and writes the dev-facing words (title, executive summary, goals, out-of-scope, milestones, risks).
  3. **Gemini call #2** reads the same scope and writes the client version in everyday English. The prompt bans technical words.
  4. **Plain-language check (no AI):** `find_banned_terms` regex-scans the client draft for FastAPI, PostgreSQL, … S3 (whole words only, so "the rest of" doesn't count as "REST"). If any are found, Gemini gets **one** retry with the list of words to remove. If they're still there, the endpoint returns 502 rather than send jargon to a client.
  5. **Numbers come from the scope, not the AI:** feature table + hours, stack, total hours and timeline are copied from `brief.scope` (`InternalSpec(**draft.model_dump(), features_in_scope=...)` ≈ `{ ...draft, featuresInScope }`). Both documents share one title. So the client and the dev team always see the same 150 hours.
  6. Save both into `internal_spec` + `client_document` (≈ `brief.save()`), return `{ internal_spec, client_document }`.
- **`GET /briefs/{id}/documents/{type}?format=md|pdf`** (like `res.attachment(name).send(buffer)`):
  1. `type` must be `internal`/`client` and `format` `md`/`pdf`. Anything else gets an automatic **422** from FastAPI before our code runs.
  2. If documents weren't generated yet → 404.
  3. The export service turns the document into a list of **sections** (heading + text / bullets / table). One function writes those as Markdown, another draws them into a PDF with `fpdf2` (≈ `pdfkit`). Both formats come from the same sections, so they always match.
  4. PDF gotcha: the built-in PDF font only knows basic Western characters, so `make_pdf_safe` swaps `— ’ “ →` for `- ' " ->` before drawing.
  5. The `Content-Disposition: attachment` header makes the browser download the file (`scopeai-client-1a2b3c4d.pdf`).
- **Quota:** one `/documents` call = 2 Gemini requests (3 if the jargon retry kicks in). Export uses none.

### Run & Verify Command
```bash
cd backend
pytest tests/test_documents.py -v -k "export or banned or pdf_safe"   # no AI → 8 passed
pytest tests/test_documents.py -v -s          # 17 passed (2 AI requests)
# Out of quota on your .env model? Use another model for one run (Git Bash):
GROQ_MODEL=openai/gpt-oss-20b pytest tests/test_documents.py -v
pytest -v                                     # everything (55 tests)
```
Then `uvicorn app.main:app --reload`, take a brief through `/extract` → `/plan` → `/documents`, and open these in the browser:
`http://127.0.0.1:8000/briefs/<id>/documents/client?format=pdf` and `.../documents/internal?format=md`.

---

## Switch to Groq — Text Generation on Groq, Embeddings Stay on Gemini

Why: Gemini's free tier gave only ~20 text requests a day. Groq gives 100 per model per day, and it's fast.
Groq has **no embedding models**, so Pinecone RAG keeps using Gemini's `gemini-embedding-001` (768 numbers per text).

### Exact File Reading Order
1. `backend/app/config/settings.py` — `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_JUDGE_MODEL`, `GEMINI_EMBED_MODEL`.
2. `backend/app/config/groq_client.py` — `get_client()` returns `Groq(max_retries=6, timeout=120)`, so 429s are retried for us.
3. `backend/app/config/gemini_embeddings.py` — Gemini client for embeddings only.
4. `backend/app/services/llm_service.py` — read `strict_schema()` and `generate_json()` first. Every structured call goes
   through `generate_json`. Then `run_scope_research()`: the **manual tool loop**.
5. `backend/app/services/scope_tools.py` — `TOOL_DEFINITIONS` (JSON-schema tool descriptions) and `run_tool()` (the dispatcher).

### How Data Flows (Express/Mongo Parallel)
- **Structured output:** Groq uses the OpenAI-style API. We pass `response_format={"type": "json_schema", "json_schema": {..., "strict": True}}`.
  Strict mode needs every field listed in `required` and `additionalProperties: false`. `strict_schema()` converts the
  Pydantic schema (≈ `zodToJsonSchema`) into that form, then the reply is validated with `model_validate_json` (≈ `Zod.parse`).
- **Tool calling (manual loop):** Gemini's SDK ran our Python tools automatically. With Groq we write the loop ourselves,
  which is the same thing you'd write with the OpenAI Node SDK:
  1. Send messages + `tools=TOOL_DEFINITIONS`.
  2. If the reply has `tool_calls`, run each one with `run_tool(name, args)` and append a `{"role": "tool", "tool_call_id": ..., "content": result}` message.
  3. Repeat (at most `MAX_TOOL_ROUNDS = 6`) until the model replies with plain text: the research notes.
  `estimate_effort` takes **all features in one call** (a batch), which saves requests.
- **Token budget gotcha:** Groq counts `prompt + max_completion_tokens` against the 8,000 tokens/minute limit *before*
  answering. So every call sets a small `max_completion_tokens` (1,500–3,500) instead of the default.
- `reasoning_effort="low"` for the gpt-oss models keeps their hidden "thinking" short (fewer tokens, faster).
- **Free-tier fallback (`ask_groq`):** every call tries `GROQ_MODEL` once with retries off. If Groq says the DAILY quota is used up, the call switches to `GROQ_FALLBACK_MODEL` (default `openai/gpt-oss-20b`, which has its own 100/day) and prints `[groq] ... using ... instead`. Per-minute limits are just waited out. Test: `pytest tests/test_llm_fallback.py` (fake client, no quota).

### Run & Verify Command
```bash
cd backend
pip install -r requirements-dev.txt
pytest tests/test_health.py -v                 # {"groq": "ok", "embeddings": "ok"}
pytest tests/test_plan.py -v -s                # watch the [agent tool] lines from the manual loop
```

---

## Step 6 — React + Vite Frontend (4-Step Workflow, High-Level/Detailed Toggle)

### Exact File Reading Order
1. `frontend/package.json` — scripts: `dev`, `build`, `test:e2e` (Playwright, mocked API), `test:live` (real backend).
2. `frontend/.env.example` — `VITE_API_URL` (≈ `process.env` for the browser; only `VITE_*` vars are exposed).
3. `frontend/src/api.js` — one `request()` helper wraps `fetch`, turning FastAPI errors (`{"detail": ...}`, including 422 lists) into readable messages. One function per endpoint.
4. `frontend/src/App.jsx` — all workflow state lives here (step, briefId, needs, questions, scope, documents). `runTask()` shows the busy banner, catches errors, and moves to the next step.
5. `frontend/src/components/Stepper.jsx` → `UploadStep.jsx` → `QuestionsStep.jsx` → `ScopeStep.jsx` → `DocumentsStep.jsx` (+ `BusyBanner.jsx`).
6. `frontend/src/styles.css` — plain CSS, no framework.
7. `frontend/e2e/mock-api.js` + `e2e/workflow.spec.js` (mocked), then `e2e/live.spec.js` (real backend).
8. Backend side: `ALLOWED_ORIGINS` in `settings.py` feeds `CORSMiddleware` in `main.py` (≈ `app.use(cors({ origin }))`).

### How Data Flows
- **Upload:** paste text or pick a PDF → `createBrief` (FormData, ≈ multer on the server) → `extractNeeds` → `getQuestions` → Questions step.
- **Questions:** "What we understood" shows `ClientNeeds`; only non-empty answers are sent to `/answers`, then `/plan` → Scope step.
- **Scope:** a toggle switches between `high_level` (stats + bullets + stack chips) and `detailed` (feature-hours table, out of scope, stack table, milestones, risks).
- **Documents:** `/documents` → tabs for the Client document and the Internal spec. The download buttons are plain links to `GET /briefs/{id}/documents/{type}?format=md|pdf`, so the browser downloads them directly.
- Each AI step shows a sticky banner with a seconds counter (they take 5–30 s), and the page scrolls to the top when the step changes.

### Run & Verify Command
```bash
# terminal 1 (backend)
cd backend && uvicorn app.main:app --reload
# terminal 2 (frontend)
cd frontend
npm install
npx playwright install chromium       # only if you don't have Google Chrome (the config uses channel "chrome")
npm run dev                           # ≈ http://localhost:5173
npm run test:e2e                      # 8 mocked tests, no AI quota used
npm run test:live                     # 1 full real run (≈ 7 Groq requests)
# Live run against another backend/model (Vite 8 allows ONE dev server per project, so stop `npm run dev` first):
# VITE_API_URL=http://127.0.0.1:8001 E2E_PORT=5174 npm run test:live
```

---

## Step 7 — AWS S3, Dockerfile, 10-Brief Eval Suite, README

### Exact File Reading Order
1. `backend/app/services/storage_service.py` — `is_storage_enabled()`, `upload_file()`, `download_file()` (boto3 ≈ `@aws-sdk/client-s3`). S3 is **optional**: with no `AWS_S3_BUCKET` set, uploads are skipped and the app still works.
2. `backend/app/controllers/brief_controller.py` (raw brief → `briefs/{id}/original.pdf` or `brief.txt`) and `document_controller.py` (each export → `exports/{id}/<file>`).
3. `backend/tests/test_storage.py` — uses **moto** (a fake AWS in memory, ≈ `aws-sdk-client-mock`), so no real bucket is needed.
4. `backend/Dockerfile` + `backend/.dockerignore` — the image (≈ a Node Dockerfile). `.env` is excluded, and secrets are passed at run time.
5. `backend/evals/briefs/*.txt` — 10 realistic briefs (yoga studio, plumber, food bank, realtor, language school, HR leave, vet, ticketing, Shopify stock, restaurant feedback).
6. `backend/evals/run_evals.py` + `backend/evals/conftest.py` — one test per brief, graded on 5 checks, results in `evals/results.json`.
7. `README.md` — setup, architecture diagram, deployment (EC2 + Vercel).

### How Data Flows
- **Eval run (per brief):** `POST /briefs` → `/extract` → `GET /questions` → `/plan` → `/documents` through the real app (TestClient ≈ supertest), then 5 checks:
  1. **schema**: every response validates with its Pydantic model.
  2. **sections**: no required section is empty.
  3. **hours_add_up**: each feature's FE+BE+AI = total, and the sum matches the high-level total, the internal spec and the client document.
  4. **no_jargon**: the client document has none of the banned technical words.
  5. **no_invented**: **LLM-as-a-judge.** A second model (`GROQ_JUDGE_MODEL`) compares the features against the brief and lists anything invented.
- At the end, `conftest.py` prints a pass/fail table, writes `evals/results.json` and deletes the brief rows it created.

### Run & Verify Command
```bash
cd backend
pytest tests/test_storage.py -v                     # 5 passed (fake S3)
pytest -v                                           # whole unit suite
EVAL_LIMIT=2 pytest evals/run_evals.py -v -s        # 2 briefs (~16 Groq requests)
pytest evals/run_evals.py -v -s                     # all 10 (~75 requests — most of a day's free quota)

docker build -t scopeai-backend .
docker run --rm -p 8000:8000 --env-file .env scopeai-backend
curl http://127.0.0.1:8000/health
```
Last eval run (2026-12-16): **9/10 passed**. The only failure was a strict judge call on `03-nonprofit-volunteers`. Two real bugs found by the evals were fixed along the way: a Windows console-encoding crash on AI text containing "‑" (`make_console_unicode_safe` in `main.py`), and Neon dropping a DB connection held open during long AI calls (`release_connection` in `config/database.py`).

---

## Step 8 — Pinecone-Only Past Projects, Private Names, UI Redesign, Free-Tier Reliability

### Exact File Reading Order
1. `backend/app/services/rag_service.py` — no more local files: `upsert_past_projects(projects)` and `list_stored_projects()` (reads them back from Pinecone).
2. `backend/scripts/add_past_projects.py` — add or update past projects from any JSON file, or `--list` them. It checks each file (required keys, hours add up) before uploading.
3. `backend/tests/test_rag.py` — reads the projects from Pinecone instead of `data/`.
4. `backend/app/services/llm_service.py` — `SCOPING_RULES` and `INTERNAL_SPEC_INSTRUCTIONS` forbid writing past-project names; `generate_json` now lists every required key and tries up to `MAX_JSON_ATTEMPTS` (3) times.
5. `backend/app/controllers/brief_controller.py` — `ai_failure(...)`: daily quota used up → **429** "try again in a little while"; any other AI error → 502.
6. `backend/tests/test_llm_fallback.py` — fake-Groq tests for the fallback, the JSON retry and `ai_failure`.
7. `frontend/src/main.jsx` → `styles.css` → `App.jsx` → `components/BusyBanner.jsx` → `Stepper.jsx` → `Segmented.jsx` → the 4 step components.

### How Data Flows
- **Past projects:** the `backend/data/` folder is gone. Pinecone is the only copy (like keeping data only in Atlas, with no local JSON fixtures). The full project is still stored in each vector's metadata, so `list_stored_projects` can rebuild it.
- **Private names:** the API still returns `similar_past_projects` (the spec requires it), but the UI no longer shows that section, and the prompts tell the AI to say "a similar past project" instead of a name.
- **Why the JSON retry exists:** when the 120b model's daily quota runs out, calls go to `gpt-oss-20b`. Measured on the client document: 20b closed the JSON early about 2 times in 3. With the key list in the instructions it fails about 1 time in 3, and 3 attempts bring that to roughly 4%.
- **UI:** cream/off-white palette, Instrument Serif headings + Geist body + Geist Mono labels (self-hosted with Fontsource, no Google Fonts call). Motion follows Emil Kowalski's rules: custom ease-out curves, under 300 ms, only transform/opacity, press feedback `scale(0.97)`, hover only on real pointers, reduced-motion support. While the AI works, `BusyBanner` shows a glowing orb, shimmering title, rotating stage text, progress bars and a seconds counter; the step below dims and can't be clicked. Errors scroll into view.

### Run & Verify Command
```bash
cd backend
pytest tests/test_llm_fallback.py tests/test_rag.py -v   # fallback, JSON retry, ai_failure, Pinecone
python -m scripts.add_past_projects --list
cd ../frontend
npm run build
npx playwright test --grep-invert live                     # 8 mocked UI tests (checks past-project names stay hidden)
npm run dev                                                # http://localhost:5173
```

---

## Step 9 — Local Audit, Docker Cleanup, Copy Polish (no deploy)

### Exact File Reading Order
1. `backend/app/routes/health_routes.py` → `backend/app/controllers/health_controller.py` — `/health` (Postgres), `/health?full=true` (+ Groq, Gemini), `/health/live` (no outside calls).
2. `backend/app/controllers/brief_controller.py` — `MAX_PDF_BYTES` (413 over 10 MB) and `MAX_BRIEF_CHARS` (400 over 15,000 characters).
3. `backend/app/services/storage_service.py` — S3 when `AWS_S3_BUCKET` is set, otherwise files go to `LOCAL_STORAGE_DIR` (keys can't escape that folder).
4. `backend/app/config/settings.py` — `ALLOWED_ORIGINS` (old `FRONTEND_ORIGINS` still read), `LOCAL_STORAGE_DIR`.
5. `backend/.env.example`, `backend/Dockerfile`, `backend/.dockerignore`.
6. `frontend/src/components/BulletList.jsx` — the one list component the Scope and Documents steps share.

### How Data Flows
- **Health checks:** Docker calls `/health/live` every 30 s. Calling `/health` that often would send a query to Neon every 30 s, so the free database could never go to sleep and would burn its compute hours (the full check would also hit Groq and Gemini each time).
- **Brief limits:** a brief over ~15,000 characters can't fit Groq's free-tier minute budget, so it's rejected up front with a clear message instead of a confusing AI error later. The upload form also stops PDFs over 10 MB before sending them.
- **Storage fallback:** like multer's diskStorage vs an S3 storage engine. Same `upload_file(key, bytes, type)` call either way.
- **Fixes found in the audit:** `generate_json` no longer tells the AI "every list needs at least one item" (that contradicted "return an empty list" and could make it invent integrations); Markdown table cells with line breaks no longer break the table; `list_stored_projects` fetches page by page; React lists no longer use the item text alone as the key (the AI can repeat a line); starting a new brief clears the old brief's results first.

### Run & Verify Command
```bash
cd backend
pytest -v                                   # AI tests need Groq quota; the rest run offline-ish (DB + Pinecone)
docker build -t scopeai-backend .           # build only, nothing is deployed
cd ../frontend
npm run build
npx playwright test --grep-invert live
```

---

## Step 10 — Live Progress Streaming (SSE) + Edit, Version and Regenerate the Scope

### Exact File Reading Order
1. `backend/app/schemas/progress.py` — `ProgressEvent { stage, message }`: one "here's what I'm doing now" update.
2. `backend/app/controllers/progress.py` — `run_steps()` (JSON routes) and `stream_steps()` (SSE routes). Read its top docstring first: it explains generators and why one generator serves both routes.
3. `backend/app/services/llm_service.py` — `research_steps()` (was `run_scope_research`): the agent loop now `yield`s a progress event per tool call and `return`s the notes; `describe_tool_call()` makes the readable message.
4. `backend/app/models/scope_version.py` — the new `scope_versions` table (one row per saved scope; `ON DELETE CASCADE` with its brief).
5. `backend/app/schemas/scope.py` — `ScopeVersionSummary` at the bottom.
6. `backend/app/controllers/scope_controller.py` — `plan_steps()` (generator), `set_current_scope()`, `save_scope_version()`, `edit_scope()`, `list_scope_versions()`, `restore_scope_version()`.
7. `backend/app/controllers/document_controller.py` — `document_steps()` (generator) with the new 409 check.
8. `backend/app/routes/scope_routes.py` → `backend/app/routes/document_routes.py` — the `/stream` routes, their `*_ready` dependencies, and the edit/version routes.
9. `backend/tests/test_streaming.py` → `backend/tests/test_scope_versions.py` — fake-AI tests (no Groq quota).
10. `frontend/src/api.js` — `readEventStream()` / `streamRequest()` (reading SSE from a POST with fetch), `updateScope`, `listScopeVersions`, `restoreScopeVersion`.
11. `frontend/src/components/BusyBanner.jsx` (live vs timed mode) → `ScopeEditor.jsx` → `ScopeHistory.jsx` → `ScopeStep.jsx` → `DocumentsStep.jsx` (Regenerate) → `App.jsx` (`TASKS`, `showNewScope`, `handleSaveScope`, `handleRestoreVersion`).
12. `frontend/e2e/mock-api.js` (`sseBody`, fake version history) → `frontend/e2e/workflow.spec.js` (new edit / restore / stream-error / regenerate tests).

### How Data Flows (Express/Mongo Parallel)

**1. Live progress (why and when).** `/plan` takes 20–60 s and `/documents` 10–30 s. Before, the UI only *guessed* with timed messages. Now the browser calls `POST /briefs/{id}/plan/stream` and sees what's really happening:
```
event: progress   data: {"stage":"search","message":"Finding similar past projects…"}
event: progress   data: {"stage":"research","message":"Researching the stack and hours…"}
event: progress   data: {"stage":"research","message":"Picking the right stack…"}
event: progress   data: {"stage":"research","message":"Estimating hours for 5 features…"}
event: progress   data: {"stage":"write","message":"Writing the high-level and detailed scope…"}
event: progress   data: {"stage":"save","message":"Checking the hours and saving…"}
event: done       data: { ...the ProjectScope... }
```
- **How:** the controller is a *generator* (`def plan_steps(...)` with `yield`, like a JS `function*`). It yields a `ProgressEvent` before each slow step and the finished scope last. `yield from research_steps(...)` passes the agent's per-tool events up and gets its notes back.
- **One generator, two routes:** `POST /plan` runs it with `run_steps()` (ignores progress, returns JSON, so evals and old tests are unchanged). `POST /plan/stream` runs it with `stream_steps()`, which turns each item into an SSE event. FastAPI's built-in `EventSourceResponse` sends each one immediately, adds keep-alive pings, and sets `Cache-Control: no-cache` / `X-Accel-Buffering: no` so proxies don't hold events back. Express parallel: `res.setHeader("Content-Type","text/event-stream")` then `res.write("event: progress\ndata: ...\n\n")` per step.
- **Errors:** a stream has already sent `200 OK` when it starts, so a failure mid-way becomes an `error` event `{status, detail}` (e.g. 429 quota, 502 AI failure) that the frontend shows like any other error. Mistakes we can spot *before* starting (unknown brief → 404, no needs/scope → 400) are checked in a dependency (`plan_ready` / `documents_ready`, like an Express validation middleware), so they stay real HTTP errors.
- **Frontend:** the browser's `EventSource` only does GET, so `api.js` uses `fetch()` + `response.body.getReader()` and splits the text on blank lines. `BusyBanner` lights up the bar whose `id` matches the event's `stage` and shows the server's message.
- **If the tab closes mid-run:** the stream stops at the next step, so a half-done scope is never saved.

**2. Edit → new version → regenerate (why and when).** The AI's estimate is a first draft; a real team fixes hours, drops a feature or adds one the client mentioned on a call. In Step 3, **Edit scope** opens `ScopeEditor` (features with hours, stack rows, timeline, every list as one-item-per-line text). **Save changes** sends `PUT /briefs/{id}/scope`:
- Pydantic validates the body shape (422 on e.g. text in an hours field); `check_edited_draft` adds business rules (≥ 1 feature, names filled, 0–2000 h, timeline filled → 400).
- `recalculate_hours` redoes every total, so the numbers can't disagree. Past-project names are kept from the old scope (the editor never sees them).
- `set_current_scope` writes `briefs.scope`, adds a `scope_versions` row and clears both documents, all in **one commit**: documents written from the old scope must never be downloadable next to the new one.
- **History:** `scope_versions` is a separate table (one-to-many, like a second Mongoose model with a `briefId` ref). A new table needed no migration: `create_tables()` makes missing tables but can't add columns. Every `/plan` saves an `ai` version; edits save `edit`; **Restore** copies an old version into a *new* `restore` version (like `git revert`, never rewriting history). Briefs scoped before this step get their original saved as v1 on their first edit.
- **Regenerate:** after an edit the Documents step is locked again; **Create documents** writes them from the edited scope. On Step 4, **Regenerate** asks for a fresh draft any time. If the scope is edited in another tab *while* documents are being written, saving stops with **409 Conflict** instead of pairing new documents with the wrong scope.

### Run & Verify Command
```bash
cd backend
pytest tests/test_streaming.py tests/test_scope_versions.py -v   # 16 tests, fake AI, no Groq quota
pytest -v                                                        # everything (AI tests need Groq quota)
uvicorn app.main:app --reload
# In another terminal, watch a real stream (uses Groq quota):
curl -N -X POST http://127.0.0.1:8000/briefs/<brief_id>/plan/stream
cd ../frontend
npm run build
npx playwright test --grep-invert live                           # 12 mocked UI tests
npm run dev                                                      # Generate scope → Edit scope → Save → History → Restore
```

