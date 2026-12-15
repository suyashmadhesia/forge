# FORGE Backend Implementation Plan

**Status:** Proposed execution baseline  
**Source documents:** `FORGE_ARCHITECTURE.pdf` v1.0 and `FORGE_PROJECT_OVERVIEW.pdf` v1.0, dated 27 November 2026  
**Delivery approach:** Backend-first, Agile, milestone-gated  
**Capacity assumption:** Approximately 30 hours per week  
**Planning horizon:** 25 one-week sprints (approximately 750 hours), with a 20% contingency giving a realistic planning range of **25–30 weeks**. This is an estimate, not a deadline; acceptance gates determine completion.

**Persistent project documents:** Read `AGENTS.md` for binding guardrails, `PROJECT_STATE.md` for the current resume point, and `ARCHITECTURE.md` for the concise living implementation map before each work session. Update them whenever their status, evidence, or contracts change.

**Container delivery:** Build one immutable Forge image and run separate API, scheduler, worker, and one-shot migration containers from it. PostgreSQL and optional telemetry services remain separate containers. Docker Compose provides the initial local and production-like deployment.

**AWS and scale direction:** AWS is the intended production platform. The initial production capacity target is 1,000 new DAG executions/second; millions of active DAG executions and 10,000 new DAG executions/second are long-term research goals. None is a validated capability. ADR-0014 defines the candidate AWS mapping and evidence-gated evolution. At 10 tasks/DAG, the initial target implies at least 10,000 initial task attempts/second before retries. Preserve bounded pools/concurrency, backpressure, idempotent protocols, and horizontal boundaries; introduce brokers, partitioning, or sharding only with representative measurements and an ADR.

---

## 1. Objective and scope

Build Forge as a Python-first, PostgreSQL-backed durable execution runtime for general-purpose workflows and AI-agent workflows.

The backend includes:

- Python domain model and SDK-facing workflow API.
- Immutable, versioned DAG workflow definitions.
- Deterministic in-memory compiler and executor.
- PostgreSQL persistence, migrations, repositories, and transactional state changes.
- FastAPI management API.
- Scheduler, recovery manager, and distributed worker processes.
- Leases, fencing tokens, retries, timeouts, checkpoints, cancellation, and idempotency hooks.
- Transactional outbox and execution history.
- Optional AI provider, tool, context, streaming, and usage-accounting layer.
- Structured logs, metrics, traces, health checks, and operational runbooks.
- Reproducible concurrency, failure-injection, and performance experiments.
- Authentication, workspace authorization, fairness, retention, deployment, backup/restore, and release hardening.

The frontend is excluded until the backend release and API-contract gates in Sections 12 and 13 pass. Redis, external brokers, dynamic branching, untrusted-code sandboxing, and a microservice fleet are not initial deliverables.

### Backend success statement

The backend is complete when an operator can deploy separate API, scheduler/recovery, and worker processes; execute versioned non-AI and AI workflows; kill workers and schedulers at documented points; observe safe recovery; inspect every attempt and event; reproduce published benchmarks; restore the database; and verify workspace isolation—all without claiming exactly-once external side effects.

---

## 2. How the system works

### 2.1 Normal execution flow

1. **Define:** A developer registers async task handlers locally and submits a workflow containing stable task keys, handler names, dependencies, configuration, timeouts, and retry policies.
2. **Validate and compile:** Forge rejects empty graphs, duplicate keys, missing dependencies, self-dependencies, cycles, and invalid configuration. Kahn's algorithm produces a deterministic topological order using task-key tie-breaking.
3. **Publish:** Forge stores a canonical definition and hash as an immutable workflow version. Later edits create a new version.
4. **Start:** A client calls `POST /api/v1/executions`, optionally with an idempotency key. The execution is pinned to one workflow version.
5. **Create durable state:** In one transaction, Forge creates the execution, all task-execution rows, and initial events. Root tasks become eligible; dependent tasks remain blocked.
6. **Schedule:** The scheduler promotes eligible tasks through the documented `READY -> QUEUED` transition. A task is eligible only after every dependency has committed `SUCCEEDED`.
7. **Claim:** A worker atomically selects a due `QUEUED` row using PostgreSQL `FOR UPDATE SKIP LOCKED`, sets a lease, increments the fencing token and attempt count, and creates an attempt record in the same transaction.
8. **Execute:** Only after claim commit, the worker resolves the registered handler and runs it under configured concurrency and timeout limits.
9. **Renew:** The worker heartbeats and renews only leases it still owns. Database time is used for lease comparisons.
10. **Commit:** Success or failure is committed only if the worker identity, fencing token, task state, and lease ownership are still valid. Result, attempt completion, event, outbox record, and dependency propagation share a transaction where required.
11. **Propagate:** Successful tasks unlock downstream tasks. Independent branches continue concurrently. Terminal failure blocks descendants and triggers the documented workflow failure policy.
12. **Inspect:** Clients read execution, task, attempt, and event history; operators use correlated logs, metrics, and traces.

### 2.2 Worker-crash flow

If a worker crashes after earlier tasks have committed:

1. Committed task outputs and events remain in PostgreSQL.
2. The interrupted attempt does not disappear or get rewritten as successful.
3. Its lease eventually expires; expiry is not treated as proof that handler code stopped.
4. The recovery manager locks and re-reads the task, marks the attempt interrupted/lost, and applies retry policy.
5. If attempts remain, the task enters `RETRY_WAIT` and later becomes `QUEUED`; otherwise it becomes terminally `FAILED`.
6. A replacement worker claims it with a higher fencing token.
7. A stale worker that resumes cannot commit to Forge using its old token or ownership.
8. The interrupted handler may execute again. External side effects require provider idempotency, conditional writes, or reconciliation.

### 2.3 Reliability contract

- Task execution is **at least once**.
- Recovery occurs at task/checkpoint boundaries, not at arbitrary Python instructions.
- PostgreSQL is authoritative for workflow correctness.
- Fencing protects Forge's state commits, not arbitrary external systems.
- A task must not run before all dependencies succeed.
- A worker must not execute before its claim commits.
- A stale worker must not commit after losing ownership.
- Terminal history is never rewritten; retry/replay creates a new execution where required.

