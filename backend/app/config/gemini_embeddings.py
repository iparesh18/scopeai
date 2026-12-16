"""Gemini client used ONLY for embeddings (text -> vectors for Pinecone RAG).

All text generation in ScopeAI goes through Groq (see groq_client.py). Gemini's embedding
model is kept because Groq has none, and embeddings have a separate, much larger free quota.
"""

from google import genai  # Official google-genai SDK — the Python version of npm's @google/genai
from google.genai import types

from app.config.settings import GEMINI_API_KEY, GEMINI_EMBED_MODEL

# Module-level variable that starts empty — we only build the client the first time it's needed.
_client = None


# ---------------------------------------------------------------------------
# get_gemini_client
# How it works:
#   1. The first time it's called, it creates the Gemini client with our API key.
#   2. It turns on automatic retries for "busy / temporary" errors (429/5xx).
#   3. Every later call reuses that same client.
# ---------------------------------------------------------------------------
def get_gemini_client():
    global _client  # `global` lets this function overwrite the module-level _client variable
    if _client is None:
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not set in backend/.env (needed for embeddings)")
        retry_options = types.HttpRetryOptions(
            attempts=5,
            initial_delay=2.0,
            http_status_codes=[429, 500, 502, 503, 504],
        )
        _client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(retry_options=retry_options))
    return _client


# ---------------------------------------------------------------------------
# check_embeddings_connection  (used by GET /health)
# How it works: asks Gemini for the embedding model's details (free, no quota used).
# Returns "ok", or the error type if the key/model is wrong.
# ---------------------------------------------------------------------------
def check_embeddings_connection():
    try:
        get_gemini_client().models.get(model=GEMINI_EMBED_MODEL)
        return "ok"
    except Exception as error:
        print(f"[gemini embeddings] connection check failed: {error}")
        return f"error: {error.__class__.__name__}"
