# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Install runtime dependencies first so source edits do not invalidate the cache.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Application code and static frontend assets.
COPY app ./app

# Container defaults: store SQLite data on a mountable volume and run unprivileged.
# Compose overrides LINKTALK_DATABASE_URL to point at PostgreSQL.
ENV PATH="/app/.venv/bin:$PATH" \
    LINKTALK_DATABASE_URL="sqlite+aiosqlite:////app/data/linktalk.db"

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin linktalk \
    && mkdir -p /app/data \
    && chown -R linktalk:linktalk /app

USER linktalk

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3).status == 200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