---

## 3. Backend system design

### 3.1 Initial deployment units

| Process | Responsibility | Scaling rule |
|---|---|---|
| API | Workflow registry, execution commands/queries, worker administration, health | Scale for request load; remains stateless |
| Scheduler/recovery | Promote eligible work, reconcile executions, enforce deadlines, recover expired leases | Multiple instances must be safe through locking and guarded transitions |
| Worker | Register, heartbeat, claim, execute, renew, commit, drain | Scale horizontally for task capacity |
| PostgreSQL | Authoritative definitions, state, attempts, checkpoints, events, outbox | Tune and benchmark before adding infrastructure |

Local development uses Docker Compose. Build one versioned, non-root Forge OCI image containing all application entrypoints, and run the API, scheduler/recovery, workers, and one-shot migrations as separate containers from that same image. PostgreSQL and optional telemetry services use separate images/containers. Configuration and secrets are injected rather than baked into the image. Production-like tests must run these as separate processes/containers even if early development combines loops for convenience.

### 3.2 Module boundaries

```text
apps/api, apps/scheduler, apps/worker
                  |
             application services
                  |
        core domain + abstract ports
                  ^
                  |
 PostgreSQL / queue / telemetry / provider adapters
```

Rules:

- `forge/core` contains DAG, execution, task, state-machine, and domain-error logic. It must not import FastAPI, SQLAlchemy, Redis, OpenTelemetry SDKs, or AI provider SDKs.
- `forge/application` coordinates use cases and transactions through ports.
- `forge/infrastructure` implements persistence, claiming, and telemetry adapters.
- `forge/runtime` implements worker execution, heartbeat, and lease management without owning domain invariants.
- `forge/recovery` implements retry, lease recovery, and checkpoints.
- `forge/ai` is optional and depends on runtime ports; the core never depends on AI.
- `apps/*` only wires dependencies, configuration, and process lifecycle. Routes contain no business logic.
- Create directories only when they contain implemented behavior; do not scaffold empty future modules.

### 3.3 Domain and state model

**Definition entities:** Workspace → Workflow → WorkflowVersion → WorkflowTask.  
**Runtime entities:** Execution → TaskExecution → TaskAttempt; Execution → ExecutionEvent and OutboxEvent; TaskExecution → Checkpoint.  
**Coordination entity:** Worker → TaskAttempt.

Execution states:

```text
PENDING -> RUNNING -> COMPLETED | FAILED | TIMED_OUT
                   -> CANCELLING -> CANCELLED | FAILED | TIMED_OUT
```

Task states:

```text
BLOCKED -> READY -> QUEUED -> RUNNING -> SUCCEEDED
                           RUNNING -> RETRY_WAIT -> QUEUED
                           RUNNING -> FAILED | TIMED_OUT | CANCELLED
       non-running active states -> CANCELLED under cancellation policy
```

`COMPLETED`, `FAILED`, `CANCELLED`, and `TIMED_OUT` are terminal execution states. `SUCCEEDED`, `FAILED`, `CANCELLED`, and `TIMED_OUT` are terminal task states. All legal transitions are centralized and guarded in the database as well as checked in application code.

### 3.4 Persistence design

Implement the documented tables:

- `workspaces`, `workflows`, `workflow_versions`, `workflow_tasks`
- `executions`, `task_executions`, `task_attempts`, `workers`
- `checkpoints`, `execution_events`, `outbox_events`

Important constraints:

- Unique workflow name per workspace and version per workflow.
- Unique task key per workflow version.
- Unique task execution per execution/workflow task.
- Unique attempt number per task execution.
- Unique checkpoint number per task execution.
- Partial unique execution idempotency index per workspace where a key is present.
- Published workflow versions and application-level event/attempt history are immutable.
- Foreign keys and workspace-scoped repository queries preserve ownership boundaries.

Required atomic transactions:

1. Execution + all initial task executions + initial event.
2. Claim + lease + fencing increment + attempt count + attempt insert.
3. Result commit + attempt completion + event/outbox + dependent readiness changes.
4. Lease recovery + interrupted attempt + retry/terminal transition + event/outbox.
5. Cancellation request + lifecycle event; active-task reconciliation remains separately guarded.

Index work begins with the document's proposed indexes, but the final predicates must match actual claim and retry queries. Validate with `EXPLAIN (ANALYZE, BUFFERS)` on representative data rather than assuming the initial indexes are optimal.

### 3.5 API design

Base path: `/api/v1`.

| Area | Endpoints |
|---|---|
| Workflows | Create/list/get workflows; publish/list immutable versions |
| Executions | Start/get/cancel/retry/replay; list tasks and events |
| Workers | Register, heartbeat, drain |
| Operations | Liveness, readiness, metrics; paginated operational inspection as needed |

API conventions:

- Pydantic v2 request/response schemas and explicit payload-size limits.
- UTC timestamps and stable machine-readable error codes.
- Cursor pagination for executions, events, tasks, and versions; no unbounded list responses.
- Workspace authorization at API and repository boundaries. Resource IDs are not authorization.
- Execution idempotency: a repeated key with the same workflow version and canonical input returns the existing execution; the same key with different content returns `409 Conflict`.
- OpenAPI is generated and reviewed. Public behavior changes require contract documentation and compatibility review.
- Retry/replay creates a new execution linked to the original; it does not reopen terminal history.
- Task acquisition and result commits remain internal runtime protocols initially. A remote-worker network API requires a separate ADR.

### 3.6 AI layer design

- Define small internal provider protocols and explicit capability descriptors.
- Normalize provider responses and errors without pretending all providers support identical streaming, tools, structured output, or usage data.
- Register tools with names, schemas, permissions, timeouts, and idempotency characteristics.
- Validate model output as untrusted input.
- Enforce context/token budgets, maximum tool calls, provider timeouts, and cost budgets.
- Record token and estimated monetary usage when available, identifying estimates as estimates.
- Propagate trace context across model and tool calls.
- Make prompt/response retention configurable; do not log secrets or full sensitive prompts by default.
- Prove the layer with one provider and one research workflow before adding more adapters.

---

