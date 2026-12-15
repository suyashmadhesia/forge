# Forge Low-Level Design Principles

**Status:** Binding implementation guidance  
**Applies to:** All Python runtime, SDK, application, adapter, and test code  
**Purpose:** Preserve correctness and make Forge understandable, testable, and defensible in design reviews and interviews.

These principles complement `AGENTS.md`. They are pragmatic constraints, not a request to maximize patterns, classes, or abstraction layers.

## 1. Design around invariants

Before writing a class or function, identify the rule it must preserve.

Examples:

- A compiler never returns a plan for a cyclic graph.
- A dependent task is never ready before all parents succeed.
- An attempt number identifies one committed claim.
- A stale fencing token never commits a result.

Put the invariant near the code that enforces it and test it at the same boundary. Do not distribute one invariant across unrelated helpers where no component can guarantee it.

## 2. High cohesion, low coupling

A module should have one clear reason to change.

- DAG validation changes when graph rules change.
- State transitions change when lifecycle semantics change.
- Repositories change when persistence/query implementation changes.
- API schemas change when HTTP contracts change.
- Provider adapters change when provider APIs change.

Do not create god objects such as `WorkflowManager` that compile, persist, schedule, execute, and expose HTTP. Do not pass a database session, FastAPI request, or provider client into domain objects.

## 3. Make dependencies explicit

- Pass required collaborators through constructors or narrow function parameters.
- Prefer composition over inheritance; inheritance is reserved for genuine substitutable domain types.
- Depend on narrow protocols at application boundaries, not concrete infrastructure.
- Avoid global mutable state, hidden service locators, monkey patching, and circular imports.
- Keep framework-specific types at the adapter/composition boundary.

A protocol needs a concrete use case and at least one meaningful alternative implementation, such as a real adapter and a deterministic fake. Do not create one interface per class speculatively.

## 4. Use precise domain types

- Use frozen dataclasses or equivalent immutable value objects for definitions, policies, claims, and results where mutation is not required.
- Use enums for finite states and error codes, not arbitrary strings.
- Use `NewType`, value objects, or distinct dataclasses for identifiers when confusion is plausible.
- Keep valid/invalid states unrepresentable where practical: non-empty tuples for required collections, validated policy objects, and explicit terminal result types.
- Avoid mutable default arguments, loosely shaped dictionaries, boolean flag combinations, and `Any` at public boundaries.
- Use `Mapping`/`Sequence` for read-only inputs and copy mutable data at trust boundaries when necessary.

Serialization schemas and persistence models are not automatically domain entities. Translate explicitly at boundaries.

## 5. Centralize state transitions

State changes must go through named transition functions or a dedicated state machine.

A transition should:

1. Identify the expected current state.
2. Validate the event/command and ownership where applicable.
3. Return the new state and resulting domain effects, or raise a specific domain error.
4. Leave persistence/notification side effects to the coordinating application service.

Do not assign `task.status = ...` from arbitrary routes, workers, or repositories. Database guards must repeat critical concurrency checks because application checks alone are not sufficient.

## 6. Functions and error handling

- Prefer small functions with one level of abstraction and descriptive names.
- Return values instead of mutating inputs unless mutation is the function's explicit purpose.
- Validate untrusted input at the boundary; use domain assertions only for programmer errors.
- Raise specific domain exceptions with stable codes and safe structured context.
- Catch only exceptions that can be handled meaningfully. Never use bare `except`, suppress failures silently, or convert all errors into a generic success-like result.
- Preserve exception chaining with `raise ... from ...` at translation boundaries.
- Do not leak credentials, payloads, prompts, SQL parameters, or provider responses into errors/logs.
- Distinguish retryable, deterministic, ownership-loss, cancellation, timeout, and validation failures.

A result object is appropriate for expected task outcomes; exceptions are appropriate for invalid operations and infrastructure failures. Do not encode every outcome as both an exception and a result without a reason.

## 7. Async, concurrency, and resource ownership

