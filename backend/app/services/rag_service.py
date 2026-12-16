"""RAG (Retrieval-Augmented Generation) with Pinecone: store past projects as vectors and find similar ones.

The idea in plain words:
  - Each past project is turned into a vector (768 numbers that capture its meaning) and stored in Pinecone.
  - For a new brief, we turn its needs into a vector too and ask Pinecone "which stored vectors are closest?".
  - The closest past projects (with their REAL logged hours) are handed to the AI (Groq) so estimates are grounded
    in what actually happened, not guesses. That's the "retrieval" that "augments" the AI's answer.

MERN parallel: Pinecone is like a MongoDB collection you query by *meaning* instead of by field values.
"""

import json

from google.genai import types
from pinecone import Pinecone, ServerlessSpec

from app.config.gemini_embeddings import get_gemini_client
from app.config.settings import GEMINI_EMBED_MODEL, PINECONE_API_KEY, PINECONE_INDEX_NAME

EMBEDDING_DIMENSIONS = 768  # Length of each vector; the Pinecone index is created with this same size

NAMESPACE = "past-projects"  # A namespace is like a sub-collection inside the index
TOP_K = 3  # How many similar projects to return
# Ignore weak matches. Measured with gemini-embedding-001: unrelated projects score ~0.55-0.63,
# real matches ~0.67-0.75 (1.0 = identical meaning). Re-check this if you change the embedding model.
MIN_SIMILARITY = 0.65

# Module-level variables that start empty — Pinecone is connected the first time it's needed.
_pinecone = None
_index = None


# ---------------------------------------------------------------------------
# get_pinecone
# How it works: creates the Pinecone client with our API key the first time,
# then reuses it (like `new Pinecone({ apiKey })` stored in a module variable).
# ---------------------------------------------------------------------------
def get_pinecone():
    global _pinecone  # `global` lets this function overwrite the module-level variable
    if _pinecone is None:
        if not PINECONE_API_KEY:
            raise RuntimeError("PINECONE_API_KEY is not set in backend/.env")
        _pinecone = Pinecone(api_key=PINECONE_API_KEY)
    return _pinecone


# ---------------------------------------------------------------------------
# embed_texts
# How it works:
#   1. Sends a list of texts to Gemini's embedding model in ONE request.
#      (Groq writes all the text in ScopeAI, but has no embedding models,
#      so Gemini is used for this one job.)
#   2. Gemini turns each text into a list of 768 numbers (a "vector") that
#      captures its meaning — texts about similar things get similar numbers.
#   3. task_type tells Gemini how the vector will be used:
#        "RETRIEVAL_DOCUMENT" for things we store (past projects),
#        "RETRIEVAL_QUERY"    for the search question (a new brief).
#   4. Returns one vector per text, in the same order.
# ---------------------------------------------------------------------------
def embed_texts(texts, task_type):
    result = get_gemini_client().models.embed_content(
        model=GEMINI_EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIMENSIONS),
    )
    vectors = []
    for embedding in result.embeddings:
        vectors.append(embedding.values)
    return vectors


# ---------------------------------------------------------------------------
# get_index
# How it works:
#   1. Connects to Pinecone with our API key (only once; reused afterwards).
#   2. If our index doesn't exist yet, creates it with the same vector size
#      as our embeddings (768) and "cosine" similarity. This waits until it's ready.
#   3. Returns the index so we can upload and search vectors.
# ---------------------------------------------------------------------------
def get_index():
    global _index
    if _index is None:
        pc = get_pinecone()

        if not pc.has_index(PINECONE_INDEX_NAME):
            print(f"[rag] creating Pinecone index '{PINECONE_INDEX_NAME}' ...")
            pc.create_index(
                name=PINECONE_INDEX_NAME,
                dimension=EMBEDDING_DIMENSIONS,
                metric="cosine",  # Compare vectors by angle = similarity of meaning
                spec=ServerlessSpec(cloud="aws", region="us-east-1"),  # Pinecone's free-tier region
            )

        _index = pc.Index(PINECONE_INDEX_NAME)
    return _index


# ---------------------------------------------------------------------------
# load_project_files
# How it works:
#   1. Takes a list of JSON file paths (they can be anywhere, e.g. on your laptop —
#      past projects are NOT kept on the server; Pinecone is the only copy).
#   2. Reads each one into a Python dict (like JSON.parse(fs.readFileSync(...))).
#   3. Returns them as a list.
# ---------------------------------------------------------------------------
def load_project_files(file_paths):
    projects = []
    for file_path in file_paths:
        with open(file_path, encoding="utf-8") as file:  # `with` auto-closes the file
            projects.append(json.load(file))
    return projects


# ---------------------------------------------------------------------------
# project_to_text
# How it works:
#   - Builds one paragraph describing a project (type of client, summary,
#     features, stack, lessons). This paragraph is what gets turned into a vector,
#     so it should describe what the project IS, in words.
# ---------------------------------------------------------------------------
def project_to_text(project):
    feature_names = []
    for feature in project["features"]:
        feature_names.append(feature["name"])

    return (
        f"{project['name']}. Client: {project['client_type']}. {project['summary']} "
        f"Features: {', '.join(feature_names)}. "
        f"Stack: {', '.join(project['stack'])}. "
        f"Lessons: {' '.join(project['lessons_learned'])}"
    )