## 4. Decisions, rationale, and items requiring ratification

### 4.1 Baseline decisions to preserve

| Decision | Grounds | Consequence |
|---|---|---|
| Python 3.12+ and asyncio | One coherent runtime/SDK and strong AI ecosystem | Explicitly isolate blocking and CPU-heavy work |
| Immutable versioned DAGs | Reproducible history and explicit dependency parallelism | Cycles and arbitrary dynamic graphs are initially rejected |
| PostgreSQL as authority | Transactions and constraints give a clear consistency boundary | Schema, pooling, locking, and vacuum behavior matter |
| PostgreSQL `SKIP LOCKED` claiming | Fewest moving parts and shared transaction boundary | Polling and contention must be measured |
| At-least-once execution | Arbitrary external systems do not join Forge's transaction | Handlers need idempotency or reconciliation |
| Leases + fencing tokens | Recover abandoned work and reject stale database commits | Renewal/reaper races require dedicated tests |
| Modular monolith, few process types | Separate concerns without premature microservices | Enforce imports and process boundaries |
| AI as optional workload layer | Avoid provider lock-in and support non-AI jobs | Provider capabilities remain explicit |
| Observability from the start | Distributed failure diagnosis needs correlated evidence | Telemetry must not become a correctness dependency |
| In-memory core before distribution | Isolate semantic bugs from infrastructure failures | M1 is explicitly non-durable |
| Outbox before external consumers | Avoid non-atomic database/event dual writes | Duplicate publication and backlog must be handled |
| Defer Redis/brokers | Add complexity only with measured justification | Benchmarks drive any later ADR |

SQLAlchemy 2.x async + asyncpg and structlog are **proposed implementation choices**, not assumed final. Sprint 0/2 spikes must validate them and record acceptance or replacement.

### 4.2 Design clarifications to record before implementation

These are recommendations, not silent changes to the baseline. Ratify them in focused design docs or ADRs.

| ID | Recommended clarification | Why |
|---|---|---|
| C-01 | M1 handlers receive an explicit context containing execution input and dependency outputs; return values become task outputs | Makes data flow explicit and anticipates durable serialization |
| C-02 | Persist `READY`, `QUEUED`, and `RETRY_WAIT` as documented; only due `QUEUED` rows are claimable. Scheduler promotes `READY` and due `RETRY_WAIT` | Resolves the difference between the state machine, ready index, and claim query |
| C-03 | Initially serialize completion propagation per execution with a short transaction/execution-row lock | Simple correctness boundary when parallel parents finish together; revisit only with contention evidence |
| C-04 | Result commit requires matching worker/token, `RUNNING`, and valid ownership; an expired lease cannot commit without a successful guarded renewal | Makes lease expiry meaningful and closes the expiry/commit race |
| C-05 | `max_attempts` means total attempts including the first; attempt count increments only on committed claim | Removes off-by-one ambiguity |
| C-06 | Retry delay uses bounded exponential backoff with optional jitter; tests inject clock and random source | Prevents unbounded retries and flaky timing tests |
| C-07 | Define execution output explicitly; recommended initial output is a map of leaf-task outputs, with full task outputs available from the tasks endpoint | Avoids ambiguous implicit aggregation; a future reducer can be versioned |
| C-08 | Local milestones use a test workspace identity, but no public deployment occurs before real authentication and workspace membership authorization are implemented | Supports incremental delivery without weakening the public trust boundary |
| C-09 | Use database time for leases, retry availability, and deadlines; use UTC for API representation | Avoids worker clock skew affecting correctness |
| C-10 | Initial scheduling is age-ordered FIFO within global capacity; per-workspace quotas/fairness arrive before production release | Keeps early scheduling simple while acknowledging starvation risk |

---

## 5. Agile operating model

### 5.1 Sprint cadence

Use one-week sprints at approximately 30 hours. Plan approximately 24 hours of committed work and retain 6 hours for review, flaky-test investigation, documentation, and unforeseen integration issues.

Each sprint follows this loop:

1. **Plan:** Select one milestone outcome, identify invariants, and write stories with acceptance criteria.
2. **Clarify:** Read relevant architecture/ADRs. Record any semantic, schema, API, or deployment decision before coding it.
3. **Specify tests:** Add failing unit/integration/concurrency tests where practical.
4. **Implement vertically:** Deliver a small working path rather than disconnected layers.
5. **Verify:** Run formatting, lint, type checks, unit tests, and the relevant real-PostgreSQL suites.
6. **Demonstrate:** Show an API call, running workflow, recovery scenario, trace, or benchmark—not just code.
7. **Review retrospectively:** Record what failed, what was learned, and the next highest-value risk.
8. **Update baseline:** Mark implementation status and update docs/ADRs. Do not claim a gate passed without evidence.

### 5.2 Definition of ready

A story is ready when it has:

- A user/operator/problem statement and expected behavior.
- Milestone and architecture references.
- Impacted invariants, API/schema compatibility, and failure modes.
- Acceptance criteria and required test level.
- Dependencies identified and a demo method.

### 5.3 Definition of done

A story is done only when:

- Behavior and documentation match.
- Relevant tests pass, including concurrency/failure tests where applicable.
- Migrations and rollback/upgrade implications are included.
- Logs/errors are actionable and redacted.
- No core dependency-direction rule is violated.
- No unsupported durability, exactly-once, security, or performance claim is made.
- The sprint demo and evidence are linked from the milestone checklist.

**Gate rule:** If a milestone gate fails, carry the defect forward as the highest-priority work. Do not start later features on top of an unproven correctness boundary.

---

## 6. Roadmap at a glance

| Sprint | Milestone | Working outcome |
|---|---|---|
| 0 | Foundation | Reproducible repository, CI, PostgreSQL, ADR/test workflow |
| 1 | M1 | Deterministic DAG compiler and concurrent in-memory executor |
| 2–4 | M2 | Immutable registry, durable executions, transactional state/history, management API |
| 5–7 | M3 | Separate workers, atomic claims, attempts, leases, heartbeats, fencing |
| 8–11 | M4 | Recovery, retries, timeouts, cancellation, checkpoints, outbox, failure-injection evidence |
| 12–14 | M5 | Provider adapter, tools, structured output, context/cost controls, durable AI example |
| 15–16 | M6 | End-to-end logs/traces/metrics, health, dashboards, execution inspection |
| 17–19 | M7 | Reproducible throughput, contention, scaling, recovery, and resource experiments |
| 20–23 | M8 | Auth/tenancy, fairness, data controls, deployment, restore, threat model, release candidate |
| 24 | Release/handoff | Verified backend release and frozen frontend integration contract |

