# FORGE Project State

**Last updated:** 2026-12-16  
**Current milestone:** M2 — durable execution and PostgreSQL persistence  
**Next implementation step:** M7 reproducible performance, contention, scaling, and recovery experiments  
**Implementation status:** M1/M2 runtime, M3 ownership, M4 recovery/reliability, M5 OpenAI adapter, and M6 observability implemented and locally validated  
**Resume point:** Build versioned benchmark harness and baseline PostgreSQL/worker measurements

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
- Implemented bounded structured-concurrency executor with single-scheduler state ownership, direct-parent output propagation, failure blocking, independent-branch completion, and complete terminal results.
- Added `examples/simple_workflow/main.py` demonstrating a general DAG with fan-out and join.
- Implemented M2 workflow registry: SQLAlchemy models, bounded sessions/transactions, Alembic migration, canonical SHA-256 definitions, immutable version triggers, workspace-scoped repository, and workflow/version HTTP endpoints.
- Verified concurrent version publication, cross-workspace non-disclosure, database immutability, and real HTTP create/get flows.
- Recorded the final backend deliverable: a complete verified system guide before frontend handoff.
- Implemented durable executions/task executions/append-only events, transactional initial readiness, workspace-scoped idempotent start, and execution/task/event inspection APIs.
- Centralized integration migration/cleanup fixtures to make real-PostgreSQL tests order-independent.
- Implemented durable single-node scheduler with bounded async claims, separate claim/result transactions, execution-row serialization, join propagation, failure blocking, leaf outputs, and terminal reconciliation.
- Verified successful fan-out/join completion and failed-parent blocking with independent-branch success.
- Implemented M3 worker registration/heartbeat/drain, atomic claim + attempt creation, lease assignment/renewal, fencing-token guarded completion, and append-only attempt history.
- Verified concurrent workers produce one current owner/attempt and stale workers cannot commit or renew after reclaim.
- Implemented M4 lease reaper, interrupted attempts, bounded retry/backoff, due reclaim with new fencing tokens, active lease renewal, cooperative cancellation, guarded checkpoints, and transactional outbox records.
- Verified expired-lease retry, retry exhaustion, cancellation of non-running work, and stale checkpoint rejection.
- Completed M4 task timeouts, latest-checkpoint/idempotency context delivery, active-cancellation reconciliation, outbox publication retry, and failure-matrix integration tests.
- Implemented M5 OpenAI-only provider through `langchain-openai`, async text/structured output, timeout/retry configuration, context budgets, tool permissions, token usage normalization, fake provider tests, and real-call example.
- Implemented M6 structured JSON logs, request/execution correlation, OpenTelemetry spans, Prometheus metrics, OTLP collector, Grafana dashboard, and operational observability guide.
- Verified `/metrics`, Prometheus `up{job="forge-api"}=1`, and Grafana health in Docker.
- Reviewed the M1–M6 runtime and fixed confirmed correctness defects: retry-aware execution reconciliation, cancelled expired-lease recovery, concurrent idempotent starts, exact-attempt/unexpired-lease checkpoint guards, and per-request OpenAI output-token limits. Consolidated scheduler/recovery reconciliation in `repositories/reconciliation.py`; no broad cosmetic refactor or file deletion was justified.
- Replaced scheduler/worker placeholders with real process entrypoints: bounded worker polling/execution, independent worker heartbeat, configurable lease renewal, bounded scheduler recovery, SIGINT/SIGTERM handling, graceful worker drain, and explicit trusted-module handler loading. Added separate Compose scheduler/worker services and fixed heartbeat timestamp refresh after SQLAlchemy flush.
- Completed the M5/M6 implementation gaps: provider-neutral/OpenAI streaming with interruption progress, tool call/time budgets, known-cost budgets, durable per-task/execution AI usage events, bounded event/worker inspection, queue/capacity/pool/outbox metrics, Prometheus scrape/alert configuration, local retained Tempo traces, and operational runbooks.

## 2. Current repository contents

