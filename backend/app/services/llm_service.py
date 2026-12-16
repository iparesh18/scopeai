"""Every AI text-generation call ScopeAI makes, through Groq — like a services/aiService.js around groq-sdk.

Free tier: ~8,000 tokens per minute and 100 requests per day per model. Groq reserves
prompt tokens + max_completion_tokens per request, so every call keeps both small.
"""

import json
import re  # Python's built-in regex module — like JS's /pattern/ and RegExp

from groq import BadRequestError, RateLimitError  # SDK errors for HTTP 400 and 429 ("too many requests")
from pydantic import ValidationError

from app.config.groq_client import get_client
from app.config.settings import GROQ_FALLBACK_MODEL, GROQ_MODEL
from app.schemas.brief import ClientNeeds
from app.schemas.documents import ClientDocumentDraft, InternalSpecDraft
from app.schemas.progress import ProgressEvent
from app.schemas.question import ClarifyingQuestion
from app.schemas.scope import ProjectScope, ScopeDraft
from app.services.rag_service import projects_to_prompt_text
from app.services.scope_tools import TOOL_DEFINITIONS, run_tool

# ===========================================================================
# Shared helpers
# ===========================================================================


# ---------------------------------------------------------------------------
# strict_schema
# How it works:
#   Groq's "strict" JSON mode guarantees the reply matches our schema, but it
#   has two rules Pydantic doesn't follow by default:
#     - every object must list ALL its fields as required, and
#     - every object must say additionalProperties: false (no extra keys).
#   It also can't follow "$ref" links to nested models.
#   So this function:
#     1. Gets the JSON Schema from the Pydantic class (model_json_schema()).
#     2. Walks through it and replaces each "$ref" with the nested model's schema.
#     3. Marks every object as "all fields required, no extra keys".
#   Optional values like `budget: str | None` stay allowed: they are required
#   to be present, but may be null.
# ---------------------------------------------------------------------------
def strict_schema(schema_class):
    schema = schema_class.model_json_schema()  # Like zodToJsonSchema(schema) in Node
    nested_models = schema.pop("$defs", {})  # .pop removes the key and returns its value
    return make_strict(schema, nested_models)


# ---------------------------------------------------------------------------
# make_strict  (helper for strict_schema — calls itself for nested parts)
# How it works:
#   - A dict with "$ref" is swapped for the nested model it points to.
#   - Any other dict is copied key by key, with each value made strict too.
#   - Objects get "required" = all their properties + additionalProperties false.
#   - Lists are handled item by item; plain values are returned as they are.
# ---------------------------------------------------------------------------
def make_strict(node, nested_models):
    if isinstance(node, list):  # isinstance(x, list) ≈ Array.isArray(x)
        strict_items = []
        for item in node:
            strict_items.append(make_strict(item, nested_models))
        return strict_items

    if not isinstance(node, dict):
        return node

    if "$ref" in node:
        model_name = node["$ref"].split("/")[-1]  # "#/$defs/FeatureEstimate" -> "FeatureEstimate"
        return make_strict(nested_models[model_name], nested_models)

    strict_node = {}
    for key, value in node.items():
        if key == "default":
            continue  # Defaults aren't allowed in strict mode
        strict_node[key] = make_strict(value, nested_models)

    if strict_node.get("type") == "object" and "properties" in strict_node:
        strict_node["required"] = list(strict_node["properties"].keys())
        strict_node["additionalProperties"] = False
    return strict_node


# ---------------------------------------------------------------------------
# reasoning_options
# How it works:
#   gpt-oss models "think" before answering, and thinking costs tokens.
#   For them we ask for low reasoning effort, which keeps calls fast and
#   inside the free-tier token limit. Other models get no extra option.
# ---------------------------------------------------------------------------
def reasoning_options(model):
    if model.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low"}
    return {}


# ---------------------------------------------------------------------------
# is_daily_limit
# How it works: Groq's 429 message says which limit was hit, e.g. "requests per
# day (RPD)" or "tokens per day (TPD)". Per-MINUTE limits clear in seconds, so
# waiting helps; per-DAY limits don't clear until tomorrow, so waiting is useless.
# ---------------------------------------------------------------------------
def is_daily_limit(error):
    return "per day" in str(error)