Suggested internal release points: M1 deterministic core, M2 durable single-node runtime, M4 reliable distributed runtime, M5 AI-capable runtime, M7 research release, and M8 production-candidate release. Version numbers should be assigned only when those gates pass.

---

## 7. Step-by-step sprint execution plan

### Sprint 0 — Engineering foundation

**Goal:** Make development and verification reproducible before implementing runtime semantics.

**Build**

- Initialize `pyproject.toml`, package metadata, Python 3.12 configuration, `.env.example`, Makefile, README, license, and ignore rules.
- Add Ruff formatting/linting, a configured type checker, pytest/pytest-asyncio/Hypothesis, and coverage only as diagnostic tooling—not a coverage target.
- Add a multi-stage, non-root Dockerfile for the single Forge image and Docker Compose for PostgreSQL, disposable test databases, migrations, and application process containers.
- Define the planned `forge-api`, `forge-scheduler`, `forge-worker`, and `forge-migrate` entrypoint contract; activate each process as its milestone is implemented.
- Add CI jobs for image build, container smoke checks, install, format check, lint, type check, unit tests, and PostgreSQL integration tests.
- Create architecture index, execution-semantics document, ADR template, and milestone evidence checklist.
- Validate async SQLAlchemy/asyncpg and structlog with small spikes; record outcomes.

**Decisions:** Dependency management, type checker, test-container strategy, and CI platform are selected based on reproducibility, contributor familiarity, and maintenance cost. These choices do not change runtime architecture.

**Gate:** A clean checkout can start PostgreSQL, install the project, run all checks, and execute a trivial integration test locally and in CI.

### Sprint 1 — M1 deterministic core

**Goal:** Execute a valid DAG concurrently in memory and reject invalid graphs before any handler runs.

**Build in order**

1. Domain contracts, statuses, results, exceptions, and handler context.
2. DAG dependency/reverse-dependency indexes.
3. Validation and deterministic Kahn topological sort.
4. Ready-set calculation and centralized in-memory transitions.
5. Async executor with a configurable semaphore and awaited handlers.
6. Failure propagation: failed tasks block descendants; independent branches settle according to documented policy.
7. Structured execution result containing every task's terminal state.
8. README example and explicit no-durability limitation.

**Tests:** Linear, fan-out/fan-in, empty graph, duplicate/missing/self dependency, cycles, deterministic ordering, async awaiting, failure blocking, and Hypothesis DAG invariants. Prove overlap with events/barriers, not sleeps or timestamp guesses.

**Decision:** Ratify C-01 handler input/output semantics.

**M1 gate/demo:** Run a research-shaped DAG, show parallel branches synchronizing at a join, and show that a cycle executes zero handlers. Complete every acceptance item in architecture Section 23.4.

### Sprint 2 — M2 persistence and immutable registry

**Goal:** Persist workspaces, workflows, immutable versions, and task definitions.

**Build**

- SQLAlchemy models, async session/engine, Alembic initial migration, and repository ports/adapters.
- Canonical JSON serialization and SHA-256 definition hashing.
- Workflow create/list/get and version publish/list application services and FastAPI routes.
- Workspace-scoped repositories and test caller context.
- Validation of handler names, configuration, retry/timeout fields, and payload sizes.
- Database constraints preventing duplicate names/versions/task keys; published versions are never updated.

**Tests:** Migration upgrade, transaction rollback, canonical hash stability, immutable version behavior, workspace isolation, invalid definitions, and concurrent version publication.

**Decision:** Accept or replace the proposed SQLAlchemy/asyncpg implementation based on transaction, async, and migration spike results.

**Demo:** Publish versions 1 and 2, verify version 1 is unchanged, and retrieve both through the API.

### Sprint 3 — M2 durable execution creation and transitions

**Goal:** Create and inspect durable executions without losing committed state on restart.

**Build**

- Execution, task-execution, and event models/migrations.
- Transactional execution creation and initial readiness calculation.
- Central persisted state-transition service with guarded updates.
- Start/get execution, list tasks, and list events APIs with idempotency and pagination.
- A clearly documented single-process durable development runner; it is not yet a distributed/recoverable worker.
- Execution idempotency comparison using workflow version and canonical input.

**Tests:** Atomic creation rollback, duplicate idempotent requests, conflicting key reuse, legal/illegal transitions, restart visibility, event append-only behavior, and cross-workspace access.

**Decisions:** Ratify C-02, C-05, C-06, C-07, and C-09 before implementing their behavior.

**Demo:** Start an execution, restart the API, and retrieve identical committed state and history.

### Sprint 4 — M2 propagation and reconciliation

**Goal:** Complete a durable single-node execution path with safe dependency and failure propagation.

**Build**

- Success transaction with result, event, and dependent readiness propagation.
- Execution-row serialization for completion propagation (C-03).
- Failure policy: descendants never run; independent running work settles; execution is reconciled after all relevant task states are known.
- Scheduler promotion of `READY` and due `RETRY_WAIT` rows; claimable queries remain separate.
- Workflow completion/output reconciliation and stable API errors.
- Query-plan review and indexes aligned with actual predicates.

**Tests:** Concurrent parent completion, no early dependent readiness, terminal-state irreversibility, independent-branch failure behavior, rollback during propagation, and scheduler duplication.

**M2 gate/demo:** Restart API/scheduler during durable runs and prove committed definitions, task results, and events survive. Document that M2 does not yet provide distributed ownership or lease recovery.

### Sprint 5 — M3 worker lifecycle

**Goal:** Run a separately deployed worker with durable identity and liveness.

**Build**

