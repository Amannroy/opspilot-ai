# OpsPilot AI backend: production image.
#   docker build -t opspilot-backend backend/
#   docker run --env-file <prod env> -p 10000:10000 --memory=512m opspilot-backend
#
# - Dependencies come from uv.lock (exact versions), installed in a builder stage.
# - The FastEmbed model is downloaded at BUILD time and loaded offline at runtime.
# - One uvicorn worker: rate limits, the investigation slot and the AI quota guard live in
#   process memory, and a 512 MB host cannot hold two copies of the model.
# - Runs as an unprivileged user. No secrets are baked in: all come from the environment.

FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY data ./data
# Pre-compile the app's own code (dependencies are compiled by uv): the runtime cannot write
# .pyc files, so without this every process start, including each MCP subprocess, recompiles it.
RUN /app/.venv/bin/python -m compileall -q -j 0 app
# Bake the embedding model into the image (no download, no Hugging Face call at runtime).
ENV EMBEDDING_CACHE_DIR=/app/.cache/fastembed
RUN /app/.venv/bin/python -c "from fastembed import TextEmbedding; from app.core.config import Settings; s = Settings(_env_file=None, secret_key='x' * 32); list(TextEmbedding(model_name=s.embedding_model, cache_dir='/app/.cache/fastembed').embed(['warm-up']))"
# Pre-build the runbook vector index (fictional ShopKart runbooks only). At startup, ingest()
# finds every chunk's content hash unchanged and embeds nothing (~1 minute saved at 0.1 CPU).
# The dummy key exists only for this build step; the real one comes from the environment.
RUN SECRET_KEY=build-step-only-not-a-real-secret-000000 QDRANT_PATH=/app/.cache/qdrant \
    /app/.venv/bin/python -c "from app.rag.store import get_knowledge_base; print(get_knowledge_base().ingest())"

FROM python:3.13-slim
# The runtime never installs packages: drop the base image's pip (and its vendored copies of
# urllib3/msgpack/setuptools, which scanners flag) and the bundled ensurepip wheels.
RUN python -m pip uninstall -y pip \
 && rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/bin/pip* \
 && useradd --create-home --uid 10001 opspilot
WORKDIR /app
COPY --from=builder --chown=opspilot:opspilot /app /app
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    EMBEDDING_CACHE_DIR=/app/.cache/fastembed \
    QDRANT_PATH=/app/.cache/qdrant \
    MCP_STARTUP_TIMEOUT_SECONDS=90 \
    MAX_WORKER_THREADS=12 \
    MALLOC_ARENA_MAX=2 \
    OMP_NUM_THREADS=1 \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    RAG_WARMUP_ON_STARTUP=true \
    APP_ENV=production \
    COOKIE_SECURE=true \
    PORT=10000
USER opspilot
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"
# exec: uvicorn becomes PID 1 and receives SIGTERM directly, finishing in-flight requests
# (graceful shutdown). --no-proxy-headers: forwarded IP headers are never trusted (see
# app/core/proxy_trust.py). --limit-concurrency: beyond 40 open connections, answer 503 at once
# instead of buffering more requests in 512 MB. The live check targets this same server's demo endpoints.
# init_db first: creates missing tables / additive upgrades only (idempotent, never drops).
CMD ["sh", "-c", "export CONTROLLED_SERVICE_URL=\"${CONTROLLED_SERVICE_URL:-http://127.0.0.1:$PORT}\"; python -m app.db.init_db && exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --limit-concurrency 40 --no-proxy-headers --timeout-graceful-shutdown 20 --no-server-header"]
