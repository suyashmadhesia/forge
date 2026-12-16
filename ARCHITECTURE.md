# FORGE Architecture Map

**Status:** Living implementation index  
**Current phase:** M6 observability implemented; M7 research/performance next  
**Runtime code:** Durable execution/recovery, OpenAI adapter, structured logs, OTLP traces, Prometheus metrics, Grafana dashboard  
**Canonical requirements:** `BACKEND_IMPLEMENTATION_PLAN.md`, accepted ADRs, and the source architecture document  
**Low-level design:** `docs/architecture/low-level-design.md` is binding for class/function and concurrency design  
**Update rule:** Change this file in the same commit as any module, contract, state, dependency, process, or implementation-status change.

This is the concise map for contributors and AI agents. It distinguishes **planned** structure from **implemented** behavior so the roadmap is never mistaken for working code.

## 1. System in one paragraph

Forge validates and versions DAG workflows, creates durable executions in PostgreSQL, schedules tasks whose dependencies succeeded, and lets distributed workers claim and execute them. Expiring leases recover abandoned work; fencing tokens reject stale commits. Attempts, checkpoints, events, and outbox records make execution inspectable and recoverable. AI providers and tools are optional adapters, never core scheduler dependencies.

## 2. Current implementation inventory

| Area | Status | Current artifact |
|---|---|---|
| Guardrails | Implemented | `AGENTS.md` |
| Session checkpoint | Implemented | `PROJECT_STATE.md` |
| Architecture map | Implemented | `ARCHITECTURE.md` |
| Backend roadmap | Implemented | `BACKEND_IMPLEMENTATION_PLAN.md` |
| Python package/tooling | Implemented | `pyproject.toml`, `uv.lock`, Ruff, mypy, pytest |
| Docker image/Compose | Implemented for local runtime | `Dockerfile`, `compose.yaml`; separate API/scheduler/worker containers |
| Health API/configuration | Implemented | `apps/api/main.py`, `forge/settings.py` |
| Bounded PostgreSQL connectivity | Implemented | `forge/infrastructure/database/connectivity.py`; asyncpg pool/timeouts |
| CI workflow | Configured; remote run pending | `.github/workflows/ci.yml` |
| Core DAG compiler | Implemented | `forge/core/workflow/`; deterministic validated plans |
| In-memory executor | Implemented | `forge/core/execution/`; bounded async execution and terminal results |
| Workflow registry persistence/API | Implemented | SQLAlchemy/Alembic immutable versions and workspace-scoped routes |
| Durable execution creation/inspection | Implemented | Executions, task executions, events, idempotency, APIs |
| Durable scheduling/result propagation | Implemented | Single-node runner, guarded result commits, reconciliation |
| Distributed worker ownership | Implemented | Worker lifecycle, atomic claims/attempts, leases/fencing |
| Recovery/reliability | Implemented locally | Reaper, retries, heartbeat renewal, task timeouts, cancellation, checkpoints, outbox publication |
| AI runtime | Implemented OpenAI-only slice | `forge/ai/`; LangChain OpenAI adapter, tools, context, usage |
| Observability | Implemented initial stack | JSON logs, OpenTelemetry/OTLP, Prometheus, Grafana, `/metrics` |
| Benchmarks | Planned | M7 / Sprints 17–19 |
| Production hardening | Planned | M8 / Sprints 20–23 |
| Frontend | Deferred | After backend handoff gates |

## 3. Runtime topology

```text
Client / Python SDK
        |
        v
[api container] --------------------+
        |                           |
        v                           |
[PostgreSQL container] <------------+---- [scheduler container]
 definitions/state/attempts/events         scheduling/recovery
        ^
        |
[worker container x N] ---> trusted task handlers
        |                         |             |
        +---- heartbeats/claims   |             +--> external tools
        +---- guarded commits     +-----------------> AI providers

One-shot [migrate container] runs before compatible application rollout.
All Forge containers use the same immutable Forge image with different commands.
```

### Process commands

| Container command | Responsibility |
|---|---|
| `forge-api` | FastAPI management API |
| `forge-scheduler` | Scheduling, reconciliation, deadlines, and recovery loops |
| `forge-worker` | Registration, heartbeat, claims, execution, renewal, commits, drain |
| `forge-migrate` | One-shot Alembic upgrade and migration verification |