| File | Purpose | Status |
|---|---|---|
| `AGENTS.md` | Binding contributor/agent rules | Current |
| `ARCHITECTURE.md` | Living system and module map | Current; planned code clearly marked |
| `BACKEND_IMPLEMENTATION_PLAN.md` | Detailed sprint and milestone plan | Current proposed execution baseline |
| `PROJECT_STATE.md` | Current progress and next-action handoff | Current |

Additional implemented paths: `pyproject.toml`, `uv.lock`, `Dockerfile`, `compose.yaml`, `Makefile`, `.github/workflows/ci.yml`, `apps/`, `forge/settings.py`, `forge/application/`, `forge/infrastructure/`, `forge/core/`, `forge/runtime/`, `forge/recovery/`, `forge/ai/`, `deploy/`, `migrations/`, `examples/`, `tests/`, and `docs/`. M4/M5/M6 implementation slices are locally validated; production/AWS failure drills and production trace retention remain hardening.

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
- C-01 is accepted and implemented as `TaskContext`; C-02/C-03/C-07 are accepted in the M2 durable runner. C-04–C-06 and C-08–C-10 remain for their relevant milestones.

## 4. Validation and evidence

Passed locally on 2026-12-16:

- `uv sync --frozen` — installed locked dependencies; host Python 3.13.2.
- `uv run ruff format --check .` and `uv run ruff check .` — passed.
- `uv run mypy` — passed, 87 source files after the correctness review.
- `uv run pytest tests/unit -q` — 30 passed, including streaming interruption, cost/tool budgets, trusted handler loading, and process polling.
- `docker compose --profile test run --rm --build test` — 25 integration tests passed, including durable AI recovery/usage aggregation, bounded inspection, worker-process execution/drain, and concurrency/recovery suites. Lifecycle testing exposed and fixed heartbeat timestamp refresh; pool instrumentation was corrected to use the actual async pool interface.
- Real Compose migration/API demo — create returned 201/version 1, publish returned 201/version 2, get returned 200/version 2.
- `docker compose config --quiet` and `docker compose build` — passed; image Python 3.12.16, user `10001:10001`.
- `docker compose --profile test run --rm --build test` — 1 real PostgreSQL integration test passed through pooled asyncpg and SQLAlchemy.
- `docker compose up -d --build postgres api` plus readiness request — returned `{"status":"ready","database":"up"}`; Docker health became `healthy`.
- `docker compose up -d --build postgres migrate api scheduler worker` plus readiness request — all processes started and API returned ready. `docker compose stop scheduler worker` logged `scheduler_stopped` and `worker_drained`.
- `docker compose --profile observability up -d --build` — API/scheduler/worker metrics returned queue, pool, and capacity series; Tempo `/ready` returned 200, Grafana health returned database `ok`, and Prometheus reported all three Forge scrape targets `up=1`.

GitHub Actions is configured but has not run remotely. No M1–M8 runtime gate is claimed. Initial setup failures (missing test transport, test-image dependencies/source paths) were corrected and rerun successfully.

## 5. Next actions in order

1. Build a versioned benchmark harness capturing workload, environment, configuration, raw results, and percentiles.
2. Measure PostgreSQL claim contention, worker scaling, queue age, recovery time, and event-loop responsiveness.
3. Do not claim the 1,000 DAG/s target without representative AWS evidence.

## 6. Open blockers and risks

- No immediate implementation blocker. Workers require trusted application modules configured through `FORGE_WORKER_HANDLER_MODULES`; the base image intentionally has no application handlers.
- Remote CI evidence requires a GitHub remote and workflow run; local equivalents passed.
- API readiness maps connection `OSError` and acquisition/command `TimeoutError` to 503; broader database failure mapping will be expanded with M2.
- AWS capacity targets are unbenchmarked. Pool defaults are safety bounds, not production sizing; total replica/RDS Proxy budgets remain open.
- `X-Workspace-ID` is an explicit development-only caller context, not authentication or membership authorization. Public exposure remains blocked until M8 security gates.
- M4 is implemented and locally validated. Workflow-level deadlines, real AWS process-kill/network-partition drills, and production recovery certification remain later hardening.
- Cancellation is cooperative and does not forcibly stop arbitrary external side effects. Outbox publication is implemented in-process; external broker adapters remain future work.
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
