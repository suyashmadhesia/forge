"""Cooperative execution cancellation."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.application.execution_service import ExecutionNotFoundError
from forge.infrastructure.database.models import (
    ExecutionEventModel,
    ExecutionModel,
    TaskExecutionModel,
)


class CancellationService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def request(self, workspace_id: uuid.UUID, execution_id: uuid.UUID) -> None:
        execution = await self._session.scalar(
            select(ExecutionModel)
            .where(
                ExecutionModel.id == execution_id,
                ExecutionModel.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        if execution is None:
            raise ExecutionNotFoundError()
        if execution.status in ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"):
            return
        execution.status = "CANCELLING"
        tasks = await self._session.scalars(
            select(TaskExecutionModel).where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status.in_(("BLOCKED", "READY", "QUEUED", "RETRY_WAIT")),
            )
        )
        for task in tasks:
            task.status = "CANCELLED"
            task.completed_at = func.now()
        remaining = await self._session.scalar(
            select(func.count())
            .select_from(TaskExecutionModel)
            .where(
                TaskExecutionModel.execution_id == execution_id,
                TaskExecutionModel.status == "RUNNING",
            )
        )
        if remaining == 0:
            execution.status = "CANCELLED"
            execution.completed_at = func.now()
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=execution_id,
                event_type="CANCELLATION_REQUESTED",
                payload={},
            )
        )
        await self._session.flush()
