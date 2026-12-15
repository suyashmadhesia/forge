# Forge Learning and Interview Guide

## Purpose

Forge is both a distributed-systems project and a learning artifact. The project owner wants to understand every major structure and decision well enough to explain and defend it in an interview. Implementation speed must not replace understanding.

For each milestone, be able to answer:

1. What problem does this component solve?
2. Why is it located at this architectural boundary?
3. What alternatives were rejected, and on what grounds?
4. Which invariant does it protect?
5. What happens during concurrency, crashes, retries, and deployment?
6. Which tests provide evidence, and what remains unproven?

## Current system tour — Sprint 0

- `pyproject.toml`: package metadata, runtime/development dependencies, command entrypoints, and quality-tool configuration.
- `uv.lock`: exact resolved dependency graph for repeatable host/CI/container installs.
- `apps/api/main.py`: composition root and health endpoints; no workflow business logic.
- `apps/scheduler/main.py` and `apps/worker/main.py`: explicit placeholders, not fake running services.
- `forge/settings.py`: environment-based process configuration.
- `forge/infrastructure/database/connectivity.py`: asyncpg DSN conversion and real connectivity check.
- `tests/unit`: deterministic checks without infrastructure.
- `tests/integration`: real PostgreSQL driver checks.
- `Dockerfile`: one non-root image; different commands select different processes.
- `compose.yaml`: API and PostgreSQL containers plus an opt-in integration-test container.
- `.github/workflows/ci.yml`: repeatable quality, database, and image validation.

## Sprint 0 interview questions

### Why use one image instead of a separate image for every service?

The processes share the same code and dependency version, so one immutable image reduces build and release drift. Separate containers preserve independent lifecycle, scaling, and failure boundaries. Image packaging and process deployment are different concerns.

### Why not put API, scheduler, worker, and PostgreSQL in one container?

That would hide process failures, complicate scaling and graceful shutdown, mix database durability with application release lifecycle, and make production-like behavior harder to test. Compose coordinates separate containers while keeping the Forge release artifact singular.

### Why PostgreSQL instead of starting with Redis or Kafka?

Forge needs transactional workflow state and safe ownership transitions. PostgreSQL provides one authoritative consistency boundary and supports atomic claiming with row locks. A broker may optimize dispatch later, but adding it now would create another consistency and operations problem without benchmark evidence.

### What does at-least-once execution mean?

A worker can perform an external side effect and crash before committing success. Recovery may run the handler again. Forge can protect its own state with transactions and fencing, but cannot make an arbitrary external system participate in that transaction. Idempotency or reconciliation is required.

### What is the difference between a lease and a fencing token?

A lease is time-bounded ownership that enables recovery when a worker stops renewing. A fencing token is a monotonically increasing ownership generation that lets the database reject a previous owner's commit. Expiry alone does not prove the old handler stopped.

### Why keep core domain code independent of FastAPI and SQLAlchemy?

DAG and state-machine rules should be deterministic and testable without web/database infrastructure. Frameworks belong at adapters and composition roots. This reduces coupling and lets concurrency tests target the actual invariant rather than framework behavior.

### Why asyncio, and what can go wrong?

Asyncio efficiently overlaps I/O-bound waits such as database/provider calls. It does not provide CPU parallelism. A blocking or CPU-heavy handler can stall heartbeats and other tasks on the same event loop, so later worker milestones need explicit blocking/process isolation and concurrency limits.

### What has Sprint 0 actually proven?

Only what its commands demonstrate: dependency reproducibility, static checks, current health behavior, real PostgreSQL connectivity through asyncpg/SQLAlchemy, and image/container smoke behavior. It has not proven DAG execution, durability, distributed claims, recovery, security, or production readiness.

### How would you design for the initial 1,000 DAG executions per second target?

First convert the business target into task/database load. At 10 tasks per DAG, 1,000 DAG/s means at least 10,000 initial task attempts/s before retries. Measure claim, result, event, heartbeat, and outbox write amplification. Scale stateless API/workers horizontally, bound every pool and queue, apply admission control and tenant quotas, tune PostgreSQL, externalize large payloads, and partition high-volume history when evidence requires it. A broker can optimize dispatch but does not remove durable state writes. Millions of active DAGs and 10,000 DAG/s remain long-term research goals; sharding requires a separate consistency/rebalancing design.

### Why not add Kafka or Redis immediately for that scale?

They may improve dispatch or buffering, but they do not define dependency correctness, transactional attempts, fencing, or recovery. Adding them before measuring PostgreSQL contention creates dual-write and operational problems. Introduce them behind an ADR with workload evidence and idempotent consumers while preserving the authoritative state model.

### Does connection pooling make the database scalable?

No. A bounded pool prevents one process from opening unlimited connections and reduces connection setup overhead. Total connections across all replicas still need a database budget. RDS Proxy can concentrate connections, but neither pooling nor a proxy increases PostgreSQL's write throughput. Query/transaction design and database capacity remain essential.

### Can clean architecture guarantee no rewrite at scale?

No. Stable domain contracts and adapters reduce unnecessary coupling, but broker dispatch, partitioning, sharding, and remote-worker protocols can legitimately require substantial changes. The goal is to preserve proven semantics and localize change, not promise zero redesign.

