"""Guarded PostgreSQL scheduling and result transactions for the M2 runner."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.application.scheduler_service import ClaimedTask
from forge.core.errors import ErrorCode, ForgeError
from forge.infrastructure.database.models import (
    CheckpointModel,
    ExecutionEventModel,
    ExecutionModel,
    OutboxEventModel,
    TaskAttemptModel,
    TaskExecutionModel,
    WorkerModel,
    WorkflowTaskModel,
)


class SqlAlchemySchedulerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def claim_next(self, worker_id: uuid.UUID, lease_seconds: int = 30) -> ClaimedTask | None:
        worker = await self._session.get(WorkerModel, worker_id)
        if worker is None or worker.status != "ACTIVE":
            return None
        candidate = await self._session.scalar(
            select(TaskExecutionModel.id)
            .where(
                TaskExecutionModel.status.in_(("READY", "QUEUED", "RETRY_WAIT")),
                TaskExecutionModel.available_at <= func.now(),
            )
            .order_by(TaskExecutionModel.available_at, TaskExecutionModel.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if candidate is None:
            return None
        task = await self._session.scalar(
            select(TaskExecutionModel).where(TaskExecutionModel.id == candidate)
        )
        if task is None:
            return None
        task.status = "RUNNING"
        task.attempt_count += 1
        task.fencing_token += 1
        task.lease_owner = worker_id
        task.lease_expires_at = func.now() + func.make_interval(0, 0, 0, 0, 0, 0, lease_seconds)
        attempt = TaskAttemptModel(
            id=uuid.uuid4(),
            task_execution_id=task.id,
            worker_id=worker_id,
            attempt_number=task.attempt_count,
            fencing_token=task.fencing_token,
            status="RUNNING",
        )
        self._session.add(attempt)
        execution = await self._session.scalar(
            select(ExecutionModel).where(ExecutionModel.id == task.execution_id)
        )
        if execution is None or execution.status not in ("PENDING", "RUNNING"):
            raise ForgeError(
                ErrorCode.EXECUTION_NOT_FOUND, "Execution is not accepting task claims"
            )
        execution.status = "RUNNING"
        if execution.started_at is None:
            execution.started_at = func.now()
        definition = await self._session.scalar(
            select(WorkflowTaskModel).where(WorkflowTaskModel.id == task.workflow_task_id)
        )
        if definition is None:
            raise RuntimeError("claimed task has no immutable definition")
        dependency_outputs = await self._dependency_outputs(
            task.execution_id, definition.dependencies
        )
        checkpoint = await self._session.scalar(
            select(CheckpointModel)
            .where(CheckpointModel.task_execution_id == task.id)
            .order_by(CheckpointModel.checkpoint_number.desc())
            .limit(1)
        )
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=task.execution_id,
                task_execution_id=task.id,
                event_type="TASK_STARTED",
                payload={"task_key": definition.task_key, "attempt": task.attempt_count},
            )
        )
        await self._session.flush()
        return ClaimedTask(
            id=task.id,
            attempt_id=attempt.id,
            worker_id=worker_id,
            fencing_token=task.fencing_token,
            execution_id=task.execution_id,
            task_key=definition.task_key,
            handler_name=definition.handler_name,
            input=execution.input,
            dependency_outputs=dependency_outputs,
            timeout_seconds=definition.timeout_seconds,
            checkpoint=checkpoint.payload if checkpoint is not None else None,
            idempotency_key=f"{execution.workspace_id}:{execution.id}:{definition.task_key}",
        )

    async def complete(
        self,
        task_execution_id: uuid.UUID,
        worker_id: uuid.UUID,
        fencing_token: int,
        output: Any,
        error: dict[str, Any] | None,
    ) -> None:
        task = await self._session.scalar(
            select(TaskExecutionModel).where(
                TaskExecutionModel.id == task_execution_id,
                TaskExecutionModel.status == "RUNNING",
                TaskExecutionModel.lease_owner == worker_id,
                TaskExecutionModel.fencing_token == fencing_token,
                TaskExecutionModel.lease_expires_at > func.now(),
            )
        )
        if task is None:
            raise ForgeError(ErrorCode.STALE_WORKER, "Worker no longer owns a valid task lease")
        attempt = await self._session.scalar(
            select(TaskAttemptModel).where(
                TaskAttemptModel.task_execution_id == task_execution_id,
                TaskAttemptModel.worker_id == worker_id,
                TaskAttemptModel.fencing_token == fencing_token,
                TaskAttemptModel.status == "RUNNING",
            )
        )
        if attempt is None:
            raise ForgeError(ErrorCode.STALE_WORKER, "Task attempt is not currently owned")
        execution = await self._session.scalar(
            select(ExecutionModel).where(ExecutionModel.id == task.execution_id).with_for_update()
        )
        if execution is None or execution.status not in ("PENDING", "RUNNING", "CANCELLING"):
            return
        definition = await self._session.scalar(
            select(WorkflowTaskModel).where(WorkflowTaskModel.id == task.workflow_task_id)
        )
        if definition is None:
            raise RuntimeError("completed task has no immutable definition")

        succeeded = error is None
        timed_out = error is not None and error.get("type") == "TimeoutError"
        task.status = "SUCCEEDED" if succeeded else "TIMED_OUT" if timed_out else "FAILED"
        task.output = output
        task.error = error
        task.completed_at = func.now()
        task.lease_owner = None
        task.lease_expires_at = None
        attempt.status = "SUCCEEDED" if succeeded else "TIMED_OUT" if timed_out else "FAILED"
        attempt.error = error
        attempt.completed_at = func.now()
        event_type = (
            "TASK_SUCCEEDED" if succeeded else "TASK_TIMED_OUT" if timed_out else "TASK_FAILED"
        )
        payload = {"task_key": definition.task_key, "error": error}
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=execution.id,
                task_execution_id=task.id,
                event_type=event_type,
                payload=payload,
            )
        )
        self._session.add(
            OutboxEventModel(
                id=uuid.uuid4(),
                aggregate_id=execution.id,
                event_type=event_type,
                payload=payload,
            )
        )
        if succeeded:
            await self._unlock_ready_children(task.execution_id)
        else:
            await self._block_descendants(
                task.execution_id, definition.task_key, definition.task_key
            )
        await self._reconcile(execution)
        await self._session.flush()

    async def renew_lease(
        self,
        task_execution_id: uuid.UUID,
        worker_id: uuid.UUID,
        fencing_token: int,
        lease_seconds: int = 30,
    ) -> bool:
        task = await self._session.scalar(
            select(TaskExecutionModel).where(
                TaskExecutionModel.id == task_execution_id,
                TaskExecutionModel.status == "RUNNING",
                TaskExecutionModel.lease_owner == worker_id,
                TaskExecutionModel.fencing_token == fencing_token,
                TaskExecutionModel.lease_expires_at > func.now(),
            )
        )
        if task is None:
            return False
        task.lease_expires_at = func.now() + func.make_interval(0, 0, 0, 0, 0, 0, lease_seconds)
        return True

    async def _dependency_outputs(
        self, execution_id: uuid.UUID, dependencies: list[str]
    ) -> dict[str, Any]:
        rows = await self._session.execute(
            select(WorkflowTaskModel.task_key, TaskExecutionModel.output)
            .join(TaskExecutionModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                WorkflowTaskModel.task_key.in_(dependencies),
                TaskExecutionModel.status == "SUCCEEDED",
            )
        )
        return {str(key): output for key, output in rows}

    async def _unlock_ready_children(self, execution_id: uuid.UUID) -> None:
        rows = await self._session.execute(
            select(TaskExecutionModel, WorkflowTaskModel)
            .join(WorkflowTaskModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status == "BLOCKED",
            )
        )
        for child, definition in rows:
            remaining = await self._session.scalar(
                select(func.count())
                .select_from(WorkflowTaskModel)
                .join(TaskExecutionModel)
                .where(
                    TaskExecutionModel.execution_id == execution_id,
                    WorkflowTaskModel.task_key.in_(definition.dependencies),
                    TaskExecutionModel.status != "SUCCEEDED",
                )
            )
            if remaining == 0:
                child.status = "READY"

    async def _block_descendants(
        self, execution_id: uuid.UUID, failed_key: str, ancestor: str
    ) -> None:
        rows = await self._session.execute(
            select(TaskExecutionModel, WorkflowTaskModel)
            .join(WorkflowTaskModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status.in_(("BLOCKED", "READY", "QUEUED")),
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
                task.error = {"code": "BLOCKED_BY_FAILED_ANCESTOR", "ancestor": ancestor}
                blocked.add(definition.task_key)
                changed = True

    async def _reconcile(self, execution: ExecutionModel) -> None:
        statuses = list(
            await self._session.scalars(
                select(TaskExecutionModel.status).where(
                    TaskExecutionModel.execution_id == execution.id
                )
            )
        )
        if any(status in ("READY", "QUEUED", "RUNNING") for status in statuses):
            return
        if execution.status == "CANCELLING":
            execution.status = "CANCELLED"
        elif all(status == "SUCCEEDED" for status in statuses):
            execution.status = "COMPLETED"
            execution.output = await self._leaf_outputs(execution.id)
        elif any(status == "TIMED_OUT" for status in statuses):
            execution.status = "TIMED_OUT"
            execution.error = {"code": "TASK_EXECUTION_TIMED_OUT"}
        elif any(status == "FAILED" for status in statuses):
            execution.status = "FAILED"
            execution.error = {"code": "TASK_EXECUTION_FAILED"}
        else:
            return
        execution.completed_at = func.now()
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=execution.id,
                event_type=f"EXECUTION_{execution.status}",
                payload={},
            )
        )

    async def _leaf_outputs(self, execution_id: uuid.UUID) -> dict[str, Any]:
        rows = await self._session.execute(
            select(WorkflowTaskModel.task_key, TaskExecutionModel.output)
            .join(TaskExecutionModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status == "SUCCEEDED",
            )
        )
        outputs = {str(key): output for key, output in rows}
        dependency_lists = await self._session.scalars(
            select(WorkflowTaskModel.dependencies)
            .join(TaskExecutionModel)
            .where(TaskExecutionModel.execution_id == execution_id)
        )
        flattened = {dependency for dependencies in dependency_lists for dependency in dependencies}
        return {key: value for key, value in outputs.items() if key not in flattened}
