"""The 3 "tools" the AI (Groq) can call while researching a scope (function calling).

How function calling works, in plain words:
  - We describe our Python functions to the AI as JSON (TOOL_DEFINITIONS below):
    name, what it does, and what arguments it takes. Like documenting an API for someone.
  - While thinking, the AI can reply "please call estimate_effort with these arguments"
    instead of answering.
  - OUR code (research_steps in llm_service.py) runs the real Python function with
    run_tool(), sends the result back, and the AI continues with real numbers instead of guessing.
"""

import json

from app.services.rag_service import projects_to_prompt_text, search_similar_projects

# Baseline hours per feature size — the agency's house rules for estimating.
EFFORT_BASELINES = {
    "small": {"frontend_hrs": 6, "backend_hrs": 4},
    "medium": {"frontend_hrs": 14, "backend_hrs": 12},
    "large": {"frontend_hrs": 28, "backend_hrs": 24},
}

# Extra hours when a feature talks to an outside service or uses AI.
INTEGRATION_BASELINES = {
    "none": 0,
    "simple": 8,
    "complex": 20,
}


# ---------------------------------------------------------------------------
# search_past_projects  (tool #1)
# How it works:
#   1. Hands the query to rag_service, which embeds it and searches Pinecone.
#   2. Returns up to 3 similar past projects with their REAL logged hours per
#      feature, estimated vs actual hours, stack, duration and lessons learned.
#   3. Returns [] if nothing similar enough was found (or Pinecone is down).
# ---------------------------------------------------------------------------
def search_past_projects(query: str) -> list[dict]:
    print(f"[agent tool] search_past_projects(query={query!r})")  # Shows up in the uvicorn console
    results = search_similar_projects(query)

    names = []
    for project in results:
        names.append(f"{project['name']} ({project['similarity']})")
    print(f"[agent tool]   -> found: {names}")
    return results


# ---------------------------------------------------------------------------
# estimate_one_feature  (helper used by tool #2)
# How it works:
#   1. Looks up base frontend/backend hours for the feature's size (small/medium/large).
#   2. Adds extra hours if it needs an outside service or AI (none/simple/complex).
#   3. Returns the split plus the total. Unknown words fall back to "medium"/"none".
# ---------------------------------------------------------------------------
def estimate_one_feature(feature_name, size, integration_level):
    size = str(size).lower().strip()
    if size not in EFFORT_BASELINES:
        size = "medium"

    integration_level = str(integration_level).lower().strip()
    if integration_level not in INTEGRATION_BASELINES:
        integration_level = "none"

    frontend_hrs = EFFORT_BASELINES[size]["frontend_hrs"]
    backend_hrs = EFFORT_BASELINES[size]["backend_hrs"]
    integration_hrs = INTEGRATION_BASELINES[integration_level]

    return {
        "feature_name": feature_name,
        "frontend_hrs": frontend_hrs,
        "backend_hrs": backend_hrs,
        "ai_or_integration_hrs": integration_hrs,
        "total_hrs": frontend_hrs + backend_hrs + integration_hrs,
    }


# ---------------------------------------------------------------------------
# estimate_effort  (tool #2)
# How it works:
#   1. Takes the WHOLE list of features at once (one tool call instead of one per
#      feature — fewer round trips, which keeps us inside Groq's token-per-minute limit).
#   2. Runs estimate_one_feature for each and returns the list of estimates.
#   The AI uses these as a starting point and may adjust them using past projects.
# ---------------------------------------------------------------------------
def estimate_effort(features: list[dict]) -> list[dict]:
    estimates = []
    for feature in features:
        print(f"[agent tool] estimate_effort({feature.get('feature_name')!r}, size={feature.get('size')!r}, "
              f"integration={feature.get('integration_level')!r})")
        estimates.append(estimate_one_feature(
            feature.get("feature_name", "Unnamed feature"),
            feature.get("size", "medium"),
            feature.get("integration_level", "none"),
        ))
    return estimates


