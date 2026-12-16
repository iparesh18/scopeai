"""App entry point — like server.js / app.js in Express: create the app, add middleware, mount routes.

Run it with:  uvicorn app.main:app --reload   (Python's equivalent of "npm run dev")
"""

import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.database import create_tables
from app.config.settings import ALLOWED_ORIGINS
from app.routes import brief_routes, document_routes, health_routes, question_routes, scope_routes


# ---------------------------------------------------------------------------
# make_console_unicode_safe  (runs once, when this file is imported)
# How it works:
#   1. On Windows, print() can use an old encoding (cp1252) when output goes to
#      a pipe or file. AI text often has characters like "‑" (a non-breaking
#      hyphen) that cp1252 can't write, so a simple debug print() would crash
#      the whole request with a 500.
#   2. We switch stdout/stderr to UTF-8 and replace anything unprintable, so a
#      log line can never break a request. (Node never has this problem.)
# ---------------------------------------------------------------------------
def make_console_unicode_safe():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # Test runners sometimes swap in streams without it
            stream.reconfigure(encoding="utf-8", errors="replace")


make_console_unicode_safe()


# ---------------------------------------------------------------------------
# lifespan  (runs once when the server starts and once when it stops)
# How it works:
#   1. Before `yield`: startup work — make sure the tables exist (briefs, scope_versions).
#   2. After `yield`: shutdown work (nothing needed yet).
#   Like doing setup before app.listen() in Express.
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    yield


# FastAPI equivalent of: const app = express()
app = FastAPI(title="ScopeAI API", lifespan=lifespan)

# FastAPI equivalent of: app.use(cors({ origin: [...] }))
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,  # Vite dev server by default; add the Vercel URL in .env (ALLOWED_ORIGINS)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount routers — like app.use("/", healthRoutes) and app.use("/briefs", briefRoutes)
app.include_router(health_routes.router)
app.include_router(brief_routes.router, prefix="/briefs")  # POST /briefs, POST /briefs/{id}/extract
app.include_router(question_routes.router, prefix="/briefs")  # GET /questions, POST /answers
app.include_router(scope_routes.router, prefix="/briefs")  # POST /plan (+ /stream), PUT /scope, scope versions
app.include_router(document_routes.router, prefix="/briefs")  # POST /documents (+ /stream), GET /documents/{type}
