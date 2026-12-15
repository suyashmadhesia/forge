# Forge Execution Semantics

**Status:** Baseline contract; runtime behavior is not implemented yet.

## Guarantees

- Workflows are immutable, versioned DAGs; executions pin one version.
- A task becomes eligible only after all dependencies commit `SUCCEEDED`.
- Task execution is at least once. Arbitrary external side effects are not exactly once.
- Claim, ownership/fencing changes, attempt increment, and attempt creation are atomic.
- A handler starts only after its claim commits.
- Result commits require current worker identity, fencing token, task state, and valid lease.
- Attempts and events are append-only from the application perspective.
- Recovery occurs at task/checkpoint boundaries, not arbitrary Python instructions.
- Cancellation is cooperative and cannot undo external effects.

## Execution states

`PENDING`, `RUNNING`, `CANCELLING`, and terminal `COMPLETED`, `FAILED`, `CANCELLED`, `TIMED_OUT`.

## Task states

`BLOCKED -> READY -> QUEUED -> RUNNING -> SUCCEEDED`

`RUNNING` may enter `RETRY_WAIT`, `FAILED`, `TIMED_OUT`, or `CANCELLED` under the documented policy. Due `RETRY_WAIT` tasks return to `QUEUED`. Only due `QUEUED` tasks are claimable.

## Failure propagation

A terminal failed task blocks descendants. Initially, independent running branches settle according to cancellation policy; the workflow is marked failed after state reconciliation. Exact implementation and tests arrive in M1/M2.

## External side effects

Handlers receive a stable idempotency context based on workspace, execution, and task key. A crash after an external operation but before Forge's result commit can repeat that operation. Provider idempotency, conditional writes, or application reconciliation are required to control duplicates.

## Current evidence

Sprint 0 validates packaging and PostgreSQL connectivity only. None of the execution behaviors above is implemented or claimed as tested yet. See `PROJECT_STATE.md` for current evidence.
