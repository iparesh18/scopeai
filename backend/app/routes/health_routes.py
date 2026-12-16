"""Routes for /health — like routes/healthRoutes.js."""

from fastapi import APIRouter

from app.controllers.health_controller import get_health

# APIRouter = express.Router()
router = APIRouter(tags=["health"])  # tags group endpoints in the /docs page


# ---------------------------------------------------------------------------
# GET /health  and  GET /health?full=true
# How it works: `full` comes from the query string (like req.query.full) and
# decides whether the controller also checks Groq and the Gemini embeddings.
# ---------------------------------------------------------------------------
# A decorator (@...) attaches this function to a route — like router.get("/health", handler)
@router.get("/health")
def health(full: bool = False):
    return get_health(full)


# ---------------------------------------------------------------------------
# GET /health/live
# How it works: answers instantly without touching the database or any AI
# service. Docker's HEALTHCHECK calls this every 30 s; pinging Neon that often
# would keep the free database awake around the clock.
# ---------------------------------------------------------------------------
@router.get("/health/live")
def live():
    return {"status": "ok"}