# ---------------------------------------------------------------------------
# ask_groq  (every Groq chat call goes through here)
# How it works:
#   1. Tries `model` once with NO automatic retries, so a daily-limit error
#      comes back in under a second instead of after ~25 s of pointless retries.
#   2. Out of DAILY quota? Switches to GROQ_FALLBACK_MODEL (it has its own
#      quota) and prints a note in the console, so the app keeps working.
#   3. Any other 429 (a per-minute limit): calls again with the SDK's normal
#      retries, which wait for the limit to clear.
#   4. Adds the reasoning options for whichever model is actually used.
# ---------------------------------------------------------------------------
def ask_groq(model, **options):  # **options collects named arguments into a dict — like ({ model, ...options })
    try:
        quick_client = get_client().with_options(max_retries=0)  # Same client, retries turned off for this call
        return quick_client.chat.completions.create(model=model, **reasoning_options(model), **options)
    except RateLimitError as error:
        if is_daily_limit(error) and GROQ_FALLBACK_MODEL and model != GROQ_FALLBACK_MODEL:
            print(f"[groq] {model} is out of daily quota, using {GROQ_FALLBACK_MODEL} instead")
            model = GROQ_FALLBACK_MODEL
        return get_client().chat.completions.create(model=model, **reasoning_options(model), **options)


# ---------------------------------------------------------------------------
# generate_json  (used for every "fill in this exact shape" call)
# How it works:
#   1. Sends the instructions (system message) and the prompt (user message) to Groq.
#   2. response_format with strict json_schema forces the reply into exactly
#      the shape of schema_class — like asking for Zod-valid JSON and getting
#      a guarantee back.
#   3. Validates the reply with Pydantic and returns a typed object.
#   4. The smaller fallback model sometimes closes the JSON early and skips
#      fields, so we name every required key in the instructions and, if the
#      reply still doesn't fit, try again (up to MAX_JSON_ATTEMPTS in total).
# ---------------------------------------------------------------------------
MAX_JSON_ATTEMPTS = 3


def generate_json(instructions, prompt, schema_class, temperature, max_tokens, model=GROQ_MODEL):
    # model_fields = the schema's field names (like Object.keys(zodSchema.shape))
    key_list = ", ".join(schema_class.model_fields)
    instructions = (
        instructions
        + f"\nReply with ONE JSON object containing ALL of these keys, in this order: {key_list}. "
        + "Do not stop until every key is written.\n"
    )
    json_schema = strict_schema(schema_class)

    for attempt in range(MAX_JSON_ATTEMPTS):
        try:
            response = ask_groq(
                model,
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": schema_class.__name__, "strict": True, "schema": json_schema},
                },
                temperature=temperature,
                max_completion_tokens=max_tokens,
            )
            # model_validate_json parses + validates a JSON string — like Schema.parse(JSON.parse(text))
            return schema_class.model_validate_json(response.choices[0].message.content)
        except (BadRequestError, ValidationError) as error:  # A tuple catches either error type
            is_bad_json = isinstance(error, ValidationError) or "json_validate_failed" in str(error)
            if not is_bad_json or attempt == MAX_JSON_ATTEMPTS - 1:
                raise  # Re-throw the same error (like `throw error` in a catch block)
            print(f"[groq] {schema_class.__name__} reply didn't match the JSON shape, trying again")


# ===========================================================================
# STEP 2 — Extraction
# ===========================================================================

EXTRACT_INSTRUCTIONS = """You are a project scoping analyst at a software agency.
Read the client brief and extract the client's needs into the given JSON schema.

Rules:
- Only use information that is stated or clearly implied in the brief. Never invent features, users, or goals.
- Keep each list item short (one idea per item) and in plain English.
- If the client marks something as optional, "nice to have", "later", or "phase 2", put it in nice_to_have_features.
- If budget or deadline is not mentioned, return null for it. Do not guess.
- If a list has nothing in the brief, return an empty list.
"""


# ---------------------------------------------------------------------------
# extract_client_needs  (used by POST /briefs/{id}/extract)
# How it works:
#   1. Sends the raw brief text to Groq with strict "don't invent anything" rules.
#   2. generate_json forces the reply into the ClientNeeds shape and validates it.
# ---------------------------------------------------------------------------
def extract_client_needs(raw_text):
    return generate_json(
        EXTRACT_INSTRUCTIONS,
        f"CLIENT BRIEF:\n\n{raw_text}",
        ClientNeeds,
        temperature=0.1,  # Low temperature = less creative, more faithful extraction
        max_tokens=1500,
    )


# ===========================================================================
# STEP 3 — Scoping (research with tools, then write the structured scope)
# ===========================================================================

