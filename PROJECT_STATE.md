# FORGE Project State

**Last updated:** 2026-12-16  
**Current milestone:** M1 — deterministic in-memory DAG compiler/executor  
**Next implementation step:** Bounded async in-memory executor and terminal result propagation  
**Implementation status:** Immutable workflow contracts and deterministic DAG compiler implemented/tested; no executor or durable runtime exists yet  
**Resume point:** Write executor tests for linear, parallel, join, failure, and concurrency-limit behavior

This is the current handoff checkpoint. Read it with `AGENTS.md` and `ARCHITECTURE.md` at the start of every session. It records actual progress, not aspirations. Replace stale status as work completes; do not append a long session diary.

## 1. Completed work

- Extracted and reviewed `FORGE_ARCHITECTURE.pdf` v1.0 and `FORGE_PROJECT_OVERVIEW.pdf` v1.0.
- Created `BACKEND_IMPLEMENTATION_PLAN.md`: backend-first Agile roadmap covering Sprint 0 through Sprint 24 and M1–M8.
- Created `AGENTS.md`: persistent correctness, architecture, security, testing, Docker, and delivery guardrails.
- Created `ARCHITECTURE.md`: concise living map of planned modules, contracts, states, data flow, and implementation status.
- Established one-image/multiple-container Docker delivery: the same Forge image runs API, scheduler, workers, and one-shot migrations; PostgreSQL and telemetry remain separate containers.
- Established this living checkpoint for session continuity.
- Recorded the project owner's learning and interview-showcase goal; each milestone must explain decisions, trade-offs, invariants, and likely interview questions.
- Initialized Git on `main`; no commit has been created.
- Implemented uv/Hatchling packaging, locked dependencies, Ruff, strict mypy, pytest/pytest-asyncio/Hypothesis, and environment configuration.
- Implemented health-only FastAPI entrypoint and explicit scheduler/worker/migration placeholders.
- Built a non-root multi-stage Forge image and separate test image target; added Compose PostgreSQL/API/test services.
- Verified asyncpg and SQLAlchemy async against real PostgreSQL 17 in Docker.
- Added GitHub Actions quality/PostgreSQL/image jobs, Makefile, README, MIT license, ADR-0013, execution semantics, and interview guide.
- Recorded AWS production direction in ADR-0014: initial target of 1,000 new DAGs/second, with millions of active DAGs and 10,000 new DAGs/second as long-term research goals; none is validated.
- Replaced per-check database connections with bounded asyncpg pooling, acquisition/command timeouts, and shutdown cleanup.
- Added binding low-level design principles covering cohesion, explicit dependencies, immutable domain types, centralized transitions, error handling, structured concurrency, resource ownership, and M1 component boundaries.
- Ratified C-01: async handlers receive explicit execution input and direct-dependency outputs through `TaskContext`.
- Implemented immutable task/workflow definitions, stable validation errors, deterministic Kahn compiler, dependency/dependent indexes, and immutable execution plans.

## 2. Current repository contents

| File | Purpose | Status |
|---|---|---|
| `AGENTS.md` | Binding contributor/agent rules | Current |
| `ARCHITECTURE.md` | Living system and module map | Current; planned code clearly marked |
| `BACKEND_IMPLEMENTATION_PLAN.md` | Detailed sprint and milestone plan | Current proposed execution baseline |
| `PROJECT_STATE.md` | Current progress and next-action handoff | Current |

Additional implemented paths: `pyproject.toml`, `uv.lock`, `Dockerfile`, `compose.yaml`, `Makefile`, `.github/workflows/ci.yml`, `apps/`, `forge/settings.py`, `forge/infrastructure/database/`, `forge/core/`, `tests/`, and `docs/`. No executor, workflow schema/migrations, scheduler loops, worker execution, or recovery behavior exists yet.

## 3. Active decisions and constraints

