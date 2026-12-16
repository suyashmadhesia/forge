"""Atomic expired-lease recovery and retry scheduling."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.infrastructure.database.models import (
    ExecutionEventModel,
    ExecutionModel,
    OutboxEventModel,
    TaskAttemptModel,
    TaskExecutionModel,
    WorkflowTaskModel,
)
from forge.infrastructure.database.repositories.reconciliation import reconcile_execution
from forge.recovery.retry_policy import retry_delay_seconds


class SqlAlchemyRecoveryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def recover_next(self) -> bool:
        task = await self._session.scalar(
            select(TaskExecutionModel)
            .where(
                TaskExecutionModel.status == "RUNNING",
                TaskExecutionModel.lease_expires_at <= func.now(),
            )
            .order_by(TaskExecutionModel.lease_expires_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if task is None:
            return False
        execution = await self._session.scalar(
            select(ExecutionModel).where(ExecutionModel.id == task.execution_id).with_for_update()
        )
        if execution is None or execution.status not in ("PENDING", "RUNNING", "CANCELLING"):
            return False
        definition = await self._session.scalar(
            select(WorkflowTaskModel).where(WorkflowTaskModel.id == task.workflow_task_id)
        )
        if definition is None:
            raise RuntimeError("recovered task has no immutable definition")
        attempt = await self._session.scalar(
            select(TaskAttemptModel).where(
                TaskAttemptModel.task_execution_id == task.id,
                TaskAttemptModel.status == "RUNNING",
            )
        )
        if attempt is not None:
            attempt.status = "INTERRUPTED"
            attempt.error = {"code": "LEASE_EXPIRED"}
            attempt.completed_at = func.now()

        task.lease_owner = None
        task.lease_expires_at = None
        if execution.status == "CANCELLING":
            task.status = "CANCELLED"
            task.completed_at = func.now()
            task.error = {"code": "EXECUTION_CANCELLED"}
            event_type = "TASK_CANCELLED"
        elif task.attempt_count < definition.max_attempts:
            delay = retry_delay_seconds(task.attempt_count)
            task.status = "RETRY_WAIT"
            task.available_at = func.now() + func.make_interval(0, 0, 0, 0, 0, 0, delay)
            task.error = {"code": "LEASE_EXPIRED", "retryable": True}
            event_type = "TASK_RETRY_SCHEDULED"
        else:
            task.status = "FAILED"
            task.completed_at = func.now()
            task.error = {"code": "LEASE_EXPIRED", "retryable": False}
            event_type = "TASK_RECOVERY_EXHAUSTED"
            await self._block_descendants(task.execution_id, definition.task_key)
        await reconcile_execution(self._session, execution)
        payload = {"task_key": definition.task_key, "attempt": task.attempt_count}
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=task.execution_id,
                task_execution_id=task.id,
                event_type=event_type,
                payload=payload,
            )
        )
        self._session.add(
            OutboxEventModel(
                id=uuid.uuid4(),
                aggregate_id=task.execution_id,
                event_type=event_type,
                payload=payload,
            )
        )
        await self._session.flush()
        return True

    async def _block_descendants(self, execution_id: uuid.UUID, failed_key: str) -> None:
        rows = await self._session.execute(
            select(TaskExecutionModel, WorkflowTaskModel)
            .join(WorkflowTaskModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status.in_(("BLOCKED", "READY", "QUEUED", "RETRY_WAIT")),
            )
        )
        blocked = {failed_key}
        changed = True
        while changed:
            changed = False
            for task, definition in rows:
                if task.status == "BLOCKED" or not set(definition.dependencies) & blocked:
                    continue
                task.status = "BLOCKED"
                task.error = {"code": "BLOCKED_BY_FAILED_ANCESTOR", "ancestor": failed_key}
                blocked.add(definition.task_key)
                changed = True