- Worker model/migration, registration, heartbeat, drain APIs, and service credentials placeholder for later hardening.
- Worker process entrypoint, handler registry, capabilities, concurrency configuration, and graceful startup/shutdown.
- Heartbeat loop and worker status transitions.
- Separate-process Compose topology and test harness.

**Tests:** Duplicate/reconnected worker identity policy, heartbeat updates, drain prevents new claims, shutdown behavior, and workspace/handler registry validation.

**Demo:** Start API, scheduler, and two workers as distinct processes; inspect worker registration and heartbeat age.

### Sprint 6 — M3 atomic claims and attempts

**Goal:** Give each current task ownership to only one claimer and preserve every attempt.

**Build**

- Atomic candidate selection with `FOR UPDATE SKIP LOCKED`.
- Claim transaction updating status, owner, expiry, fencing token, and attempt count, then inserting the attempt before commit.
- Worker polling with bounded concurrency and backoff; no handler starts before claim commit.
- Handler envelope validation and registered-handler resolution.
- Guarded success/failure commit and attempt/event history.

**Tests:** Many concurrent claimers, no duplicate current ownership, claim rollback creates no executable attempt, attempt numbering, and independent tasks running on separate workers.

**Decision:** Keep polling initially; notification-assisted wake-up remains RQ-05 until measurements justify it.

**Demo:** Run a parallel DAG across two workers and show one attempt row per committed claim.

### Sprint 7 — M3 lease renewal and fencing

**Goal:** Prevent stale workers from committing after ownership changes.

**Build**

- Guarded lease renewal using worker ID, fencing token, `RUNNING`, and database time.
- Ownership-loss signal to local execution; document that cancellation cannot undo external effects.
- Result commit validation including lease validity (C-04).
- Worker drain: stop claims, finish or safely relinquish active work according to documented policy.
- Separate-process race tests for heartbeat, claim, commit, and reconnect.

**Tests:** Paused worker resumes after reclaim, old token commit rejected, heartbeat after ownership loss rejected, concurrent claim/commit, and terminal attempt immutability.

**M3 gate/demo:** Pause worker A, allow worker B to reclaim, resume A, and prove A cannot overwrite B's state. Multiple workers must never hold simultaneous current ownership of the same task row.

### Sprint 8 — M4 recovery and retry

**Goal:** Recover expired work safely with bounded, inspectable retries.

**Build**

- Recovery loop that locks/re-reads expired `RUNNING` rows and rechecks state/expiry.
- Interrupted/lost attempt completion, retry classification, bounded attempts, backoff cap, and optional jitter.
- `RETRY_WAIT.available_at`, due promotion, terminal exhaustion, and recovery events/outbox intent.
- Concurrent recovery-loop safety and configurable intervals/durations.

**Tests:** Crash before handler start, during handler, retryable versus deterministic errors, exhausted attempts, heartbeat/reaper race, multiple reapers, and no retry after terminal success.

**Demo:** Kill a worker during execution and show interrupted attempt → retry wait → new claim → success with complete history.

### Sprint 9 — M4 timeouts and cancellation

**Goal:** Make workflow deadline, task timeout, lease expiry, and provider timeout distinct and testable.

**Build**

- Task execution timeout and workflow deadline enforcement/reconciliation.
- Cooperative cancellation request, token observation, active-worker signaling, and final cancellation accounting.
- Cancellation states for never-started, actively running, and already-completed tasks.
- Blocking-handler isolation policy and explicit event-loop responsiveness checks.

**Tests:** Timeout versus lease expiry, cancellation before claim/during handler/after side effect, late success after cancellation request, deadline races, and terminal reconciliation.

**Demo:** Cancel a fan-out workflow and inspect the exact final state of every branch and attempt.

### Sprint 10 — M4 idempotency, checkpoints, and outbox

**Goal:** Give handlers durable recovery tools without promising impossible side-effect guarantees.

**Build**

- Stable idempotency context `{workspace_id}:{execution_id}:{task_key}` and handler documentation/example.
- Guarded checkpoint writes, monotonically numbered serializable payloads, size limits, and latest-valid-checkpoint delivery on retry.
- Outbox persistence in state transactions and an asynchronous publisher with retry/backlog accounting.
- Idempotent consumer example deduplicating by event ID; publication occurs before marking published.

**Tests:** Checkpoint ownership/stale writes, checkpoint compatibility rejection, resume from checkpoint, duplicate publication, publish failure after state commit, and outbox transaction rollback.

**Decision:** Accept ADR-0011 before enabling external event consumers. Define ordering scope, retention, and duplicate behavior.

**Demo:** Demonstrate duplicate external-effect risk and then prevent it with a fake provider that honors the stable idempotency key.

### Sprint 11 — M4 failure-injection gate

**Goal:** Prove the documented crash matrix rather than adding more features.

**Inject failures**

1. Before claim commit.
2. After claim commit, before handler start.
3. During handler execution.
4. After external side effect, before success commit.
5. During success transaction.
6. After state commit, before event publication.
7. During lease renewal.
8. During cancellation.

For each case, document expected durable state, retry behavior, event behavior, and whether duplicate external effects are possible. Add process-kill and database-connection-loss tests, not only mocked exceptions.

**M4 gate/demo:** Publish `failure-recovery.md` with reproducible commands and results. All documented crash points pass, and the operational demo recovers without restarting the whole workflow.

### Sprint 12 — M5 provider abstraction

**Goal:** Run model calls as ordinary durable Forge tasks behind a provider-neutral protocol.

**Build**

- Internal request/response/capability protocols, normalized errors, and fake provider.
- One real provider adapter selected by concrete project use case, credential availability, structured-output/tool support, and operational cost.
- Provider timeout, retry/rate-limit classification, trace hooks, and token/usage normalization.
- Optional dependency packaging so non-AI installations do not require provider SDKs.

**Tests:** Contract tests against fake provider, malformed responses, rate limits, timeouts, retry boundaries, capability mismatches, and redaction.

**Demo:** A model task retries a transient provider failure without changing scheduler/core code.

### Sprint 13 — M5 tools, structured output, and budgets

**Goal:** Constrain model-driven work with explicit schemas, permissions, and budgets.

**Build**