# ---------------------------------------------------------------------------
# upsert_past_projects  (run by scripts/add_past_projects.py — like `npm run seed`)
# How it works:
#   1. Takes a list of past-project dicts (read from files by the script).
#   2. Turns all their descriptions into vectors in one Gemini embedding request.
#   3. Uploads ("upserts") each vector to Pinecone with the project id.
#      Upsert = insert, or overwrite if the id already exists — so re-running is safe.
#   4. Stores the whole project as JSON text in the metadata, so a search can
#      return every detail (Pinecone metadata can't hold nested objects directly).
#   5. Returns how many projects were uploaded.
# ---------------------------------------------------------------------------
def upsert_past_projects(projects):
    texts = []
    for project in projects:
        texts.append(project_to_text(project))
    vectors = embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

    records = []
    # zip() walks two lists side by side — like projects.map((p, i) => [p, vectors[i]])
    for project, vector in zip(projects, vectors):
        records.append({
            "id": project["id"],
            "values": vector,
            "metadata": {
                "name": project["name"],
                "summary": project["summary"],
                "logged_hrs": project["logged_hrs"],
                "project_json": json.dumps(project),
            },
        })

    get_index().upsert(vectors=records, namespace=NAMESPACE, show_progress=False)
    return len(records)


# ---------------------------------------------------------------------------
# list_stored_projects
# How it works:
#   1. Pinecone lists the ids in our namespace in pages of up to 100.
#   2. For each page, fetches those vectors and reads the full project back
#      out of their metadata (Pinecone is the only copy of past projects).
#   3. Returns the projects sorted by id, so the order never changes.
# ---------------------------------------------------------------------------
def list_stored_projects():
    index = get_index()
    projects = []
    for page in index.list(namespace=NAMESPACE):
        ids = []
        for item in page.vectors:
            ids.append(item.id)
        if not ids:
            continue
        fetched = index.fetch(ids=ids, namespace=NAMESPACE)
        for vector in fetched.vectors.values():
            projects.append(json.loads(vector.metadata["project_json"]))
    return sorted(projects, key=lambda project: project["id"])  # lambda = a tiny inline function, like p => p.id


# ---------------------------------------------------------------------------
# format_match  (helper)
# How it works:
#   - Turns one Pinecone match back into a clean dict for the AI: the project's
#     details, each feature's real hours (with a total), and the similarity score.
# ---------------------------------------------------------------------------
def format_match(match):
    project = json.loads(match.metadata["project_json"])  # json.loads = JSON.parse

    features = []
    for feature in project["features"]:
        total = feature["frontend_hrs"] + feature["backend_hrs"] + feature["ai_or_integration_hrs"]
        features.append({**feature, "total_hrs": total})  # {**a, ...} = { ...a, ... } in JS

    return {
        "name": project["name"],
        "similarity": round(match.score, 2),
        "client_type": project["client_type"],
        "summary": project["summary"],
        "features_with_logged_hours": features,
        "stack": project["stack"],
        "estimated_hrs": project["estimated_hrs"],
        "logged_hrs": project["logged_hrs"],
        "duration_weeks": project["duration_weeks"],
        "lessons_learned": project["lessons_learned"],
    }


# ---------------------------------------------------------------------------
# search_similar_projects
# How it works:
#   1. Turns the search text (e.g. the client's goals + features) into a vector.
#   2. Asks Pinecone for the 3 closest stored projects.
#   3. Drops weak matches below MIN_SIMILARITY so unrelated projects don't
#      mislead the estimate.
#   4. Returns the matches as clean dicts (best match first).
#   If Pinecone or the embedding call fails, it logs the error and returns []
#   so scoping still works — just without past-project grounding.
# ---------------------------------------------------------------------------
def search_similar_projects(query):
    try:
        query_vector = embed_texts([query], task_type="RETRIEVAL_QUERY")[0]
        result = get_index().query(
            vector=query_vector,
            top_k=TOP_K,
            namespace=NAMESPACE,
            include_metadata=True,
        )
    except Exception as error:
        print(f"[rag] search failed, continuing without past projects: {error}")
        return []

    matches = []
    for match in result.matches:
        if match.score >= MIN_SIMILARITY:
            matches.append(format_match(match))
    return matches


# ---------------------------------------------------------------------------
# projects_to_prompt_text
# How it works:
#   1. Turns the matched past projects into short, plain lines of text
#      (name, stack, estimated vs logged hours, real hours per feature, lessons).
#   2. Much shorter than pretty-printed JSON, which matters on Groq's
#      ~8,000 tokens-per-minute free tier.
#   3. With no matches, tells the AI to fall back to the baseline estimates.
# ---------------------------------------------------------------------------
def projects_to_prompt_text(projects):
    if not projects:
        return "(none found; use the estimate_effort baselines)"

    lines = []
    # enumerate() gives (position, item) pairs — like projects.forEach((project, i) => ...), here starting at 1
    for number, project in enumerate(projects, start=1):
        lines.append(f"{number}. {project['name']} (similarity {project['similarity']})")
        lines.append(f"   Client: {project['client_type']}. Stack: {', '.join(project['stack'])}.")
        lines.append(
            f"   Estimated {project['estimated_hrs']} hrs, actually logged {project['logged_hrs']} hrs, "
            f"{project['duration_weeks']} weeks."
        )
        lines.append("   Real logged hours per feature (frontend/backend/AI-or-integration = total):")
        for feature in project["features_with_logged_hours"]:
            lines.append(
                f"   - {feature['name']}: {feature['frontend_hrs']}/{feature['backend_hrs']}/"
                f"{feature['ai_or_integration_hrs']} = {feature['total_hrs']}"
            )
        lines.append(f"   Lessons: {' '.join(project['lessons_learned'])}")
    return "\n".join(lines)
