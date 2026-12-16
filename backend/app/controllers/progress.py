"""Runs a "steps" generator either all at once (JSON routes) or live, as Server-Sent Events (stream routes).

Why: /plan takes 20-60 seconds and /documents 10-30. With a plain JSON request
the browser sees nothing until the very end, so the UI can only guess what's
happening. The slow controllers are therefore written as *generators*: they
`yield` a ProgressEvent before each step and `yield` the finished result last.
The same generator then powers both versions of the endpoint:
  - POST /briefs/{id}/plan          -> run_steps(): ignore progress, return the result as JSON
  - POST /briefs/{id}/plan/stream   -> stream_steps(): send every update to the browser live

A generator is a function with `yield` in it. Calling it runs nothing yet;
each loop over it runs the code up to the next `yield` and hands back that
value — like a JS function* generator. That pause-and-resume is what lets us
send a progress update *between* two slow AI calls.
"""

from fastapi import HTTPException
from fastapi.sse import ServerSentEvent  # One SSE message: "event: <name>\ndata: <json>\n\n"

from app.schemas.progress import ProgressEvent


# ---------------------------------------------------------------------------
# run_steps  (used by the normal JSON endpoints)
# How it works:
#   1. Loops through the steps generator, which runs every step in order.
#   2. Skips ProgressEvents; nobody is listening to them here.
#   3. Returns the last thing the generator yielded: the finished result.
#   Errors (404, 400, 429, 502...) are raised as normal, so FastAPI sends
#   them with the right status code, exactly like before streaming existed.
# ---------------------------------------------------------------------------
def run_steps(steps):
    result = None
    for item in steps:
        if not isinstance(item, ProgressEvent):
            result = item
    return result


# ---------------------------------------------------------------------------
# stream_steps  (used by the /stream endpoints)
# How it works:
#   1. Loops through the same steps generator.
#   2. Each ProgressEvent goes out as an SSE message named "progress".
#   3. The final result goes out as an SSE message named "done".
#   4. If a step fails, the 200 status line was already sent when the stream
#      started, so we can't switch to a 4xx/5xx any more. Instead we send an
#      "error" message carrying the status and detail we *would* have sent,
#      and the frontend turns it into the same error banner.
#   When does it run? Only while the browser keeps the connection open. If the
#   user closes the tab, the stream stops at the next step, so a half-finished
#   run is never saved. (Anything already saved, e.g. the plan, stays saved.)
# ---------------------------------------------------------------------------
def stream_steps(steps):
    try:
        for item in steps:
            if isinstance(item, ProgressEvent):
                yield ServerSentEvent(event="progress", data=item)
            else:
                yield ServerSentEvent(event="done", data=item)
    except HTTPException as error:
        yield ServerSentEvent(event="error", data={"status": error.status_code, "detail": error.detail})
    except Exception as error:
        print(f"[stream] step failed: {error!r}")  # Full error stays in the server log only
        yield ServerSentEvent(event="error", data={"status": 500, "detail": "Something went wrong on the server"})