- Tool registry, JSON schemas, permissions, timeouts, and idempotency metadata.
- Structured-output validation and safe validation-failure handling.
- Context assembly with byte/token budgets and truncation/rejection policy.
- Maximum tool-call count, cost budget, and usage records.
- Prompt/response retention configuration and secret-redaction tests.

**Tests:** Invalid model output, unauthorized tool, tool timeout, context overflow, budget exhaustion, and provider capability mismatch.

**Demo:** Run a tool-using task that rejects malformed output and stops at a configured budget.

### Sprint 14 — M5 streaming and end-to-end AI workflow

**Goal:** Deliver one durable AI research workflow on the same runtime as non-AI work.

**Build**

- Streaming provider interface where supported and durable event representation appropriate for later API streaming.
- Token/cost aggregation at task and execution levels, clearly marking unavailable/estimated values.
- Research example: search → retrieve → parallel summarize/extract → synthesize → report.
- Example non-AI workflow using identical claim/recovery primitives.

**Tests:** Stream interruption, retry after partial stream, duplicate event consumption, provider failure recovery, and no provider import in core.

**M5 gate/demo:** Kill a worker during the AI workflow, recover it, inspect attempts/usage, and run the non-AI workflow with the same deployed runtime.

### Sprint 15 — M6 correlated telemetry and health

**Goal:** Trace one execution across API, scheduler, attempts, workers, and providers.

**Build**

- Structured logging with workspace/workflow/execution/task/attempt/worker/trace correlation where applicable.
- OpenTelemetry spans for API, scheduling, claims, attempts, database operations, and providers.
- Persist/propagate trace context across process boundaries.
- Low-cardinality metrics for claims, outcomes, retries, queue age, scheduling delay, duration, leases, capacity, database pool, outbox, and AI usage.
- Liveness versus dependency readiness endpoints.

**Tests:** Correlation propagation, no execution/task IDs as metric labels, redaction, telemetry outage does not change execution correctness, and PostgreSQL outage fails readiness.

**Demo:** Follow one execution in logs and traces without querying raw database rows.

### Sprint 16 — M6 operational inspection

**Goal:** Make runtime behavior actionable for an operator.

**Build**

- Compose observability stack and dashboards for queue age, throughput, failures, retries, lease expiry, worker capacity, DB latency/pool, outbox backlog, and AI provider health.
- Paginated execution/event inspection and worker-health views through backend APIs.
- Runbooks for stuck tasks, expired leases, outbox growth, database saturation, and provider rate limiting.
- Initial alert rules based on actionable symptoms.

**M6 gate/demo:** An operator diagnoses an injected stuck lease and a provider failure using API, dashboard, logs, and traces—without inspecting raw rows.

### Sprint 17 — M7 reproducible benchmark harness

**Goal:** Establish trustworthy baseline measurements before optimizing.

**Build**

- Versioned workload generator and configuration for DAG shape, task duration, payload size, worker count, and concurrency.
- Throughput and p50/p95/p99 latency collection, warm-up, repetitions, error/retry counts, and raw-result export.
- Automatic capture of commit, Forge/Python/PostgreSQL versions, hardware/OS, DB configuration, duration, and limitations.
- Baseline query plans and database statistics.

**Gate:** Another engineer can run one documented command and reproduce the experiment setup. No performance claim is published without raw evidence.

### Sprint 18 — M7 scaling and contention experiments

**Goal:** Measure the actual limits of PostgreSQL claiming and Python workers.

**Run**

- Worker-count and per-worker concurrency scaling.
- Queue contention, lock waits, DB CPU/IO, polling cost, and wake-up latency.
- Large event/payload and outbox backlog experiments within supported limits.
- Event-loop responsiveness, blocking-handler isolation, and memory/soak tests.
- Query-plan/index comparisons on representative data.

**Decisions:** Answer RQ-01, RQ-02, RQ-05, RQ-06, and RQ-08 with evidence. Add notification, normalized dependencies, process isolation, Redis, or a broker only through an ADR if measurements justify it.

### Sprint 19 — M7 recovery and research reports

**Goal:** Publish reproducible reliability and scheduling findings.

**Run**

- Recovery-time and duplicate-execution experiments under crashes, pauses, and partitions.
- Preliminary multi-workspace fairness/starvation experiments.
- Checkpoint size/compatibility/recovery-cost experiments.
- Provider rate-limit scheduling experiments if useful.
- Optional alternative queue comparison with equivalent workload and clearly stated semantic differences.

**M7 gate:** Publish methodology, environment, raw results, percentiles, limitations, and commands. Convert any chosen architectural change into an ADR; otherwise preserve the baseline.

### Sprint 20 — M8 authentication and workspace authorization

**Goal:** Make the public API safe to expose.

**Build**

- Ratify an authentication ADR: OIDC/JWT bearer authentication is the recommended public-API default; workers/scheduler use separate service credentials.
- Add workspace membership/role persistence and authorization policies through migrations.
- Enforce authorization in application/repository boundaries, including events, tasks, retry/replay, and worker administration.
- Rate limits, request-size limits, CORS policy for future frontend, and audit events.
- Avoid cross-workspace resource-existence leaks.

**Tests:** Anonymous, wrong workspace, insufficient role, forged/expired credentials, worker credential separation, rate limiting, and cross-tenant idempotency keys.

**Demo:** Two workspaces with identically named workflows cannot read or affect each other.

### Sprint 21 — M8 fairness, secrets, and data lifecycle

**Goal:** Prevent noisy neighbors and unbounded/sensitive data from undermining operations.

**Build**

- Per-workspace concurrency quotas and an age-aware fair scheduling policy selected from Sprint 19 evidence.
- Starvation tests and quota metrics.
- Secret injection, redaction filters, least-privilege database roles, and credential rotation procedure.
- Configurable event/prompt/response retention and deletion behavior.
- Payload limits and storage-growth controls; external blob storage only if measurements and requirements justify it.

**Tests:** One workspace cannot consume all worker capacity, quota races, deleted/expired data behavior, backup interactions, and secret leakage checks.

### Sprint 22 — M8 deployment, upgrade, and restore

**Goal:** Prove that the runtime can be operated beyond a developer machine.

**Build**