SCOPING_RULES = """Scoping rules (never break these):
- Scope ONLY: the client's needs, what we will build (in scope + out of scope), tech stack, effort in hours, and timeline.
- Do NOT write step-by-step coding tasks, sprint plans, ticket lists, or implementation guides. Execution is the developers' job.
- Every in-scope feature must trace back to the brief or the client's answers. Do not invent features.
  The only exception is supporting work a stated feature cannot work without (e.g. user accounts for bookings);
  if you include it, say in its description which stated feature needs it.
- Must-have features go in scope. Nice-to-have features go OUT of scope (as "later phase") unless the client's answers ask for them.
- Where information is missing, make a reasonable assumption and list it under risks_and_assumptions.
- Timeline: assume a team of 2 developers, about 60 focused hours per week combined. Weeks = total hours / 60, rounded up,
  then give a range (e.g. "4-5 weeks"). If the client's deadline is tighter than that, flag it as a risk.
- Timeline milestones are calendar windows with what is ready for review (e.g. "Weeks 1-2: Booking flow ready for review"),
  not task lists.
- Past projects are private reference data. NEVER write a past project's name in any output field; if you need to refer
  to one, say "a similar past project".
"""

RESEARCH_INSTRUCTIONS = f"""You are a senior solutions architect at a software agency, preparing research for a project scope.

You have tools. Use them, one call each:
1. Call pick_stack once, with flags that match what the client actually needs.
2. Call estimate_effort ONCE with the full list of features you plan to put in scope.
3. The SIMILAR PAST PROJECTS section already has the closest matches. Call search_past_projects only to look up
   one specific feature (e.g. "calendar sync") that those projects don't cover. Usually you won't need it.

How to pick hours for each feature:
- If a similar past project has a comparable feature, base the hours on its REAL logged hours (not the baseline),
  and name that project in your notes.
- Otherwise use the estimate_effort baseline.
- Past projects show estimated vs logged hours. If they ran over, account for that in risky features.

Then write SHORT research notes (plain text, not JSON, under 400 words) covering:
- In-scope features, each with frontend / backend / AI-or-integration hours and where the number came from
  (which past project, or the baseline).
- Out-of-scope items.
- The recommended stack with reasons.
- Total hours and the timeline window.
- Risks and assumptions.

{SCOPING_RULES}"""

WRITE_SCOPE_INSTRUCTIONS = f"""You are a senior solutions architect at a software agency.
Turn the client needs and research notes into the final project scope JSON.

- high_level is the executive summary: short bullets, core stack only, total hours, overall timeline window.
- detailed is the full breakdown: goals and users, constraints, every in-scope feature with hours split by
  frontend / backend / AI-or-integration, explicit out-of-scope items, every stack layer with its reason,
  milestone timeline windows, and risks/assumptions.
- Use the hours from the research notes. high_level.total_effort_hrs must equal the sum of features_in_scope total_hrs.
- Keep every text item short (one sentence).

{SCOPING_RULES}"""

MAX_TOOL_ROUNDS = 6  # Safety limit so a confused model can't loop forever


