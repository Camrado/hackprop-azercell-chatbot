# HackProp assistant: one image = FastAPI app + built React UI + embedding model + vector index.
# Build context is the repo root (the UI lives in frontend/, the app in app/).
# Stage 1: UI
FROM node:20-slim AS ui
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build            # writes ../app/static  ->  /src/app/static

# Stage 2: runtime
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EMBED_CACHE_DIR=/app/data/models INDEX_DIR=/app/data/index KB_WARMUP=true
WORKDIR /app
COPY app/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./
COPY --from=ui /src/app/static ./static
# model + index baked in: no HuggingFace download at runtime, fast cold start
RUN python scripts/build_index.py
ARG RAILWAY_GIT_COMMIT_SHA=""
RUN printf '{"commit":"%s","built_at":"%s"}\n' "$RAILWAY_GIT_COMMIT_SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > BUILD_INFO.json
# single worker: per-session locks and SQLite live in one process; async gives concurrency
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
