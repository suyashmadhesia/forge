"""Guarded task checkpoint persistence."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.infrastructure.database.models import CheckpointModel, TaskExecutionModel


class CheckpointManager:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(
        self,
        task_execution_id: uuid.UUID,
        attempt_id: uuid.UUID,
        worker_id: uuid.UUID,
        fencing_token: int,
        checkpoint_number: int,
        payload: dict[str, Any],
    ) -> None:
        if checkpoint_number < 1:
            raise ValueError("checkpoint_number must be at least 1")
        owned = await self._session.scalar(
            select(TaskExecutionModel.id).where(
                TaskExecutionModel.id == task_execution_id,
                TaskExecutionModel.status == "RUNNING",
                TaskExecutionModel.lease_owner == worker_id,
                TaskExecutionModel.fencing_token == fencing_token,
            )
        )
        if owned is None:
            raise PermissionError("stale worker cannot write checkpoint")
        self._session.add(
            CheckpointModel(
                id=uuid.uuid4(),
                task_execution_id=task_execution_id,
                attempt_id=attempt_id,
                checkpoint_number=checkpoint_number,
                payload=payload,
            )
        )
        await self._session.flush()

    async def latest(self, task_execution_id: uuid.UUID) -> CheckpointModel | None:
        return await self._session.scalar(
            select(CheckpointModel)
            .where(CheckpointModel.task_execution_id == task_execution_id)
            .order_by(CheckpointModel.checkpoint_number.desc())
            .limit(1)
        )
