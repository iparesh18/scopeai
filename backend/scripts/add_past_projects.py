"""Add past projects to Pinecone, or list the ones stored there — Pinecone is the ONLY copy.

Past projects are not kept on the server. Keep your project JSON files wherever you like
(your laptop, a private drive) and upload them from there.

Run from the backend/ folder:
    python -m scripts.add_past_projects path/to/project.json other.json   # add or update (same id overwrites)
    python -m scripts.add_past_projects --list                            # show what's stored in Pinecone
(`python -m` runs a file as a module so `from app...` imports work — like running node from the project root.)

Each JSON file needs: id, name, client_type, summary, features (each with name, frontend_hrs, backend_hrs,
ai_or_integration_hrs), stack, estimated_hrs, logged_hrs, duration_weeks, lessons_learned.
"""

import sys
import time

from app.services.rag_service import (
    list_stored_projects,
    load_project_files,
    search_similar_projects,
    upsert_past_projects,
)

REQUIRED_KEYS = ["id", "name", "client_type", "summary", "features", "stack",
                 "estimated_hrs", "logged_hrs", "duration_weeks", "lessons_learned"]
FEATURE_KEYS = ["name", "frontend_hrs", "backend_hrs", "ai_or_integration_hrs"]


# ---------------------------------------------------------------------------
# show_stored_projects
# How it works: reads every project back from Pinecone and prints one line each.
# ---------------------------------------------------------------------------
def show_stored_projects():
    projects = list_stored_projects()
    print(f"{len(projects)} past projects stored in Pinecone:")
    for project in projects:
        print(f"  {project['id']:32} {project['logged_hrs']:>4} logged hrs  {project['name']}")


# ---------------------------------------------------------------------------
# check_project  (validation before upload)
# How it works: returns a list of problems (missing fields on the project or on
# a feature, or logged_hrs that don't equal the sum of the feature hours).
# Empty list = the project is fine.
# ---------------------------------------------------------------------------
def check_project(project):
    problems = []
    for key in REQUIRED_KEYS:
        if key not in project:
            problems.append(f"missing '{key}'")
    if not problems:
        for number, feature in enumerate(project["features"], start=1):
            for key in FEATURE_KEYS:
                if key not in feature:
                    problems.append(f"feature {number} is missing '{key}'")
    if not problems:
        feature_total = 0
        for feature in project["features"]:
            feature_total += feature["frontend_hrs"] + feature["backend_hrs"] + feature["ai_or_integration_hrs"]
        if feature_total != project["logged_hrs"]:
            problems.append(f"logged_hrs is {project['logged_hrs']} but the features add up to {feature_total}")
    return problems


# ---------------------------------------------------------------------------
# main
# How it works:
#   1. `--list` (or no arguments): print what Pinecone holds, then stop.
#   2. Otherwise read every file path given, and refuse to upload if any file
#      has problems (so bad data never reaches Pinecone).
#   3. Embed + upsert them (same id = overwrite), wait until Pinecone counts
#      them, then run one test search so you can see RAG working.
# ---------------------------------------------------------------------------
def main():
    file_paths = sys.argv[1:]  # sys.argv = process.argv; [1:] skips the script name
    if not file_paths or file_paths == ["--list"]:
        show_stored_projects()
        return

    projects = load_project_files(file_paths)
    for path, project in zip(file_paths, projects):
        problems = check_project(project)
        if problems:
            print(f"Not uploading anything: {path} -> {'; '.join(problems)}")
            sys.exit(1)  # Like process.exit(1)

    uploaded = upsert_past_projects(projects)
    print(f"Upserted {uploaded} projects into Pinecone.")

    print("Waiting for Pinecone to index them...")
    new_ids = set()  # set() = a JS Set
    for project in projects:
        new_ids.add(project["id"])
    for _ in range(10):  # `_` = a loop variable we don't use
        stored_ids = set()
        for project in list_stored_projects():
            stored_ids.add(project["id"])
        if new_ids <= stored_ids:  # <= on sets = "is every new id stored?"
            break
        time.sleep(2)
    show_stored_projects()

    test_query = projects[0]["summary"]
    print("\nTest search with the first project's summary:")
    for match in search_similar_projects(test_query):
        print(f"  {match['similarity']:.2f}  {match['name']}")


# Only run main() when this file is executed directly (not when imported) — like `if (require.main === module)`
if __name__ == "__main__":
    main()