### What AWS services are candidates, and why?

ECS/Fargate is the initial candidate for running separate API/scheduler/worker services without operating Kubernetes. Aurora/RDS PostgreSQL preserves the PostgreSQL correctness model. RDS Proxy may help connection concentration; S3 may hold large payloads; Secrets Manager/SSM and IAM task roles handle credentials. These are candidates to validate, not current deployed capabilities.

### What does good low-level design mean in Forge?

Each component has one responsibility and an explicit invariant. Domain values are immutable and precisely typed, state transitions are centralized, dependencies point inward, and resources have clear owners. Async work uses bounded structured concurrency, and time/randomness are injectable for deterministic tests. We prefer the smallest sufficient design over pattern-heavy abstractions. See `docs/architecture/low-level-design.md`.

### Why use immutable definitions and a separate execution plan?

A published workflow definition should not change while an execution uses it. The compiler validates once and produces a plan containing dependency indexes and deterministic ordering. The executor can then rely on a valid plan instead of repeatedly validating or mutating the graph. This separates graph semantics from scheduling/execution concerns.

### Why avoid a generic repository/interface for every class?

An abstraction is useful only when it isolates a real boundary or enables meaningful alternative behavior. One interface per class adds indirection without improving correctness. Forge introduces ports at application/infrastructure boundaries where persistence, claiming, clocks, or providers need controlled implementations and deterministic fakes.

### Why Kahn's algorithm for the DAG compiler?

Kahn's algorithm tracks each task's remaining dependency count. Root tasks enter a ready heap; removing a task decrements its dependents, and a task becomes ready only at zero. If fewer than all tasks are emitted, a cycle remains. The heap gives deterministic task-key tie-breaking. Complexity is `O((V + E) log V)` with the heap; a plain queue is `O(V + E)` but does not provide stable key ordering.

### Why compile before executing?

Compilation validates the entire graph before side effects can occur and precomputes dependency/dependent indexes. The executor then consumes an immutable valid plan rather than mixing graph validation with concurrent execution. This makes failures easier to localize and gives us a stable boundary for later persistence.

### Why does TaskContext contain only direct dependency outputs?

A task should declare the data it needs through graph edges. Passing every upstream result would hide data dependencies and make replay/persistence contracts less clear. Direct-parent outputs make data flow explicit; a task needing a transitive result should declare that dependency or receive it through a parent's output.

### Why does the executor use one scheduler loop if tasks run concurrently?

Concurrency and state ownership are different concerns. Handler coroutines run concurrently inside a bounded `TaskGroup`, but only the scheduler loop updates remaining-parent counts, readiness, and results. This prevents two workers from claiming the same in-memory task or racing while unlocking a join. Distributed workers later require database-backed atomic claims instead of this process-local guarantee.

### How does a join know all parents completed?

The compiler gives each task a dependency count. The scheduler decrements a child's count only after a parent returns `SUCCEEDED`. The child enters the ready queue exactly when the count reaches zero. Its `TaskContext` then contains outputs from all direct parents.

### What happens when one branch fails?

The failed task gets a `FAILED` result. The scheduler traverses its descendants and marks them `BLOCKED`, so they never invoke handlers. Independent ready/running branches continue to completion. The overall execution is `FAILED` unless every task succeeds. M1 has no retry, cancellation, durability, or recovery.

### Why use TaskGroup instead of create_task everywhere?

`TaskGroup` provides structured lifetime management: the executor does not finish until all spawned handler coroutines finish, and unexpected infrastructure exceptions propagate with cleanup. The scheduler separately caps active handlers with `max_concurrency` to bound resource use.

### Why store both a JSON definition and normalized workflow task rows?

The JSON document is the canonical immutable version used for hashing and reproducibility. Task rows provide stable relational identities for future task executions and foreign keys. Dependencies remain JSON initially to avoid premature normalization; query evidence can justify a later dependency table through migration and ADR.

### How does concurrent version publication avoid duplicate version numbers?

The repository locks the parent workflow row with `SELECT ... FOR UPDATE`, then reads the maximum version and inserts the next one in the same transaction. Concurrent publishers for that workflow serialize on the parent lock. The unique `(workflow_id, version)` constraint is the final database guard.

### Why enforce immutability with database triggers as well as application design?

Application code can contain mistakes or bypass the intended service. PostgreSQL update/delete triggers make published version/task mutation fail at the authoritative boundary. This protects historical executions regardless of which application path attempted the write.

### What is the difference between canonical JSON and a normal JSON dump?

Canonical serialization uses stable key ordering and compact separators so semantically identical definitions produce identical bytes and SHA-256 hashes. Task list order remains meaningful input and is not silently sorted; deterministic topological order belongs to the compiled plan.

## Milestone learning log

Add a short entry after each milestone:

### Sprint 0 — engineering foundation

- **Problem:** Make changes reproducible and testable before distributed semantics obscure failures.
- **Decision:** uv/Hatchling/Ruff/mypy/pytest, real PostgreSQL, Compose, GitHub Actions, one non-root image.
- **Main trade-off:** Initial tooling effort in exchange for consistent evidence and deployment structure.
- **Evidence:** See `PROJECT_STATE.md`; update after every validation run.
- **Next concept:** Deterministic DAG validation and dependency-aware async execution in M1.