- Backend first; frontend waits for the backend handoff gates.
- Python 3.12+, FastAPI, Pydantic v2, PostgreSQL, Alembic, and asyncio form the baseline.
- SQLAlchemy 2.x async + asyncpg passed the Sprint 0 connectivity spike and are accepted for M2 implementation; structlog remains installed but structured runtime logging is not implemented.
- Build deterministic in-memory DAG behavior before durable distributed execution.
- Execution is at least once; never claim exactly-once arbitrary external side effects.
- PostgreSQL is authoritative and provides initial `FOR UPDATE SKIP LOCKED` task claiming.
- Workflow versions are immutable; executions pin one version.
- Claims and attempts are atomic; result commits require valid ownership, fencing token, state, and lease.
- AI is optional and isolated from core scheduling.
- One non-root Forge OCI image is the release artifact; Compose runs separate process containers.
- AWS is the production deployment direction; ECS/Fargate and Aurora/RDS are initial candidates, not deployed infrastructure.
- The initial production target is 1,000 new DAGs/second. Millions of active DAGs and 10,000 new DAGs/second are long-term research goals. All require representative AWS benchmarks; current code has no demonstrated DAG execution capacity.
- Preserve bounded pools/concurrency, backpressure, idempotent protocols, and horizontal process boundaries. Redis/Kafka/brokers, partitioning, and sharding remain evidence/ADR-gated.
- Redis/brokers, dynamic branching, remote-worker protocols, and untrusted-code sandboxing are not current scope.
- C-01 is accepted and implemented as `TaskContext`; C-02 through C-10 remain recommendations until ratified at their relevant milestones.

## 4. Validation and evidence

Passed locally on 2026-12-16:

- `uv sync --frozen` — installed locked dependencies; host Python 3.13.2.
- `uv run ruff format --check .` and `uv run ruff check .` — passed.
- `uv run mypy` — passed, 29 source files after M1 compiler slice.
- `uv run pytest tests/unit -v` — 13 passed, including Hypothesis-generated DAG dependency-order invariants.
- `docker compose config --quiet` and `docker compose build` — passed; image Python 3.12.16, user `10001:10001`.
- `docker compose --profile test run --rm --build test` — 1 real PostgreSQL integration test passed through pooled asyncpg and SQLAlchemy.
- `docker compose up -d --build postgres api` plus readiness request — returned `{"status":"ready","database":"up"}`; Docker health became `healthy`.

GitHub Actions is configured but has not run remotely. No M1–M8 runtime gate is claimed. Initial setup failures (missing test transport, test-image dependencies/source paths) were corrected and rerun successfully.

## 5. Next actions in order

1. Write failing executor tests for linear order, independent overlap, multi-parent joins, failure blocking, complete terminal results, and configured concurrency.
2. Implement bounded structured-concurrency execution over `ExecutionPlan`, constructing `TaskContext` from successful direct-parent outputs.
3. Add a simple workflow example and document M1's no-durability limitation.
4. Run M1 unit/property/concurrency tests and update architecture, project state, and interview guide with evidence.

## 6. Open blockers and risks

- No immediate implementation blocker.
- Remote CI evidence requires a GitHub remote and workflow run; local equivalents passed.
- API readiness maps connection `OSError` and acquisition/command `TimeoutError` to 503; broader database failure mapping will be expanded with M2.
- AWS capacity targets are unbenchmarked. Pool defaults are safety bounds, not production sizing; M2 must define SQLAlchemy pool policy and total replica/RDS Proxy connection budgets.
- The 25–30 week schedule is an estimate; correctness gates take priority over dates.

## 7. New-session prompt

> Read `AGENTS.md`, `ARCHITECTURE.md`, and `PROJECT_STATE.md`. Check the current milestone in `BACKEND_IMPLEMENTATION_PLAN.md`. Resume from the next unchecked action, treat the guardrails as binding, and before changing code tell me the current milestone, affected invariants, and validation plan. Do not assume planned components are implemented.

## 8. Checkpoint update protocol

Update this file at the end of each work session, before a known context reset, and whenever a sprint/milestone gate changes. Record:

- What is actually complete and which files changed.
- Decisions/ADRs made and constraints affected.
- Exact validation commands and outcomes, including failures.
- Current blockers and known limitations.
- The next concrete action and any uncommitted/incomplete work.

Keep this file short and current. Use Git history for old revisions and detailed ADRs for rationale. Create a separate dated checkpoint only for a major release or milestone when a historical snapshot is specifically useful.
