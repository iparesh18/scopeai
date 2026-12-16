"""Groq client setup — like config/groq.js exporting one shared `new Groq({ apiKey })`.

llm_service.py (and the eval judge) import get_client() from here.
"""

from groq import Groq  # Official Groq SDK — the Python version of npm's "groq-sdk"

from app.config.settings import GROQ_API_KEY, GROQ_MODEL

# Module-level variable that starts empty — we only build the client the first time it's needed.
_client = None


# ---------------------------------------------------------------------------
# get_client
# How it works:
#   1. The first time it's called, it creates the Groq client with our API key.
#   2. max_retries=6: if Groq says "too many requests" (429) or is busy (5xx),
#      the SDK waits (using Groq's retry-after hint) and tries again by itself.
#      The free tier allows only ~8,000 tokens per minute, so waits are normal.
#   3. timeout=120: one call may take up to 2 minutes before we give up.
#   4. Every later call reuses that same client (no reconnecting each time).
# ---------------------------------------------------------------------------
def get_client():
    global _client  # `global` lets this function overwrite the module-level _client variable
    if _client is None:
        if not GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set in backend/.env")
        _client = Groq(api_key=GROQ_API_KEY, max_retries=6, timeout=120)
    return _client


# ---------------------------------------------------------------------------
# check_groq_connection  (used by GET /health)
# How it works:
#   1. Asks Groq for the list of models our key can use. This proves the API key
#      works WITHOUT generating text, so it uses no tokens.
#      (We list instead of fetching one model because ids like "openai/gpt-oss-120b"
#      contain a "/", which breaks the single-model URL.)
#   2. Returns "ok" if our GROQ_MODEL is in that list, otherwise says it's missing.
#   3. On failure: full error in the server console, only the error type in the API.
# ---------------------------------------------------------------------------
def check_groq_connection():
    try:
        model_ids = []
        for model in get_client().models.list().data:
            model_ids.append(model.id)
        if GROQ_MODEL not in model_ids:
            return f"error: model {GROQ_MODEL} not available"
        return "ok"
    except Exception as error:
        print(f"[groq] connection check failed: {error}")
        return f"error: {error.__class__.__name__}"