# ---------------------------------------------------------------------------
# pick_stack  (tool #3)
# How it works:
#   1. Starts with the agency's standard stack (React, FastAPI, Postgres, hosting).
#   2. Adds extra layers only when the project needs them
#      (native mobile, payments, real-time, AI, file uploads).
#   3. Returns each layer with a one-line reason.
# ---------------------------------------------------------------------------
def pick_stack(
    needs_native_mobile_app: bool,
    needs_payments: bool,
    needs_realtime: bool,
    needs_ai: bool,
    needs_file_uploads: bool,
) -> list[dict]:
    print(
        f"[agent tool] pick_stack(mobile={needs_native_mobile_app}, payments={needs_payments}, "
        f"realtime={needs_realtime}, ai={needs_ai}, uploads={needs_file_uploads})"
    )

    stack = []

    if needs_native_mobile_app:
        stack.append({"layer": "Mobile app", "technology": "React Native (Expo)",
                      "reason": "One codebase for iOS and Android, sharing skills with the web team."})
    stack.append({"layer": "Frontend", "technology": "React + Vite",
                  "reason": "Fast, widely supported web UI that works well on phones and desktops."})
    stack.append({"layer": "Backend", "technology": "Python FastAPI",
                  "reason": "Quick to build typed APIs and easy to add AI features later."})
    stack.append({"layer": "Database", "technology": "PostgreSQL (Neon)",
                  "reason": "Reliable relational database with JSON support and managed hosting."})

    if needs_payments:
        stack.append({"layer": "Payments", "technology": "Stripe",
                      "reason": "Secure card payments without storing card details ourselves."})
    if needs_realtime:
        stack.append({"layer": "Real-time", "technology": "WebSockets (FastAPI)",
                      "reason": "Pushes live updates to users without refreshing the page."})
    if needs_ai:
        stack.append({"layer": "AI", "technology": "Google Gemini API",
                      "reason": "Managed AI model for text understanding and generation."})
    if needs_file_uploads:
        stack.append({"layer": "File storage", "technology": "AWS S3",
                      "reason": "Cheap, durable storage for user uploads."})

    stack.append({"layer": "Hosting", "technology": "Vercel (frontend) + AWS EC2 with Docker (backend)",
                  "reason": "Simple deploys for the UI and full control over the API server."})

    return stack


# ===========================================================================
# Tool descriptions for the AI + the dispatcher that runs them
# ===========================================================================

# JSON descriptions of our 3 tools, in the OpenAI/Groq "tools" format.
# The AI reads the descriptions to decide WHEN and HOW to call each tool.
TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_past_projects",
            "description": "Search the agency's past projects for ones similar to the query. Returns up to 3 projects "
                           "with REAL logged hours per feature, estimated vs logged hours, stack, duration and lessons.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Short description of a project or feature, e.g. 'Google Calendar sync'.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "estimate_effort",
            "description": "Get baseline hours for ALL in-scope features in ONE call, using the agency's estimation rules.",
            "parameters": {
                "type": "object",
                "properties": {
                    "features": {
                        "type": "array",
                        "description": "Every feature you plan to put in scope.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "feature_name": {"type": "string"},
                                "size": {
                                    "type": "string",
                                    "enum": ["small", "medium", "large"],
                                    "description": "small = one simple screen or form; medium = a full flow with a few "
                                                   "screens and rules; large = complex flow, several roles or heavy logic.",
                                },
                                "integration_level": {
                                    "type": "string",
                                    "enum": ["none", "simple", "complex"],
                                    "description": "simple = one well-documented outside service (e.g. email); "
                                                   "complex = payments, calendar sync, real-time data, or AI features.",
                                },
                            },
                            "required": ["feature_name", "size", "integration_level"],
                        },
                    },
                },
                "required": ["features"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pick_stack",
            "description": "Get the agency's recommended tech stack for the project, each layer with a reason.",
            "parameters": {
                "type": "object",
                "properties": {
                    "needs_native_mobile_app": {
                        "type": "boolean",
                        "description": "True only if the client explicitly wants an App Store / Play Store app. "
                                       "A mobile-friendly website is false.",
                    },
                    "needs_payments": {"type": "boolean", "description": "True if users pay online inside the product."},
                    "needs_realtime": {"type": "boolean", "description": "True for live updates: chat, live tracking, live dashboards."},
                    "needs_ai": {"type": "boolean", "description": "True if the product itself uses AI / LLM features."},
                    "needs_file_uploads": {"type": "boolean", "description": "True if users upload files, images or documents."},
                },
                "required": ["needs_native_mobile_app", "needs_payments", "needs_realtime", "needs_ai", "needs_file_uploads"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# run_tool  (called by the research loop in llm_service.py)
# How it works:
#   1. Looks at which tool the AI asked for and calls the matching Python function
#      with the AI's arguments (**arguments spreads a dict into named arguments,
#      like calling fn({...args}) with destructuring in JS).
#   2. Past-project results are turned into short text to save tokens;
#      everything else is sent back as JSON text.
#   3. Unknown tools or bad arguments return an error message instead of
#      crashing, so the AI can correct itself and try again.
# ---------------------------------------------------------------------------
def run_tool(name, arguments):
    try:
        if name == "search_past_projects":
            return projects_to_prompt_text(search_past_projects(**arguments))
        if name == "estimate_effort":
            return json.dumps(estimate_effort(**arguments))
        if name == "pick_stack":
            return json.dumps(pick_stack(**arguments))
        return json.dumps({"error": f"Unknown tool: {name}"})
    except Exception as error:
        print(f"[agent tool] {name} failed: {error}")
        return json.dumps({"error": f"{name} failed: {error}"})