The command names are implemented in `pyproject.toml`. The API serves management and health endpoints; the scheduler performs bounded expired-lease recovery; workers register, heartbeat, claim, execute, renew, and drain. Compose runs these as separate containers. PostgreSQL and optional telemetry services are not bundled into the Forge image.

## 4. Dependency direction

```text
apps/api | apps/scheduler | apps/worker
                  |
             application
                  |
                core
                  ^
                  |
 infrastructure / runtime / recovery / ai adapters
```

- Core contains no framework, database, telemetry-vendor, or provider imports.
- Application services coordinate domain objects through ports and explicit transactions.
- Infrastructure implements ports; entrypoints wire concrete dependencies.
- AI depends on runtime/application ports, never the reverse.

## 5. Module map and ownership

Paths below are **targets unless marked implemented here**; do not create empty future directories.

Implemented Sprint 0 contracts:

- `apps.api.main:create_app()` builds the FastAPI health surface; `run()` starts uvicorn.
- `apps.scheduler.main:run()` and `apps.worker.main:run()` configure telemetry, install SIGINT/SIGTERM handlers, own a bounded database pool, and close it on exit. `forge-migrate` runs Alembic migrations.
- `forge.settings.Settings` loads `FORGE_*` environment configuration; `get_settings()` caches process settings.
- `forge.infrastructure.database.connectivity.asyncpg_dsn()` converts the canonical SQLAlchemy URL for asyncpg.
- `PoolSettings` defines bounded min/max connections and acquisition/command timeouts.
- `DatabaseConnectivity.startup()` lazily creates one asyncpg pool per process adapter; `ping()` acquires from that bounded pool; `close()` releases it during shutdown.
- `GET /health/live` returns version/milestone; `GET /health/ready` checks PostgreSQL and returns 200 when ready or 503 for connection failure.

Implemented M1 compiler contracts:

- `TaskDefinition` is an immutable key/handler/dependencies value; `WorkflowDefinition` rejects empty workflows and duplicate keys and exposes a read-only task map.
- `TaskContext.create()` builds an explicit execution input/dependency-output view; `TaskHandler` is an async protocol accepting that context.
- `WorkflowCompiler.compile()` validates all dependencies before returning a plan and never invokes handlers.
- `ExecutionPlan` contains deterministic topological order, read-only dependency/dependent indexes, and sorted initial ready keys.
- `WorkflowValidationError` carries a stable `ErrorCode` for empty/invalid/duplicate/missing/self/cyclic definitions.
- `InMemoryExecutor.execute()` runs a valid plan with a single scheduler loop and bounded `TaskGroup`; only the scheduler mutates readiness/results.
- `TaskResult` records `SUCCEEDED`, `FAILED`, or `BLOCKED`; `ExecutionResult` contains every task in topological order and overall `COMPLETED`/`FAILED` status.
- Successful parent outputs are passed to direct children through `TaskContext`; failed tasks block descendants while independent branches settle.
- `WorkflowService` validates serializable DAG definitions and owns registry use cases; `SqlAlchemyWorkflowRepository` implements workspace-scoped persistence.
- `Database` owns a bounded SQLAlchemy async engine/session factory and explicit transaction context managers.
- `POST /api/v1/workflows`, `POST /api/v1/workflows/{id}/versions`, and `GET /api/v1/workflows/{id}` use the development `X-Workspace-ID` context. This is not production authentication.
- Alembic migration `20261216_0001` creates registry tables and update/delete triggers enforcing immutable published versions/tasks. `forge-migrate` runs migrations before API startup in Compose.
- `ExecutionService` and `SqlAlchemyExecutionRepository` atomically create an execution pinned to an immutable version, all task rows, and `EXECUTION_CREATED` event.
- Root tasks start `READY`; tasks with dependencies start `BLOCKED`. Worker processes claim eligible tasks after registration.
- Execution idempotency is scoped by workspace/key; same workflow version/input returns the existing execution and different content returns `IDEMPOTENCY_CONFLICT`. A transaction-scoped PostgreSQL advisory lock serializes concurrent starts for one key before the existing-row check.
- `POST /api/v1/executions`, `GET /api/v1/executions/{id}`, `/tasks`, and `/events` provide durable creation/inspection. Migration `20261216_0002` enforces state constraints and append-only events.
- `DurableSchedulerRunner` bounds concurrent worker claims; claim and result commit are separate transactions. Lease duration and renewal interval are configurable, with renewal required before expiry.
- `WorkerProcess` registers a stable worker ID, heartbeats independently, stops polling on shutdown, finishes the current bounded polling batch, and marks the worker `DRAINING`. `SchedulerProcess` runs bounded recovery batches.
- `FORGE_WORKER_HANDLER_MODULES` loads comma-separated trusted modules exposing `HANDLERS` mappings of handler names to async callables. Application modules must be included in or mounted into the worker image; an empty registry is valid but cannot execute named handlers.
- `SqlAlchemySchedulerRepository` atomically starts eligible tasks and commits result/event/dependency changes. Completion locks the execution row, unlocks joins only when all parents succeed, blocks failed descendants, and reconciles terminal execution state.
- `reconcile_execution()` is shared by scheduler and recovery transactions. `RETRY_WAIT` remains active, so independent retryable work must settle before an execution becomes terminal.
- Initial execution output is a map of successful leaf-task outputs (C-07).
- `WorkerService` supports register/heartbeat/drain through `/api/v1/workers/*`; worker IDs are stable UUIDs and draining workers cannot claim.
- M3 claim transaction validates active worker, locks one eligible task, assigns owner/expiry, increments attempt/fencing counters, inserts `task_attempts`, records start event, and commits before handler execution.
- Result commit requires matching worker ID, fencing token, `RUNNING`, unexpired lease, and current running attempt. It completes the attempt, clears lease, and performs M2 propagation/reconciliation.
- `renew_lease()` accepts only current owner/token/state with an unexpired lease; the runner renews during long handlers.
- `RecoveryService` locks/re-reads expired tasks, interrupts attempts, schedules bounded `RETRY_WAIT` or exhausts to `FAILED`, and records event/outbox intent atomically.
- `CancellationService` records `CANCELLING` and cancels non-running tasks without deleting history; active handlers are cooperative and not forcibly terminated.
- `CheckpointManager` writes serializable checkpoints only for the exact running attempt, current worker/token ownership, and an unexpired lease. `outbox_events` is durable but has no external publisher yet.
- Task timeouts use `asyncio.timeout` and produce `TIMED_OUT` task/attempt/execution states. Claims include latest checkpoint and stable idempotency key.
- Cancellation immediately finalizes when no attempt runs; otherwise guarded attempt completion or expired-lease recovery reconciles `CANCELLING` to `CANCELLED`. Inactive executions cannot be claimed.
- `SqlAlchemyOutboxRepository.publish_next()` retries failed publication and marks success only after publisher return; `IdempotentConsumer` deduplicates event IDs.
- Workflow-level deadlines and real AWS process-kill/network-partition drills remain later hardening, not current claims.
- `LangChainOpenAIProvider` is the only concrete AI provider, using `langchain-openai`'s async `ChatOpenAI`; `ModelProvider` keeps provider SDKs outside core.
- `AIService` supports text/structured requests, bounded streaming with interruption progress, normalized token usage, and known-cost budgets. `ToolRegistry` enforces schemas/permissions, timeouts, and call budgets; context budgets reject oversized prompts.
- `forge.ai.durable.response_output()` creates serializable AI result envelopes. Successful task commits record per-attempt usage and execution reconciliation records aggregate usage; costs are marked estimated/incomplete when unavailable.
- `examples/ai_research_agent/main.py` demonstrates a real OpenAI task when `OPENAI_API_KEY` is supplied. No real provider call is made by tests.
- `apps/api/telemetry.py` instruments FastAPI, propagates `X-Request-ID`, exposes Prometheus `/metrics`, and records bounded route/method/status labels.
- `forge/infrastructure/telemetry/` contains JSON logging, OpenTelemetry tracing, and bounded runtime metrics. Task spans include execution/task/attempt/worker attributes; Prometheus labels exclude those IDs.
- Compose `observability` profile starts OTLP Collector, Tempo, Prometheus, and Grafana with a provisioned Forge dashboard and Tempo datasource. Local Tempo retains blocks for 24 hours; production retention/backup is not certified.
- Scheduler/worker metrics listen on port 9000 when enabled. Queue age/outbox snapshots, worker capacity, lease renewals, and process-local pool gauges use bounded labels; Prometheus scrapes all three processes.
- Execution events and worker-health APIs support bounded `limit`/`offset` pagination. `docs/operations/m5-m6-gate.md` contains operational runbooks and gate evidence.

