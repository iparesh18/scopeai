"""Logic for the health checks — like controllers/healthController.js."""

from app.config.database import check_db_connection
from app.config.gemini_embeddings import check_embeddings_connection
from app.config.groq_client import check_groq_connection
from app.config.settings import GROQ_MODEL


# ---------------------------------------------------------------------------
# get_health  ->  GET /health   (add ?full=true for the AI checks too)
# How it works:
#   1. Runs `SELECT 1` against Postgres (Neon).
#   2. With full=True it also checks the Groq key/model and the Gemini
#      embedding model. Both checks are free, but they're slower and call
#      outside services, so they're opt-in.
#   3. "ok" if every check passed, otherwise "degraded". The server keeps
#      running either way; failed fields show only the error type.
# ---------------------------------------------------------------------------
def get_health(full: bool = False):
    result = {"database": check_db_connection()}
    if full:
        result["groq"] = check_groq_connection()
        result["groq_model"] = GROQ_MODEL
        result["embeddings"] = check_embeddings_connection()

    all_ok = True
    for name in ("database", "groq", "embeddings"):
        if name in result and result[name] != "ok":
            all_ok = False

    status = "ok" if all_ok else "degraded"  # Python's one-line if/else — like all_ok ? "ok" : "degraded"
    return {"status": status, **result}