# ---------------------------------------------------------------------------
# build_needs_context  (helper that turns needs + answers into prompt text)
# How it works:
#   1. Writes the extracted needs as compact JSON.
#   2. Lists questions the client answered, and the ones still unanswered
#      (the AI must turn those into assumptions).
# ---------------------------------------------------------------------------
def build_needs_context(needs: ClientNeeds, questions: list[ClarifyingQuestion]):
    lines = []
    lines.append("CLIENT NEEDS (extracted from the brief):")
    lines.append(json.dumps(needs.model_dump()))  # json.dumps = JSON.stringify

    lines.append("\nCLIENT ANSWERS TO DISCOVERY QUESTIONS:")
    answered = [q for q in questions if q.answer]  # A "list comprehension" — like questions.filter(q => q.answer)
    if answered:
        for q in answered:
            lines.append(f"- Q: {q.question}\n  A: {q.answer}")
    else:
        lines.append("- (none)")

    unanswered = [q for q in questions if not q.answer]
    if unanswered:
        lines.append("\nUNANSWERED QUESTIONS (make an assumption and list it under risks_and_assumptions):")
        for q in unanswered:
            lines.append(f"- {q.question}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# build_project_context  (the research step's prompt)
# How it works:
#   Needs + answers (from build_needs_context) plus the similar past projects
#   with their real logged hours, as short text.
# ---------------------------------------------------------------------------
def build_project_context(needs: ClientNeeds, questions: list[ClarifyingQuestion], past_projects: list[dict]):
    needs_text = build_needs_context(needs, questions)
    return f"{needs_text}\n\nSIMILAR PAST PROJECTS (real logged hours):\n{projects_to_prompt_text(past_projects)}"


# ---------------------------------------------------------------------------
# describe_tool_call  (small helper for the live progress messages)
# How it works: turns a tool the AI just asked for into a short sentence the
# user can read, e.g. estimate_effort with 5 features -> "Estimating hours for 5 features…".
# ---------------------------------------------------------------------------
def describe_tool_call(name, arguments):
    if name == "pick_stack":
        return "Picking the right stack…"
    if name == "estimate_effort":
        feature_count = len(arguments.get("features", []))
        return f"Estimating hours for {feature_count} features…"
    if name == "search_past_projects":
        return "Checking past projects for one specific feature…"
    return f"Running {name}…"


# ---------------------------------------------------------------------------
# research_steps  (call #1 of POST /plan — the "agent" step)
# How it works:
#   1. Sends the project context plus the descriptions of our 3 tools.
#   2. If the AI replies with tool calls, we run each one with run_tool(),
#      add the results to the conversation, and ask again. This is the
#      "agent loop" — you'll see the [agent tool] lines in the console.
#   3. Before running each tool it yields a ProgressEvent ("Picking the right
#      stack…"), so the streaming route can show the user what the agent is doing.
#   4. When the AI replies with plain text instead, those are the research
#      notes, and we `return` them. The caller gets them with
#      `notes = yield from research_steps(...)`, which passes our progress
#      events up the chain AND hands back the returned notes.
#   5. Stops with an error after MAX_TOOL_ROUNDS, so it can never loop forever.
# ---------------------------------------------------------------------------
def research_steps(context_text):
    messages = [
        {"role": "system", "content": RESEARCH_INSTRUCTIONS},
        {"role": "user", "content": context_text},
    ]

    for round_number in range(MAX_TOOL_ROUNDS):  # range(6) = 0..5 — like for (let i = 0; i < 6; i++)
        response = ask_groq(
            GROQ_MODEL,
            messages=messages,
            tools=TOOL_DEFINITIONS,
            tool_choice="auto",  # The AI decides whether to call a tool or answer
            temperature=0.2,
            max_completion_tokens=2000,
        )
        message = response.choices[0].message

        if not message.tool_calls:
            if not message.content:
                raise RuntimeError("The AI returned no research notes")
            return message.content

        # Remember what the AI asked for, so it sees its own request next round
        tool_calls = []
        for call in message.tool_calls:
            tool_calls.append({
                "id": call.id,
                "type": "function",
                "function": {"name": call.function.name, "arguments": call.function.arguments},
            })
        messages.append({"role": "assistant", "content": message.content or "", "tool_calls": tool_calls})

        # Run each requested tool and send back its result
        for call in message.tool_calls:
            try:
                arguments = json.loads(call.function.arguments or "{}")  # The AI sends arguments as a JSON string
            except json.JSONDecodeError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            yield ProgressEvent(stage="research", message=describe_tool_call(call.function.name, arguments))
            result_text = run_tool(call.function.name, arguments)
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,  # Links this result to the request it answers
                "name": call.function.name,
                "content": result_text,
            })

    raise RuntimeError(f"The AI was still calling tools after {MAX_TOOL_ROUNDS} rounds")


# ---------------------------------------------------------------------------
# write_project_scope  (call #2 of POST /plan — the "writer" step)
# How it works:
#   1. Gives the AI the needs + answers and the research notes. The past projects
#      are left out here: the notes already carry their numbers, and a shorter
#      prompt keeps us inside the free-tier token limit.
#   2. generate_json forces the reply into our ScopeDraft (high_level + detailed) shape.
#   (Groq can't combine tools and strict JSON in one call, so they stay separate steps.)
# ---------------------------------------------------------------------------
def write_project_scope(needs_text, research_notes):
    return generate_json(
        WRITE_SCOPE_INSTRUCTIONS,
        f"{needs_text}\n\nRESEARCH NOTES:\n{research_notes}",
        ScopeDraft,
        temperature=0.2,
        max_tokens=3500,
    )


# ===========================================================================
# STEP 5 — Documents (one AI call for the dev team, one for the client)
# ===========================================================================

# Words the client must NEVER see. The eval suite checks for these too.
BANNED_CLIENT_TERMS = [
    "FastAPI", "PostgreSQL", "SQLAlchemy", "Pinecone", "Docker", "Pydantic",
    "REST", "JSONB", "Uvicorn", "EC2", "S3",
]
# "rest" is a normal English word ("the rest of"), so only the all-caps "REST" counts.
CASE_SENSITIVE_TERMS = ["REST"]