| Path | Owns | Must not own |
|---|---|---|
| `apps/api/` | HTTP wiring, dependencies, routes | Scheduling/business rules |
| `apps/scheduler/` | Scheduler/recovery process lifecycle | Handler execution |
| `apps/worker/` | Worker process lifecycle and wiring | Domain transition rules |
| `forge/core/workflow/` | Definitions, DAG, validation, compiler, canonical form | Persistence or HTTP |
| `forge/core/execution/` | Execution models, legal states/transitions | SQLAlchemy sessions |
| `forge/core/task/` | Task models, handler/context protocols | Provider SDKs |
| `forge/application/` | Workflow/execution/scheduler/worker/recovery use cases | Framework route code |
| `forge/infrastructure/database/` | Models, sessions, repositories, constraints | Domain policy |
| `forge/infrastructure/queue/` | PostgreSQL atomic claiming | Workflow business rules |
| `forge/infrastructure/telemetry/` | Logs/traces/metrics adapters | Correctness authority |
| `forge/runtime/` | Executor, worker loop, heartbeat, lease manager | Unguarded result commits |
| `forge/recovery/` | Reaper, retry policy, checkpoints | Exactly-once claims |
| `forge/ai/` | Providers, tools, context, streaming, usage | Core scheduler dependencies |
| `sdk/python/forge_sdk/` | Python developer/client experience | Hidden server-side state |
| `migrations/` | Versioned schema evolution | Manual untracked schema edits |
| `tests/` | Unit/integration/concurrency/failure/benchmark evidence | Timing-only race assertions |
| `examples/` | Simple, parallel, and AI workflows | Alternative runtime semantics |
| `docs/` | Detailed architecture, ADRs, operations | Claims unsupported by evidence |

## 6. Core contracts

### Definition model

- **Workspace:** tenant/authorization boundary.
- **Workflow:** named logical definition within a workspace.
- **WorkflowVersion:** immutable canonical DAG, definition hash, and task configuration.
- **WorkflowTask:** stable key, handler name, dependencies, configuration, timeout, retry policy, optional capabilities.
- Persisted definitions contain handler identifiers and serializable configuration, not live Python callables.

### Runtime model

- **Execution:** one invocation pinned to a workflow version and input.
- **TaskExecution:** logical runtime instance of one workflow task.
- **TaskAttempt:** append-only record of one worker's concrete effort.
- **Worker:** registered process with capabilities and heartbeat.
- **Checkpoint:** explicit serializable recovery boundary, not an interpreter snapshot.
- **ExecutionEvent:** append-only lifecycle/audit record.
- **OutboxEvent:** durable publication intent; consumers deduplicate by event ID.

### M1 handler contract (C-01 accepted)

An async `TaskHandler` receives a `TaskContext` containing execution ID, read-only execution input, and read-only outputs from direct dependencies. It returns a task output. M1 uses in-memory values; durable milestones enforce serialization and size limits. The executor will construct dependency outputs from successful parent results only.

## 7. State machines

### Execution

```text
PENDING -> RUNNING -> COMPLETED | FAILED | TIMED_OUT
                   -> CANCELLING -> CANCELLED | FAILED | TIMED_OUT
```

Terminal: `COMPLETED`, `FAILED`, `CANCELLED`, `TIMED_OUT`.

### Task

```text
BLOCKED -> READY -> QUEUED -> RUNNING -> SUCCEEDED
                           RUNNING -> RETRY_WAIT -> QUEUED
                           RUNNING -> FAILED | TIMED_OUT | CANCELLED
```

Cancellation may move eligible non-running active states to `CANCELLED` under the documented policy. Terminal task states: `SUCCEEDED`, `FAILED`, `CANCELLED`, `TIMED_OUT`.

All transitions go through centralized domain/application logic and guarded database updates. `READY` means dependencies are satisfied; `QUEUED` means available for claim; only due `QUEUED` rows are claimable (recommended C-02).

## 8. Data and transaction map

```text
workspaces -> workflows -> workflow_versions -> workflow_tasks
workflows/workflow_versions -> executions -> task_executions -> task_attempts
                                             |          |
                                             |          +-> checkpoints
                                             +-> execution_events
                                             +-> outbox_events
workers -> task_attempts
```

