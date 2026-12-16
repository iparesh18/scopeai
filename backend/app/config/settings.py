"""All environment variables in one place — like a config/env.js that reads process.env once."""

import os

from dotenv import load_dotenv  # Same idea as require("dotenv").config()

load_dotenv()  # Reads backend/.env into environment variables

DATABASE_URL = os.getenv("DATABASE_URL")  # Like process.env.DATABASE_URL

# Groq runs open models (gpt-oss, Qwen, Llama) very fast through an OpenAI-style chat API.
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")  # Like process.env.X || "default"
GROQ_JUDGE_MODEL = os.getenv("GROQ_JUDGE_MODEL", "openai/gpt-oss-20b")  # Used only by the eval suite's AI judge
# Used automatically when GROQ_MODEL runs out of its DAILY free quota (each model has its own quota).
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "scopeai-past-projects")

# Gemini is used ONLY for embeddings (turning text into vectors for RAG) — Groq has no embedding models.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")

# Websites allowed to call this API from a browser (CORS) — like the origin list in cors({ origin: [...] }).
# In .env, separate several with commas, e.g. ALLOWED_ORIGINS=http://localhost:5173,https://scopeai.vercel.app
# (The older name FRONTEND_ORIGINS still works, so existing .env files keep working.)
DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
ALLOWED_ORIGINS = []
for origin in os.getenv("ALLOWED_ORIGINS", os.getenv("FRONTEND_ORIGINS", DEFAULT_ORIGINS)).split(","):
    if origin.strip():
        ALLOWED_ORIGINS.append(origin.strip())

# AWS S3 (optional). Leave AWS_S3_BUCKET empty and files are saved to LOCAL_STORAGE_DIR on disk instead.
# boto3 reads AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY from the environment by itself (or the EC2 IAM role).
AWS_S3_BUCKET = os.getenv("AWS_S3_BUCKET")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")
LOCAL_STORAGE_DIR = os.getenv("LOCAL_STORAGE_DIR", "local_storage")  # Relative to where uvicorn is started
