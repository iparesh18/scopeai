# ScopeAI

ScopeAI turns a rough client brief (call notes, an email or a PDF) into a clear project scope and two
documents: an **internal spec** for the dev team and a **plain-language client document** for approval.

1. **Extract** structured client needs from the brief.
2. **Ask** clarifying questions for anything missing (budget, deadline, users, integrations, success metrics).
3. **Scope** the project: it finds similar past projects (Pinecone RAG) and runs an AI agent with tools
   (`search_past_projects`, `estimate_effort`, `pick_stack`). The output is a **High-Level** and a **Detailed** scope with hours and a timeline.
4. **Document** it: an internal spec plus a jargon-free client document, downloadable as Markdown or PDF.

ScopeAI scopes the work only. It doesn't write sprint plans or coding tasks; execution is left to the developer.

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[React + Vite<br/>Vercel]
    FE -->|fetch, CORS| API[FastAPI<br/>Docker on EC2]
    API --> DB[(Neon Postgres<br/>briefs table, JSONB)]
    API -->|text generation,<br/>structured JSON, tool calls| GROQ[Groq<br/>gpt-oss-120b]
    API -->|embeddings| GEM[Gemini<br/>gemini-embedding-001]
    API -->|vector search| PC[(Pinecone<br/>6 past projects)]
    API -->|raw briefs + exports<br/>optional| S3[(AWS S3)]
    API -->|PDF text| PYPDF[pypdf]
    API -->|PDF export| FPDF[fpdf2]
```

**Request path (MVC):** `main.py` → `routes/` → `controllers/` → `services/` and `models/`. See [FLOW.md](FLOW.md)
for a step-by-step reading guide with MERN comparisons.

| Layer | Tech |
|---|---|
| API | Python 3.12, FastAPI, Pydantic v2, Uvicorn |
| Database | PostgreSQL on Neon (SQLAlchemy + psycopg, JSONB columns) |
| AI text generation | Groq (`groq` SDK): strict JSON-schema outputs plus a manual tool-calling loop |
| Embeddings / RAG | Gemini `gemini-embedding-001` (768-d) + Pinecone |
| Files | pypdf (PDF in), fpdf2 (PDF out), boto3 → S3 (optional) |
| Frontend | React 19 + Vite, Playwright e2e tests |
| Deploy | Docker on AWS EC2 `t3.micro` (backend), Vercel (frontend) |

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | API up + Postgres check (`?full=true` also checks Groq and Gemini embeddings) |
| GET | `/health/live` | Instant liveness check with no outside calls (used by Docker's HEALTHCHECK) |
| POST | `/briefs` | `multipart/form-data` with `text` **or** `file` (PDF) → `{ "brief_id" }` |
| POST | `/briefs/{id}/extract` | AI extraction → `ClientNeeds` |
| GET | `/briefs/{id}/questions` | Discovery checklist → `list[ClarifyingQuestion]` (no AI) |
| POST | `/briefs/{id}/answers` | `{ "answers": [{ "question_id", "answer" }] }` |
| POST | `/briefs/{id}/plan` | RAG + agent → `ProjectScope` (`high_level` + `detailed`) |
| POST | `/briefs/{id}/plan/stream` | Same work as `/plan`, streamed as Server-Sent Events: `progress` `{stage, message}` events, then `done` (the scope) or `error` `{status, detail}` |
| PUT | `/briefs/{id}/scope` | Save an edited `{ high_level, detailed }`: hours recalculated, new version saved, old documents cleared |
| GET | `/briefs/{id}/scope/versions` | Scope history, newest first (`ai` / `edit` / `restore`, hours, timeline) |
| POST | `/briefs/{id}/scope/versions/{n}/restore` | Copy version *n* into a new current version |
| POST | `/briefs/{id}/documents` | → `{ internal_spec, client_document }` |
| POST | `/briefs/{id}/documents/stream` | Same as `/documents`, streamed as Server-Sent Events (the UI uses this one) |
| GET | `/briefs/{id}/documents/{internal\|client}?format=md\|pdf` | File download |

Interactive docs are served at `http://127.0.0.1:8000/docs`.

## Local setup

### Backend
```bash
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt   # runtime deps + pytest, httpx, moto
```

Copy `backend/.env.example` to `backend/.env` and fill it in (never commit `.env`):

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes | Neon connection string (the plain `postgresql://...` URL works; the driver prefix is added for you) |
| `GROQ_API_KEY` | yes | https://console.groq.com |
| `GEMINI_API_KEY` | yes | embeddings only |
| `PINECONE_API_KEY` | yes | |
| `PINECONE_INDEX_NAME` | no | default `scopeai-past-projects` |
| `GROQ_MODEL` | no | default `openai/gpt-oss-120b` |
| `GROQ_JUDGE_MODEL` | no | eval judge, default `openai/gpt-oss-20b` |
| `GROQ_FALLBACK_MODEL` | no | used automatically when `GROQ_MODEL` runs out of its daily free quota, default `openai/gpt-oss-20b` |
| `ALLOWED_ORIGINS` | no | comma-separated CORS origins, default `http://localhost:5173,http://127.0.0.1:5173` (old name `FRONTEND_ORIGINS` still works) |
| `LOCAL_STORAGE_DIR` | no | where files are saved when `AWS_S3_BUCKET` is empty, default `local_storage` |
| `AWS_S3_BUCKET`, `AWS_REGION` | no | turn on S3 uploads (the AWS keys come from the usual boto3 sources or an EC2 IAM role) |