Core tables: `workspaces`, `workflows`, `workflow_versions`, `workflow_tasks`, `executions`, `task_executions`, `task_attempts`, `workers`, `checkpoints`, `execution_events`, `outbox_events`.

Atomic boundaries:

1. Execution + initial task rows + initial event.
2. Claim + owner/lease + fencing/attempt increments + attempt insert.
3. Result + attempt completion + event/outbox + dependent readiness.
4. Recovery + interrupted attempt + retry/terminal state + event/outbox.
5. Cancellation request + lifecycle event; active work reconciles separately.

Use database time for leases, retry availability, and deadlines. Validate indexes against actual query predicates and plans.

## 9. Worker protocol

1. Register stable worker identity and capabilities.
2. Poll for due `QUEUED` work within configured capacity.
3. Atomically claim with `FOR UPDATE SKIP LOCKED`, lease, fencing token, and attempt row.
4. Start handler only after claim commit.
5. Heartbeat and renew only currently owned valid leases.
6. Commit only with matching worker/token/state/valid lease.
7. On expiry, recovery locks/re-reads, interrupts the attempt, and applies bounded retry policy.
8. Drain stops new claims and handles active work according to the documented shutdown policy.

Stable task idempotency context: `{workspace_id}:{execution_id}:{task_key}`. Fencing protects Forge's database, not external side effects.

## 10. API surface

Base: `/api/v1`.

- Workflows: create/list/get; publish/list versions.
- Executions: start/get/cancel/retry/replay; list tasks/events.
- Workers: register/heartbeat/drain.
- Operations: liveness/readiness/metrics and bounded operational queries.

Conventions: Pydantic v2 schemas, UTC timestamps, stable error codes, cursor pagination, payload limits, workspace authorization, and idempotent execution creation. Same idempotency key + same workflow version/canonical input returns the existing execution; different content returns `409 Conflict`.

Task claiming/result commits are internal protocols initially. Remote-worker APIs and SSE/WebSocket execution streaming require separate ADRs.

## 11. AI and observability boundaries

AI adapters normalize explicit provider capabilities, tools, structured output, streaming, errors, and usage. They enforce provider timeouts, context/tool/cost budgets, output validation, retention, and redaction. Non-AI installations must not require provider SDKs.

Logs/traces correlate workspace, workflow, execution, task, attempt, worker, and trace IDs where applicable. Metrics use bounded labels; never use execution/task/user IDs as Prometheus labels. Telemetry and event publication are not correctness authorities.

## 12. Docker and release artifact

- One multi-stage, non-root Forge image is the release artifact.
- The same image digest runs API, scheduler, workers, and migrations with different commands.
- Compose starts dependencies, runs migrations, then starts the process containers with health checks and graceful shutdown.
- Integration/concurrency/failure tests have containerized commands; production-like tests use separate process containers.
- Configuration and secrets are environment/secret-store inputs, never image layers.
- PostgreSQL durability is external to the Forge image; backup/restore is a release gate.

## 13. Decision register

Accepted baseline decisions are ADR-0001 through ADR-0010 and ADR-0012 in the source architecture. ADR-0011 (outbox) is proposed and must be accepted before external consumers.

Implementation clarifications C-01 through C-10 are listed in `BACKEND_IMPLEMENTATION_PLAN.md` Section 4.2. They are recommendations until ratified. Open research questions RQ-01 through RQ-12 remain open until evidence and an ADR settle them.

When detailed ADR files are created, index them here:

| ADR | Title | Status | File |
|---|---|---|---|
| ADR-0013 | Sprint 0 engineering toolchain | Accepted | `docs/decisions/ADR-0013-sprint0-engineering-toolchain.md` |
| ADR-0014 | AWS production direction and evidence-gated scalability | Accepted direction; targets unvalidated | `docs/decisions/ADR-0014-aws-production-scalability.md` |

## 14. Maintenance checklist

After each implementation change, update as applicable:

- [ ] Current implementation inventory and active milestone.
- [ ] Module map with actual public classes/functions and their responsibilities.
- [ ] State/API/schema/worker contracts and dependency direction.
- [ ] Container commands, health checks, and deployment topology.
- [ ] ADR index and research-decision status.
- [ ] Linked tests and known limitations.

Keep this file concise. Put detailed rationale in ADRs, exhaustive tasks in the implementation plan, and exact signatures in source code/API documentation. Do not duplicate generated API schemas or large code listings here.
