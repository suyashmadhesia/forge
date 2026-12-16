# Forge Failure and Recovery Guide

**Status:** M4 implemented and locally validated; production/AWS failure drills remain release hardening.

## Ownership and recovery flow

1. A worker atomically claims a task, receives a lease/fencing token, and creates an attempt.
2. The handler starts only after claim commit.
3. The runner renews the lease while the handler is active.
4. Result commit requires current worker/token/state/unexpired lease and running attempt.
5. If the lease expires, recovery locks and re-reads the task, marks the running attempt `INTERRUPTED`, clears ownership, and applies `max_attempts`.
6. Remaining attempts produce `RETRY_WAIT` with bounded exponential backoff. Due tasks can be claimed with a higher fencing token.
7. Exhausted attempts become `FAILED`; descendants are blocked. The execution fails only after all independent active work, including `RETRY_WAIT`, has settled.

## Cancellation

`POST /api/v1/executions/{id}/cancel` records `CANCELLING` and cancels non-running tasks. If no attempt is running, the execution immediately becomes `CANCELLED`. If an attempt is running, its guarded completion or expired-lease recovery reconciles the execution to `CANCELLED`. New claims are rejected for inactive executions. Running handlers are not forcibly terminated by this operation, and external side effects cannot be undone.

## Checkpoints

A checkpoint is an application-defined serializable recovery boundary, not a Python stack snapshot. Writes require the exact running attempt, current worker identity and fencing token, and an unexpired lease. Claims load the latest checkpoint into `TaskContext`; handlers also receive a stable `{workspace_id}:{execution_id}:{task_key}` idempotency key.

## Outbox

Task result and recovery transactions write `outbox_events` with their authoritative state changes. `SqlAlchemyOutboxRepository.publish_next()` locks one unpublished event, increments attempts, invokes the publisher, and marks publication only after success. Failed publication rolls back and can be retried. `IdempotentConsumer` demonstrates event-ID deduplication. External broker adapters remain future infrastructure work.

## Crash matrix status

| Boundary | Expected behavior | Current evidence |
|---|---|---|
| Before claim commit | No handler starts; no attempt persists | Inactive-execution claim rollback tested |
| After claim, before handler | Lease expires; attempt interrupts; retry/fail | Expired-lease recovery and new fencing token tested |
| During handler | Renewal stops on process death; recovery applies policy | Expired-lease recovery tested; real process-kill drill remains release hardening |
| After external effect, before result | Handler may repeat; external idempotency required | Stable idempotency context implemented; provider-specific duplicate test pending |
| During result transaction | Transaction rolls back; recovery decides later | Guarded transaction design; injected DB failure drill remains release hardening |
| After state commit, before publication | Outbox remains durable for later publication | Failed publication remains unpublished and retry succeeds |
| During lease renewal | Old lease may expire; stale commit rejected | Stale renewal/commit tested |
| During cancellation | Non-running work cancels; active work cooperates | Immediate and active-attempt cancellation reconciliation tested |

Task execution timeouts are enforced with `asyncio.timeout` and produce `TIMED_OUT` task/attempt/execution states. Workflow-level deadline configuration/enforcement and real AWS process-kill/network-partition drills remain later hardening work; no production recovery certification is claimed.
