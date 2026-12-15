# ADR-0013: Sprint 0 engineering toolchain

- Status: Accepted
- Date: 2026-12-16
- Decision owners: Forge project owner and contributors
- Related decisions: ADR-0001, ADR-0003, ADR-0007

## Context

Sprint 0 needs a reproducible development and validation path before runtime semantics are implemented. The project is also a learning and interview-showcase artifact, so the toolchain should make structure and verification understandable rather than hide them behind unnecessary infrastructure.

## Decision drivers

- Reproducible installs and container builds.
- Python 3.12+ compatibility and async PostgreSQL support.
- Clear static checks and fast feedback.
- Low operational complexity and widely used tooling.
- One Forge image with separate process commands.

## Considered options

1. uv + Hatchling + Ruff + mypy + pytest + Docker Compose + GitHub Actions.
2. pip/setuptools + separate formatting/linting tools + another CI platform.
3. Poetry + pylint/flake8 + a more complex delivery pipeline.

## Decision

Use uv with a committed `uv.lock`, Hatchling packaging, Ruff formatting/linting, strict mypy, pytest/pytest-asyncio/Hypothesis, PostgreSQL 17 containers, Docker Compose, and GitHub Actions. Use a multi-stage Python 3.12 slim image running as UID/GID 10001.

Validate asyncpg directly and SQLAlchemy async against real PostgreSQL in Sprint 0. Keep structlog as an installed proposed dependency; structured logging behavior is implemented with the runtime/observability work, not claimed by this spike.

## Rationale

uv provides deterministic locking and consistent host/container installation. Ruff consolidates formatting and linting. mypy makes public contracts explicit. pytest and Hypothesis match the accepted testing direction. Compose and GitHub Actions are sufficient for the current modular-monolith delivery model and are familiar, inspectable tools for learning and interviews.

## Consequences

### Positive

- One lockfile drives local, CI, and image dependency resolution.
- Every change has repeatable quality and real-database checks.
- The same image can later run API, scheduler, worker, and migration commands.

### Negative / trade-offs

- Docker and GitHub Actions add initial setup concepts before DAG implementation.
- Strict typing requires explicit annotations and adapter boundaries.
- PostgreSQL 17 is the tested baseline; other versions are not yet certified.

### Risks and mitigations

- Host Python may differ from the image: CI and Docker use Python 3.12; local 3.13 is additionally exercised when available.
- Placeholder commands may be mistaken for working services: they exit with explicit not-implemented messages and Compose does not start them.
- Integration tests may silently skip: CI/container commands set the database URL explicitly and run the test file directly.

## Validation

- `uv sync --frozen`
- Ruff format/lint checks.
- Strict mypy.
- Unit tests for current health/configuration behavior.
- Real PostgreSQL queries through asyncpg and SQLAlchemy async.
- Docker image build and container smoke checks.
- GitHub Actions workflow for quality, PostgreSQL, and image jobs.

## Follow-up

- Introduce Alembic configuration and the first schema migration in M2.
- Replace placeholders only when their milestone begins.
- Add structured logging behavior when runtime events exist to log.
