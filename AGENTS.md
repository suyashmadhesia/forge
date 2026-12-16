# FORGE Project Guardrails

This file is the repository's persistent contributor and AI-agent contract. Read it before planning or changing code. It applies to the entire repository unless a more specific nested `AGENTS.md` explicitly narrows a rule without weakening these correctness, security, or delivery requirements.

## 1. Read first

1. `AGENTS.md` — binding workflow and guardrails.
2. `PROJECT_STATE.md` — current progress, validation evidence, blockers, and exact resume point.
3. `ARCHITECTURE.md` — concise living map of current and planned code.
4. `BACKEND_IMPLEMENTATION_PLAN.md` — sprint sequence, acceptance gates, and rationale.
5. `docs/architecture/low-level-design.md` — binding class/function, typing, error, concurrency, and resource-ownership principles.
6. Relevant files under `docs/decisions/` and other `docs/architecture/` documents.
7. Current implementation and tests. Roadmaps describe intent, not completed behavior.

Do not reread the source PDFs for routine work when these maintained documents answer the question. If documents conflict, stop and resolve the conflict explicitly; never silently change a guarantee.

## 2. Product goal and current phase

Forge is a Python-first, PostgreSQL-backed durable runtime for versioned DAG workflows and optional AI-agent workloads. It provides dependency-aware scheduling, distributed workers, durable history, leases/fencing, retries, idempotency hooks, recovery, and observability.

- **Delivery order:** Backend first; frontend starts only after the backend handoff gates pass.
- **Current milestone:** M2 — durable execution and PostgreSQL persistence.
- **Next implementation step:** M7 reproducible performance, contention, scaling, and recovery experiments.
- **Current implementation status:** M1/M2 runtime, M3 ownership, M4 recovery/reliability, M5 OpenAI adapter, and M6 OpenTelemetry/Prometheus/Grafana observability implemented and locally validated; production hardening remains.
- **Capacity:** Approximately 30 hours per week; milestone gates, not dates, determine completion.
- **Learning goal:** The project owner is building Forge to learn distributed-systems engineering and to showcase it in interviews. Explain structure, decision drivers, alternatives, trade-offs, invariants, and failure modes—not just implementation steps. Keep `docs/learning/INTERVIEW_GUIDE.md` grounded in actual behavior and update it each milestone.
- **Production direction:** AWS deployment is planned. The initial production capacity target is 1,000 new DAG executions/second; millions of active DAG executions and 10,000 new DAG executions/second are long-term research goals. None is validated. Preserve horizontal process/data boundaries, bounded resource usage, backpressure, and idempotent protocols. Redis/Kafka/brokers, partitioning, and sharding require workload evidence and ADRs. See ADR-0014.
- **Final backend documentation gate:** Before frontend handoff, create a complete verified system guide explaining architecture, modules/classes, execution and failure flows, APIs, data/transactions, deployment, scaling, operations, and interview rationale. Do not mark the backend complete without it.

Update this section whenever the active milestone or implementation status changes.

## 3. Non-negotiable execution guarantees

1. Execution is **at least once**. Never claim exactly-once arbitrary external side effects.
2. PostgreSQL is authoritative. Redis/brokers must never become hidden correctness dependencies.
3. A task becomes eligible only after every dependency has committed `SUCCEEDED`.
4. A worker must not execute a handler before its claim transaction commits.
5. Claim, lease/fencing update, attempt increment, and attempt creation are atomic.
6. Every durable result commit validates current worker ownership, fencing token, task state, and lease validity.
7. A stale worker must not commit or renew after losing ownership.
8. Attempts and execution events are append-only from the application perspective.
9. Published workflow versions are immutable; every execution pins one version.
10. Terminal states never return to active states through normal transitions. Retry/replay creates a new execution where required.
11. Recovery occurs at task/checkpoint boundaries, not arbitrary Python instructions.
12. Cancellation is cooperative and cannot undo external side effects.
13. Related state, attempt, event, outbox, and dependency changes use the documented transaction boundaries.
14. Every workspace-scoped operation enforces authorization at API/application and repository boundaries; IDs are not authorization.

## 4. Architecture boundaries

- `forge/core`: pure domain behavior. No FastAPI, SQLAlchemy, Redis, OpenTelemetry SDK, or AI-provider SDK imports.
- `forge/application`: use cases, ports, and transaction coordination.
- `forge/infrastructure`: PostgreSQL, queue, and telemetry adapters.
- `forge/runtime`: worker execution, heartbeat, and lease management.
- `forge/recovery`: retry, recovery, and checkpoint behavior.
- `forge/ai`: optional provider/tool/context layer; core never depends on it.
- `apps/*`: API, scheduler, and worker entrypoints and dependency wiring only.
- No business logic in FastAPI routes and no SQLAlchemy sessions in domain entities.
- Use async for I/O-bound work; never run blocking work directly on the event loop.
- Bound database pools, task concurrency, queues, payloads, retries, and recovery batches. Configure acquisition/command timeouts and close pools during process shutdown. Never create unbounded per-request connections or tasks.
- Keep a modular monolith with a few process types. Do not create microservices or speculative interfaces without evidence and an ADR.
- Create directories only when implementing real behavior; do not scaffold empty future modules.

