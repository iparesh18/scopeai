# ScopeAI backend image — like a Node Dockerfile with `npm ci` + `node server.js`.
# Build:  docker build -t scopeai-backend .
# Run:    docker run -p 8000:8000 --env-file .env scopeai-backend
#         (secrets come from --env-file at RUN time; they are never copied into the image)

FROM python:3.12-slim

# Don't write .pyc files, and print logs immediately (no buffering)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first, so Docker can cache this layer (like copying package.json before the code)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only what the API needs at runtime
COPY app ./app
COPY scripts ./scripts

# Run as a non-root user. It owns local_storage/, the fallback folder used when AWS_S3_BUCKET is empty
# (files there disappear when the container is replaced, so use S3 in production).
RUN useradd --create-home scopeai \
    && mkdir -p /app/local_storage \
    && chown scopeai /app/local_storage
USER scopeai

EXPOSE 8000

# /health/live answers without touching the database, so this check doesn't keep Neon awake
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
