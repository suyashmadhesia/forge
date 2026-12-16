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
- `apps/scheduler/main.py` and `apps/worker/main.py`: process composition roots with signal handling and owned database lifecycle.
- `forge/runtime/worker.py`: registration, heartbeat, bounded polling, and graceful drain.
- `forge/runtime/recovery.py`: bounded expired-lease recovery loop.
- `forge/runtime/handlers.py`: explicit trusted-module handler loading.
- `forge/settings.py`: environment-based process configuration.
- `forge/infrastructure/database/connectivity.py`: asyncpg DSN conversion and real connectivity check.
- `tests/unit`: deterministic checks without infrastructure.
- `tests/integration`: real PostgreSQL driver checks.
- `Dockerfile`: one non-root image; different commands select different processes.
- `compose.yaml`: API, scheduler, worker, and PostgreSQL containers plus an opt-in integration-test container.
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

### What does idempotent execution creation mean here?

A workspace-scoped idempotency key identifies one logical start request. Repeating the same key with the same workflow version and input returns the existing execution instead of creating a duplicate. Reusing that key with different content returns `409 IDEMPOTENCY_CONFLICT`. A partial unique PostgreSQL index enforces uniqueness; application checks provide the friendly comparison/error.

### Why create all task rows before scheduling starts?

The execution and every intended task become durable in one transaction. If creation fails midway, nothing partially commits. Root tasks start `READY` and dependents `BLOCKED`, so a scheduler can later work from authoritative state rather than reconstructing intent from the API request.

### Does durable execution creation mean the workflow is running?

No. It means the intended execution is safely recorded and inspectable. A scheduler must still promote/claim tasks, workers must execute handlers, and guarded result transactions must propagate success/failure. Those are separate milestones and failure boundaries.

### Why are claim and result commit separate transactions?

The handler may perform slow I/O or external side effects. Holding a database transaction and row lock for its entire duration would exhaust connections and block recovery/other work. The claim commits before handler start; the result later commits in a new guarded transaction. M3 adds worker ownership/fencing to make that gap safe across distributed workers.

### Why lock the execution row during result propagation?

Parallel parents can finish concurrently. Locking the execution row serializes their dependency/reconciliation changes so both updates see a consistent task-state set. This is a simple M2 correctness choice; benchmarks can later justify a less coarse propagation design if contention appears.

### Why is the M2 scheduler still not a distributed worker system?

It uses PostgreSQL eligibility and row locks, but has no registered worker identity, attempt table, lease expiry, fencing token validation, heartbeat, or recovery manager. A crashed runner can leave a task `RUNNING`. M3/M4 add those protocols rather than pretending the development runner is production recovery.

### What is the difference between an attempt count and a fencing token?

Attempt count records how many committed claims created attempt history. Fencing token is the ownership generation checked during renewal/result commit. They often increment together, but they answer different questions: history versus current ownership authority.

### Why must claim and attempt creation be atomic?

If a task becomes `RUNNING` without an attempt, history cannot explain who owns it or which token may commit. If an attempt exists without the task ownership update, a worker might execute without current authority. One transaction ensures both exist or neither does.

### Why does a stale worker fail even if its handler succeeded?

A paused/partitioned worker may finish after another worker reclaimed the task. Its old worker ID/token no longer represents current ownership, so accepting its result could overwrite a newer attempt. Forge rejects the commit; external side effects still require independent idempotency/fencing.

### Why is lease expiry checked in SQL rather than Python?

The authoritative ownership state and database time must be evaluated together at commit. A Python object can be stale by the time it is checked. SQL predicates ensure the current row still has matching owner/token/state and an unexpired lease before the transaction mutates it.

### Why separate worker heartbeats from task lease renewal?

The worker heartbeat says the process is registered and responsive. A task lease says one worker owns one specific task attempt. They have different scopes and failure implications, so the process heartbeats independently while each running attempt renews with its worker ID and fencing token.

### What does graceful worker drain guarantee?

SIGINT/SIGTERM stops new polling, lets the current bounded batch finish, and then marks the worker `DRAINING`. It does not forcibly cancel arbitrary handlers or undo external side effects. A hard kill still relies on lease expiry, recovery, and fencing.

### Why use explicit handler modules instead of importing names from workflow definitions?

Workflow definitions are durable data and may come from API callers. Importing arbitrary paths from them would turn data into code-loading authority. Operators configure trusted modules at deployment, and each module exposes an explicit handler mapping. This is not a sandbox for hostile handlers.

### Why use LangChain only for the OpenAI provider?

LangChain provides a consistent async chat-model interface, structured-output support, timeout/retry configuration, and usage metadata. Forge keeps a small internal `ModelProvider` protocol so task handlers do not depend directly on LangChain types. The only concrete provider is currently OpenAI through `langchain-openai`; no other provider is implied.

### Why keep AI outside the scheduler/core?

Model calls are task workloads, not dependency/ownership primitives. Keeping LangChain in `forge/ai/providers` preserves the same DAG, claim, lease, retry, and result semantics for AI and non-AI tasks and prevents provider SDK coupling in the domain model.

### What AI controls are currently implemented?

OpenAI async text/structured output, timeout/retry configuration, prompt character budgets, tool permission metadata, and normalized token usage. Real API calls are opt-in with `OPENAI_API_KEY`; tests use fakes and do not claim provider availability, cost accuracy, streaming, or production AI safety certification.

### Why does an interrupted AI stream retry from a new attempt?

Provider stream position is not a durable Forge checkpoint. Committing partial text as success would corrupt task output, while resuming at a token offset is not a portable provider contract. Forge reports interruption progress for diagnosis, then uses normal lease recovery and a new fencing token. Repeated provider calls and cost remain possible under at-least-once execution.

### Why record AI usage in execution events?

Token counts and estimated costs are operational history, not scheduler state. Writing usage events with the guarded task result keeps them consistent with the successful attempt; execution reconciliation aggregates successful task envelopes. Unknown costs remain incomplete rather than being presented as zero.

### Why separate queue age from worker capacity?

Queue age measures how long work waits; active/configured capacity explains whether workers are saturated. Together they provide a better scaling signal than CPU alone. They do not remove the need to watch PostgreSQL pool and contention limits.

### Why OpenTelemetry, Prometheus, and Grafana together?

They solve different problems. OpenTelemetry standardizes traces and context propagation, Prometheus stores/queries numeric metrics, and Grafana visualizes those metrics. Structured logs provide event detail. The OTLP collector decouples Forge from a specific trace backend, so local debug export can later become Tempo, Jaeger, or an AWS-supported backend without changing domain code.

### Why not use execution IDs as Prometheus labels?

Each execution creates a new label value, causing unbounded time-series growth and memory/storage pressure. Execution/task/attempt IDs belong in logs and traces for correlation. Prometheus labels stay bounded to values such as outcome, route, method, and provider.

### Does observability make execution correct?

No. Telemetry explains behavior but must not become a correctness dependency. Claims, leases, fencing, transactions, and recovery must work if the collector or dashboard is unavailable. Metrics/traces are evidence around those guarantees, not replacements for them.

## Milestone learning log

Add a short entry after each milestone:

### Sprint 0 — engineering foundation

- **Problem:** Make changes reproducible and testable before distributed semantics obscure failures.
- **Decision:** uv/Hatchling/Ruff/mypy/pytest, real PostgreSQL, Compose, GitHub Actions, one non-root image.
- **Main trade-off:** Initial tooling effort in exchange for consistent evidence and deployment structure.
- **Evidence:** See `PROJECT_STATE.md`; update after every validation run.
- **Next concept:** Deterministic DAG validation and dependency-aware async execution in M1.
