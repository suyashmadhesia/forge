# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:0.9.26 AS uv
FROM python:3.12-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

COPY --from=uv /uv /uvx /usr/local/bin/
WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY apps ./apps
COPY forge ./forge
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

FROM builder AS test-builder
COPY tests ./tests
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --gid 10001 forge \
    && useradd --uid 10001 --gid forge --no-create-home forge

COPY --from=builder /opt/venv /opt/venv

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]

CMD ["forge-api"]

FROM runtime AS test
WORKDIR /app
COPY --from=test-builder /opt/venv /opt/venv
COPY --from=test-builder /app/pyproject.toml /app/pyproject.toml
COPY --from=test-builder /app/apps /app/apps
COPY --from=test-builder /app/forge /app/forge
COPY --from=test-builder /app/migrations /app/migrations
COPY --from=test-builder /app/alembic.ini /app/alembic.ini
COPY --from=test-builder /app/tests /app/tests
CMD ["pytest", "-v"]
