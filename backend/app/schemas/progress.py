"""Progress updates for the slow AI steps (/plan and /documents) — sent to the browser as they happen."""

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# ProgressEvent  (one "here's what I'm doing now" update)
# How it works:
#   - `stage` is a short fixed id the frontend uses to light up its progress
#     bars, e.g. "search", "research", "write", "save".
#   - `message` is the human sentence shown under the headline,
#     e.g. "Estimating hours for 5 features…".
#   - Services and controllers `yield` these while they work (see
#     controllers/progress.py). The streaming routes send each one to the
#     browser straight away; the normal JSON routes simply skip them.
# ---------------------------------------------------------------------------
class ProgressEvent(BaseModel):
    stage: str
    message: str