- Use structured concurrency (`asyncio.TaskGroup` or equivalent) rather than untracked `create_task` calls.
- Bound concurrency with explicit semaphores/pools and bound queues/backpressure.
- Make cancellation propagation deliberate; cleanup belongs in `finally` or async context managers.
- Never block the event loop with synchronous I/O or CPU-heavy work.
- Inject clocks, random sources, and ID generators where deterministic tests are required.
- Use database time for distributed lease/deadline decisions.
- A component that opens a pool, connection, file, or client must have a clear shutdown owner.
- Acquire resources late, hold transactions for the shortest correct duration, and release them in `finally`/context managers.
- Do not use sleeps to prove concurrency. Use barriers/events and controlled scheduling.

## 8. Transactions and side effects

Application services own use-case transaction boundaries; repositories implement persistence operations without secretly starting unrelated transactions.

Keep external side effects outside database transactions. Record intent/outbox state atomically with the authoritative transition, then publish separately with idempotent consumers.

Every retried command needs defined duplicate behavior. Every result commit needs ownership/fencing validation in the durable runtime.

## 9. Performance without obscurity

- Start with simple algorithms and state their complexity. Kahn topological sort is `O(V + E)`.
- Avoid N+1 queries, unbounded result sets, per-request connections, and unbounded event/payload growth by design.
- Paginate and stream large results where appropriate.
- Optimize from profiles/query plans/benchmarks, not intuition.
- A faster path must preserve the same invariant tests as the simple path.

## 10. M1 design target

The first milestone should contain a small number of focused components:

| Component | Responsibility | Design constraint |
|---|---|---|
| `TaskDefinition` | Immutable task key, handler reference, dependencies | Validated at construction/boundary |
| `WorkflowDefinition` | Immutable named collection of tasks | No persistence/framework types |
| `WorkflowCompiler` | Validate graph and produce an immutable execution plan | Pure and deterministic |
| `ExecutionPlan` | Topological order, dependency/reverse indexes, initial ready set | Cannot represent an invalid compiled graph |
| `TaskContext` | Explicit execution input and dependency outputs | Narrow public handler contract |
| `InMemoryExecutor` | Run ready handlers with bounded structured concurrency | No durability claim |
| `ExecutionResult` | Terminal result for every task | Complete and inspectable |
| Domain errors | Specific validation/execution failures | Stable, safe, actionable |

Recommended M1 flow:

```text
WorkflowDefinition
      -> WorkflowCompiler.validate_and_compile()
      -> ExecutionPlan
      -> InMemoryExecutor.execute(plan, context)
      -> ExecutionResult
```

The compiler must finish validation before any handler runs. The executor consumes only a valid plan. Handler context and dependency-output semantics must be ratified under C-01 before implementation.

## 11. Testability and review checklist

Before accepting a non-trivial change, answer:

- [ ] What invariant does this code protect?
- [ ] Is each component's responsibility clear and singular?
- [ ] Are dependencies explicit and pointing inward?
- [ ] Are public inputs/outputs precisely typed?
- [ ] Can invalid states be rejected earlier or made unrepresentable?
- [ ] Are state transitions centralized and concurrency-safe?
- [ ] Are errors specific, safe, and handled at the correct boundary?
- [ ] Are tasks, pools, queues, retries, payloads, and transactions bounded?
- [ ] Can time, randomness, and concurrency be controlled in tests?
- [ ] Is resource ownership and shutdown obvious?
- [ ] Are tests proving behavior rather than restating implementation?
- [ ] Is this the simplest design that satisfies the current milestone?
- [ ] Are new public contracts reflected in `ARCHITECTURE.md` and relevant docs?

## 12. Interview explanation pattern

For any important class/function, explain:

1. **Responsibility:** What it does and deliberately does not do.
2. **Invariant:** What must remain true even under failure/concurrency.
3. **Dependencies:** Why they point in this direction.
4. **Alternatives:** What other designs were considered.
5. **Trade-off:** What complexity or limitation the choice accepts.
6. **Evidence:** Which test or experiment proves the behavior.

Good low-level design is not the number of patterns used. It is the ability to reason about correctness, change, and failure with the smallest clear structure.