INTERNAL_SPEC_INSTRUCTIONS = """You are a senior solutions architect writing the internal project spec for your dev team.
You are given an approved project scope as JSON. Rewrite its words for developers.

Rules:
- Use only what is in the scope. Do not add features, technologies, or hours.
- project_title: a short product-style name for the project, with no technology names.
- executive_summary: 3-5 sentences: what we build, for whom, and the main technical shape (stack, key integrations).
- Copy out-of-scope items, milestone windows and risks from the scope; you may tighten the wording.
- Do NOT write step-by-step coding tasks, sprint plans, ticket lists, or implementation guides. Execution is the developers' job.
- Never name a past project (they are private reference data); say "a similar past project" instead.
"""

CLIENT_DOCUMENT_INSTRUCTIONS = f"""You are an account manager at a software agency writing a project proposal for a NON-TECHNICAL client.
You are given the approved project scope as JSON. Explain it in warm, simple, everyday English.

Rules:
- Zero technical jargon. Never name programming languages, frameworks, databases, servers, or cloud services.
  Never use words like API, backend, frontend, database, server, deploy, framework, endpoint, or schema.
- These exact words are forbidden: {", ".join(BANNED_CLIENT_TERMS)}.
- what_we_will_build: exactly ONE item per feature in detailed.features_in_scope, in the same order, described by
  what people can DO with it (e.g. "Customers can book a walk in a few taps"). Never add extra features, steps or
  messages that the feature's description doesn't mention (for example, no confirmation email if only a
  "ready" notification is in scope).
- Products the client named themselves (like a payment provider or calendar app) may be mentioned by name.
- Use only what is in the scope. Do not promise anything that is not in scope.
- Put nice-to-haves and later-phase items in what_is_not_included.
- Do not mention hours, prices, or the timeline — those are added separately.
"""


# ---------------------------------------------------------------------------
# write_internal_spec  (call #1 of POST /documents)
# How it works:
#   1. Sends the saved ProjectScope (as compact JSON text) with "write for developers" rules.
#   2. generate_json forces the reply into InternalSpecDraft (words only).
#      The controller adds the numbers from the scope afterwards.
# ---------------------------------------------------------------------------
def write_internal_spec(scope: ProjectScope):
    return generate_json(
        INTERNAL_SPEC_INSTRUCTIONS,
        f"APPROVED PROJECT SCOPE:\n{scope.model_dump_json()}",  # model_dump_json ≈ JSON.stringify(obj)
        InternalSpecDraft,
        temperature=0.2,
        max_tokens=2000,
    )


# ---------------------------------------------------------------------------
# write_client_document  (call #2 of POST /documents)
# How it works:
#   1. Sends the same scope JSON with strict "no jargon" rules.
#   2. If a previous attempt used banned words, we list them and ask the AI
#      to rewrite without them (the controller decides when to retry).
#   3. generate_json forces the reply into the ClientDocumentDraft shape.
# ---------------------------------------------------------------------------
def write_client_document(scope: ProjectScope, words_to_avoid=None):
    prompt = f"APPROVED PROJECT SCOPE:\n{scope.model_dump_json()}"
    if words_to_avoid:
        prompt = prompt + (
            "\n\nYour previous draft used these forbidden technical words: "
            + ", ".join(words_to_avoid)
            + ". Rewrite everything in everyday words without them."
        )

    return generate_json(
        CLIENT_DOCUMENT_INSTRUCTIONS,
        prompt,
        ClientDocumentDraft,
        temperature=0.3,  # A little warmer = friendlier writing
        max_tokens=2000,
    )


# ---------------------------------------------------------------------------
# find_banned_terms  (plain-language check — no AI, just text matching)
# How it works:
#   1. For each banned word, searches the text as a WHOLE word (\b = word edge),
#      so "S3" matches but "S35" doesn't.
#   2. Ignores upper/lower case, except for words in CASE_SENSITIVE_TERMS.
#   3. Returns the list of banned words it found (empty list = clean).
# ---------------------------------------------------------------------------
def find_banned_terms(text):
    found = []
    for term in BANNED_CLIENT_TERMS:
        pattern = r"\b" + re.escape(term) + r"\b"  # r"..." = raw string, so backslashes stay as-is
        if term in CASE_SENSITIVE_TERMS:
            match = re.search(pattern, text)
        else:
            match = re.search(pattern, text, re.IGNORECASE)  # Like /pattern/i in JS
        if match:
            found.append(term)
    return found