- Reproducible single Forge image with API/scheduler/worker/migrate commands, configuration validation, production-like multi-container Compose deployment, and AWS ECS/Fargate infrastructure as the initial candidate under ADR-0014.
- Evaluate Aurora/RDS PostgreSQL, RDS Proxy connection concentration, S3 payload storage, Secrets Manager/SSM, IAM task roles, multi-AZ networking, and autoscaling based on queue age/capacity. Do not claim target capacity without AWS benchmarks.
- Migration expand/contract and backward-compatibility procedure for rolling upgrades.
- Worker drain, scheduler failover, deployment rollback, and runbooks.
- PostgreSQL backup, point-in-time/recovery approach as supported by the chosen environment, and restore verification.
- Retention, monitoring, alerting, and incident-response documentation.

**Gate:** Deploy an upgrade with active work, drain workers safely, roll back application code where compatible, and restore a backup into a clean environment with verified execution history.

### Sprint 23 — M8 security and release hardening

**Goal:** Resolve release blockers and limit claims to demonstrated capabilities.

**Build/run**

- Threat model covering API clients, workspaces, workers, PostgreSQL, providers, tools, payloads, and event consumers.
- Security review, dependency/container scanning, secret scan, authorization review, and abuse-case tests.
- Soak/load tests with the final security and fairness controls enabled.
- Public docs: quickstart, execution semantics, failure recovery, API, SDK, AI providers/tools, deployment, security, retention, and limitations.
- Explicitly state trusted-handler/no-sandbox and at-least-once external-effect boundaries.

**M8 gate:** No unresolved release-critical security, recovery, isolation, migration, or restore defects. Release claims map to automated tests or published operational evidence.

### Sprint 24 — Backend release and frontend handoff

**Goal:** Stabilize and package the verified backend; do not add new features.

**Activities**

- Fix only release blockers and documentation mismatches.
- Run the full clean-environment release checklist and tag the release.
- Generate/version OpenAPI, error-code catalog, authentication guide, pagination/idempotency rules, and example client flows.
- Provide Docker Compose demo, seed workflows, API collection, and a machine-readable contract-test suite.
- Create the complete verified system guide covering architecture, module/class responsibilities, normal/failure execution flows, APIs, data/transactions, deployment, scaling, operations, and interview rationale.
- Conduct backend retrospective and prioritize the frontend backlog.

**Exit:** Sections 12 and 13's backend completion and frontend-handoff checklists pass.

---

## 8. Cross-cutting test strategy

### 8.1 Test levels

| Level | Purpose | Examples |
|---|---|---|
| Unit | Pure deterministic semantics | DAG ordering, legal transitions, retry delays, canonical hashes |
| Property | Broad invariant coverage | Cycles never accepted; dependencies always precede dependents; terminal states never reactivate |
| PostgreSQL integration | Real constraints and transactions | Rollback, idempotency uniqueness, migrations, workspace isolation |
| Concurrency | Deliberately reproduce races | Competing claims, heartbeat/reaper, commit/reclaim, concurrent parents |
| Failure injection | Prove crash semantics | Process kill/connection loss at all eight documented boundaries |
| End-to-end | Prove process integration | API + scheduler + multiple workers + provider + telemetry |
| Performance/soak | Measure limits and degradation | Claim latency, lock waits, memory, event-loop lag, recovery time |

Mocks are appropriate for provider contracts and deterministic domain tests, but cannot validate PostgreSQL locking. Timing-sensitive concurrency tests use barriers/latches and controlled scheduling rather than arbitrary sleeps.

### 8.2 Required invariants in CI

- No invalid DAG starts a handler.
- No task becomes ready before all dependencies commit success.
- Claim and attempt creation commit or roll back together.
- No stale worker/token can commit or renew.
- Attempt/event history is append-only from the application perspective.
- Retry count never exceeds policy.
- Terminal states do not return to active states through normal transitions.
- Workspace A cannot access or mutate Workspace B resources.
- Telemetry/outbox publication failure does not erase authoritative task state.
- Core imports contain no web, database, telemetry-vendor, or provider SDK dependencies.

Run focused tests during each story, milestone suites at every gate, and the full suite before release. Quarantine only with an owner and issue; never delete or weaken a failing invariant test to obtain a green build.

---

## 9. DevOps and delivery controls

### Local development

- One command starts PostgreSQL and dependencies; one command runs migrations; separate commands start API, scheduler, and worker.
- `.env.example` documents configuration without secrets.
- Example workflows include simple, parallel, failure/retry, cancellation, checkpoint, and AI research cases.
- Make targets should standardize format, lint, typecheck, unit, integration, concurrency, failure-injection, benchmark, and full verification.

### CI progression

1. **Every change:** Format, lint, types, unit tests, affected integration tests, migration check.
2. **Main branch:** Full PostgreSQL integration, concurrency, separate-process end-to-end, dependency/secret scans.
3. **Nightly or pre-release:** Failure injection, soak, benchmarks, container scan, backup/restore.
4. **Release:** Clean deployment, rolling upgrade/rollback, full security and operational checklist.

### Change control

Create/update an ADR for execution guarantees, DAG/version semantics, schema invariants, queue mechanism, lease/fencing, worker protocol, public API compatibility, tenant/security boundaries, deployment failure domains, or major technology changes. A working implementation alone is not evidence that a decision was reviewed.

---

## 10. Research questions mapped to execution

| Question | When addressed | Required output |
|---|---|---|
| RQ-01 PostgreSQL claiming bottleneck | Sprints 17–18 | Latency, locks, CPU, throughput, decision |
| RQ-02 Normalize dependencies | Sprints 4 and 18 | Query evidence; migration/ADR only if justified |
| RQ-03 Fairness policy | Sprints 19 and 21 | Starvation experiments and selected policy |
| RQ-04 Dynamic branching | After initial release unless a concrete use case emerges | Use cases and replay semantics ADR |
| RQ-05 Polling versus notification | Sprint 18 | Polling cost/wake-up latency comparison |
| RQ-06 Redis/broker justification | Sprint 18 | Measured limits and operational trade-offs |
| RQ-07 Checkpoint versioning | Sprints 10 and 19 | Compatibility and recovery experiments |
| RQ-08 CPU-bound isolation | Sprint 18 | Workload profile and execution-pool decision |
| RQ-09 Event retention/partitioning | Sprints 18 and 21 | Volume/query/retention evidence |
| RQ-10 Provider-aware scheduling | Sprints 14 and 19 | Multi-provider/rate-limit evidence; may remain future work |
| RQ-11 Untrusted-code isolation | Not supported in initial release | Threat model; separate future design |
| RQ-12 Remote-worker protocol | Only if remote deployment requires it | Topology/security requirements and ADR |