## 5. Docker delivery contract

- Build **one versioned Forge OCI image** containing the application and all supported process entrypoints.
- Run separate containers from that image for `api`, `scheduler`, `worker`, and the one-shot `migrate` command. Do not run the production process fleet as an unmanaged collection inside one container.
- PostgreSQL remains a separate container using its own image. Optional telemetry services also use separate containers/images.
- Docker Compose is the initial local and production-like orchestration mechanism. All application services, migrations, integration tests, and operational tooling must have a documented containerized path.
- The same immutable image digest is promoted across environments; configuration and secrets are injected, never baked into the image.
- Containers run as a non-root user, include health/readiness behavior, support graceful shutdown/drain, and never require host-local state for correctness.
- A single image is the Forge release artifact; a Compose deployment is multiple containers, not a single all-in-one container. An optional all-in-one demo may be considered later only if it preserves the same correctness semantics.

## 6. Required change workflow

For every non-trivial change:

1. State the problem, expected behavior, milestone, and acceptance criteria.
2. Identify affected invariants, interfaces, schema/API compatibility, security, and failure modes.
3. Check `ARCHITECTURE.md`, `docs/architecture/low-level-design.md`, and relevant ADRs. Record a decision before changing a guarantee or boundary.
4. Identify the component's single responsibility, precise public types, invariant, error model, resource owner, and simplest sufficient design. Avoid god objects, hidden mutable globals, speculative interfaces, and unnecessary inheritance.
5. Add or update focused tests first where practical.
6. Implement the smallest complete vertical change; do not jump ahead to later milestone features.
7. Run formatting, linting, type checks, unit tests, and relevant real-PostgreSQL integration/concurrency/failure tests.
8. Update `ARCHITECTURE.md` in the same change whenever a module, public contract, state, dependency, process, or implementation status changes.
9. Update the plan, execution docs, and ADRs when actual behavior or decisions change.
10. Update `PROJECT_STATE.md` at the end of each work session, before a known context reset, and whenever a milestone gate changes. Record actual completion, validation results, blockers, and the next concrete action.
11. Report commands run, results, known limitations, and migration impact. Never report unrun checks as passing.

## 7. Testing and evidence rules

- Use real PostgreSQL for locking, transaction, constraint, and migration behavior; mocks cannot prove these semantics.
- Use barriers/latches and controlled clocks for concurrency, not arbitrary sleeps or timestamp guesses.
- Test all documented crash boundaries before passing M4.
- Use Hypothesis for DAG/state-machine invariants where useful.
- Never weaken or delete a failing invariant test to make a build pass.
- Benchmarks require commit/version, environment, configuration, workload, warm-up, repetitions, raw results, percentiles, errors, and limitations.
- Do not add Redis, Kafka, RabbitMQ, Temporal, Celery, or another workflow engine without an explicit ADR and measured justification.
- Do not claim production readiness, performance, recovery, or security beyond demonstrated evidence.

## 8. Security and data rules

- Never commit secrets or embed them in workflow definitions, prompts, images, or logs.
- Validate untrusted API/model input and enforce payload/context/tool/cost limits.
- Workers run trusted application handlers; do not describe them as sandboxes for hostile code.
- Redact sensitive payloads and avoid full prompt/response logging by default.
- Use least-privilege credentials and bounded retention.
- Public exposure requires authentication, authorization, rate limiting, tenant fairness, deployment/restore evidence, and a threat model.

## 9. ADR triggers

Create or update an ADR for changes to execution guarantees, DAG/version semantics, persistence invariants, queue/claiming, lease/fencing, worker protocol, public API compatibility, tenant/security boundaries, deployment failure domains, or major technologies. Code alone is not architectural approval.

## 10. Definition of done

A task is done only when behavior is implemented, relevant tests pass, concurrency/failure implications are addressed, logs/errors are actionable and redacted, migrations are included where needed, documentation matches reality, and no unsupported claim is introduced.

A milestone is done only when its gate in `BACKEND_IMPLEMENTATION_PLAN.md` passes. If a gate fails, fixing it takes priority over later features.

## 11. Session continuity

These files persist in the repository, but no chat tool can guarantee that every future conversation automatically retains or reads them. Start each new implementation session with:

> Read `AGENTS.md`, `PROJECT_STATE.md`, and `ARCHITECTURE.md`. Check the current milestone in `BACKEND_IMPLEMENTATION_PLAN.md`. Resume from the next unchecked action, treat the guardrails as binding, and before changing code tell me the current milestone, affected invariants, and validation plan. Do not assume planned components are implemented.

Keep these files in version control and configure the IDE/agent to include `AGENTS.md` as workspace instructions where supported. Do not rely on chat history as the source of truth.