```bash
python -m scripts.add_past_projects --list           # show the past projects stored in Pinecone
python -m scripts.add_past_projects my-project.json  # add or update past projects (Pinecone is the only copy)
uvicorn app.main:app --reload          # http://127.0.0.1:8000
```

### Frontend
```bash
cd frontend
npm install
cp .env.example .env.local             # VITE_API_URL=http://127.0.0.1:8000
npm run dev                            # http://localhost:5173
```

## Tests and evals

```bash
cd backend
pytest -v                               # 92 unit/integration tests (some call Groq)
cd ../frontend
npm run test:e2e                        # 12 Playwright tests against a mocked API (no AI quota)
npm run test:live                       # 1 full real run (backend must be running)
```

**Eval suite** (`backend/evals/`): 10 realistic briefs run end to end (extract → questions → plan → documents) and
graded on 5 checks:

1. **schema**: every response validates against its Pydantic model.
2. **sections**: no required section is empty.
3. **hours_add_up**: feature totals and the grand total match everywhere.
4. **no_jargon**: the client document has none of the banned technical terms (FastAPI, PostgreSQL, SQLAlchemy, Pinecone, Docker, Pydantic, REST, JSONB, Uvicorn, EC2, S3).
5. **no_invented**: an LLM judge (a different model) checks that every feature traces back to the brief.

```bash
cd backend
EVAL_LIMIT=2 pytest evals/run_evals.py -v -s     # first 2 briefs
pytest evals/run_evals.py -v -s                  # all 10 → evals/results.json
```

**Latest eval pass rate: 9/10** (2026-12-16, `backend/evals/results.json`). The one failure is `03-nonprofit-volunteers` on `no_invented`: the judge flagged user logins and the reminder email. The brief asks for volunteer sign-up and reminder emails, so this is most likely the small judge model being over-strict. 9 briefs ran on `gpt-oss-120b`; `08-event-ticketing` was re-run on `gpt-oss-20b` after the daily quota ran out.

> Free-tier note: one brief costs about 7–8 Groq requests. Groq's free tier allows 100 requests/day and ~200K
> tokens/day per model, so a full run can use most of a day's quota.

## Deployment

### Backend: Docker on AWS EC2 (`t3.micro`, Ubuntu)

```bash
# Locally
cd backend
docker build -t scopeai-backend .
docker run --rm -p 8000:8000 --env-file .env scopeai-backend   # secrets are passed at run time, never baked in
```

On EC2:
1. Launch an Ubuntu 24.04 `t3.micro`. In its security group, open port 22 (your IP only) and 80/443 (or 8000 for a quick test).
2. Optional S3: create a bucket and attach an **IAM role** to the instance with `s3:PutObject`/`s3:GetObject` on that bucket.
   Set `AWS_S3_BUCKET` and `AWS_REGION` in the `.env`. boto3 picks up the role's credentials automatically, so no keys are stored.
3. Install Docker and run the image:
   ```bash
   sudo apt update && sudo apt install -y docker.io
   sudo usermod -aG docker ubuntu && newgrp docker
   git clone <your repo> scopeai && cd scopeai/backend
   nano .env                                  # paste the variables above (chmod 600 .env)
   docker build -t scopeai-backend .
   docker run -d --restart unless-stopped --name scopeai -p 8000:8000 --env-file .env scopeai-backend
   curl http://localhost:8000/health
   ```
   A `t3.micro` has 1 GB of RAM. If the build runs out of memory, add a swap file or build the image elsewhere and push it to ECR or Docker Hub.
4. **HTTPS:** a Vercel frontend is served over HTTPS, so browsers block calls to a plain `http://` API (mixed content).
   Put Caddy or nginx + Let's Encrypt in front of port 8000 on a domain (e.g. `api.yourdomain.com`). With Caddy, the whole config is
   `api.yourdomain.com { reverse_proxy localhost:8000 }`.
5. Set `ALLOWED_ORIGINS=https://your-app.vercel.app` in `.env` and restart the container.

### Frontend: Vercel
1. Import the repo in Vercel and set **Root Directory** to `frontend` (framework preset: Vite).
2. Add the env var `VITE_API_URL=https://api.yourdomain.com`, then deploy.

## Project layout

```text
backend/
  app/{config,models,schemas,routes,controllers,services}/   MVC layout
  scripts/                add_past_projects.py  (past projects live only in Pinecone)
  tests/                  pytest unit/integration tests
  evals/                  10 briefs + run_evals.py
  Dockerfile
frontend/
  src/                    React app (api.js, App.jsx, components/)
  e2e/                    Playwright tests
FLOW.md                   step-by-step reading guide
CLAUDE.md                 project blueprint
```