---

## 11. Principal risks and responses

| Risk | Early warning | Response |
|---|---|---|
| Duplicate external effects | Crash after side effect | Stable idempotency keys, provider dedupe, reconciliation, explicit docs |
| Stale worker corruption | Pause/resume or delayed heartbeat | Guarded leases, fencing tokens, race tests |
| PostgreSQL contention | Lock waits, DB CPU, rising claim latency | Query/index tuning and benchmarks before broker ADR |
| Event-loop stalls | Heartbeat delay and event-loop lag | Async discipline, thread/process isolation, concurrency limits |
| Tenant starvation | One workspace monopolizes claims | Quotas, age-aware fairness, starvation tests |
| Payload/event growth | Storage and memory trends | Limits, retention, partitioning/blob storage only with evidence |
| Credential leakage | Logs, traces, prompt retention | External secrets, redaction, least privilege, scans |
| Workflow drift | Definition changes affect old runs | Immutable versions and execution pinning |
| Premature abstraction/services | Many ports/processes without use cases | Implement concrete milestones and require ADRs |
| Flaky concurrency tests | Timing-dependent failures | Barriers, controlled clocks, real process/DB tests |
| Benchmark overclaim | Missing environment/raw data | Reproducible methodology and limitations |
| Late security retrofit | Workspace checks only in routes | Repository authorization tests from M2; public auth gate before exposure |

---

## 12. Backend completion checklist

The backend is not complete merely because all endpoints exist. It is complete when all items below have evidence:

### Correctness and recovery

- [ ] M1–M8 acceptance gates pass in order.
- [ ] DAG, state-machine, and property suites pass.
- [ ] Concurrent claims, heartbeat/reaper, commit/reclaim, and dependency races pass.
- [ ] All eight failure-injection boundaries have documented, passing results.
- [ ] Retry, timeout, cancellation, checkpoint, idempotency, and outbox semantics match documentation.
- [ ] No exactly-once arbitrary-side-effect claim exists.

### API and data

- [ ] OpenAPI, stable errors, pagination, idempotency, and payload limits are verified.
- [ ] Workflow versions are immutable and executions remain pinned.
- [ ] Migrations, rolling upgrade, and compatible rollback are tested.
- [ ] Backup restoration into a clean environment is verified.

### Security and operations

- [ ] Authentication, workspace authorization, service credentials, and rate limits pass abuse tests.
- [ ] Tenant quotas/fairness and starvation tests pass.
- [ ] Secret redaction, retention/deletion, and least-privilege controls are demonstrated.
- [ ] Logs, traces, metrics, dashboards, health, alerts, and runbooks support an injected incident.
- [ ] Deployment, drain, scheduler failover, and restore procedures are rehearsed.

### AI and research

- [ ] One non-AI and one AI workflow run on the same durable runtime.
- [ ] Provider failures, malformed output, tools, budgets, streaming interruption, and usage accounting are tested.
- [ ] Benchmarks include commit, environment, configuration, raw results, percentiles, repetitions, and limitations.
- [ ] Any Redis/broker/notification or major scheduling change has evidence and an ADR.

---

## 13. Frontend handoff contract

Start frontend implementation only after the backend release candidate is stable. Provide:

1. Versioned OpenAPI document and compatibility policy.
2. Authentication/workspace-selection flow and role behavior.
3. Workflow, version, execution, task, attempt, event, worker, and health schemas.
4. Stable error-code catalog and request-ID support.
5. Cursor pagination, filtering, sorting, and idempotency rules.
6. Cancellation/retry/replay semantics and terminal-state behavior.
7. Initial execution updates through documented polling. SSE/WebSocket streaming is a separate ADR based on UI latency and scale needs; do not introduce it implicitly.
8. AI streaming/event contract only after duplicate, ordering, reconnect, and retention behavior are defined.
9. CORS, rate-limit, timeout, and payload-limit documentation.
10. Seed data, Docker Compose demo, example API collection, and contract tests runnable in CI.
11. A support policy for API changes: additive changes where possible, explicit deprecation, and no silent breaking changes.

Recommended frontend sequence after handoff: authentication/workspace → workflow list/detail → start execution → execution DAG/status → task attempts/events → worker/operations views → AI streaming/cost views. The UI must reflect backend state and must not invent client-side execution semantics.

---

## 14. Immediate next actions

1. Approve this plan as the execution baseline and create Sprint 0 in the project board.
2. Create epics for M1–M8 and link every story to one milestone gate.
3. Ratify C-01 through C-10 at the sprint where they become relevant; do not treat unresolved recommendations as implementation facts.
4. Initialize the repository and CI exactly as described in Sprint 0.
5. Write the M1 domain contracts and failing DAG tests before implementing the executor.
6. Use the research-shaped DAG as the recurring end-to-end example throughout development.
7. At each sprint review, record: working demo, commands/tests run, results, decisions/ADRs, known limitations, and next sprint's highest-risk outcome.

### Story template

```text
Title:
Milestone / architecture reference:
Problem and expected behavior:
Invariants affected:
Design decision or ADR required:
Implementation scope:
Test level and acceptance criteria:
Migration/API/security impact:
Demo and evidence:
Documentation to update:
```

### Sprint review template

```text
Sprint goal: Achieved / Not achieved
Working demo:
Tests and commands:
Architecture decisions:
Failures and lessons:
Known limitations:
Milestone gate evidence:
Next highest-priority risk:
```

This plan intentionally prioritizes correctness evidence over feature count. The critical path is **deterministic semantics → durable transactions → distributed ownership → recovery → AI/observability → measured performance → production hardening**. Do not reverse that order.
