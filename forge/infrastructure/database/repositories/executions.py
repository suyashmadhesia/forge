"""Transactional SQLAlchemy execution repository."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.application.execution_service import (
    ExecutionEventRecord,
    ExecutionNotFoundError,
    ExecutionRecord,
    IdempotencyConflictError,
    TaskExecutionRecord,
    WorkflowVersionNotFoundError,
)
from forge.infrastructure.database.models import (
    ExecutionEventModel,
    ExecutionModel,
    TaskExecutionModel,
    WorkflowModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)


class SqlAlchemyExecutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def start(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        version: int,
        input: dict[str, Any],
        idempotency_key: str | None,
    ) -> ExecutionRecord:
        if idempotency_key is not None:
            await self._session.execute(
                select(
                    func.pg_advisory_xact_lock(
                        func.hashtextextended(f"{workspace_id}:{idempotency_key}", 0)
                    )
                )
            )
            existing = await self._find_idempotent(workspace_id, idempotency_key)
            if existing is not None:
                if (
                    existing.workflow_id != workflow_id
                    or existing.input != input
                    or await self._version_number(existing.workflow_version_id) != version
                ):
                    raise IdempotencyConflictError()
                return await self.get(workspace_id, existing.id)

        workflow_version = await self._session.scalar(
            select(WorkflowVersionModel)
            .join(WorkflowModel)
            .where(
                WorkflowModel.workspace_id == workspace_id,
                WorkflowVersionModel.workflow_id == workflow_id,
                WorkflowVersionModel.version == version,
            )
        )
        if workflow_version is None:
            raise WorkflowVersionNotFoundError()

        execution = ExecutionModel(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            workflow_id=workflow_id,
            workflow_version_id=workflow_version.id,
            status="PENDING",
            input=input,
            idempotency_key=idempotency_key,
        )
        self._session.add(execution)
        await self._session.flush()

        tasks = list(
            await self._session.scalars(
                select(WorkflowTaskModel)
                .where(WorkflowTaskModel.workflow_version_id == workflow_version.id)
                .order_by(WorkflowTaskModel.task_key)
            )
        )
        for task in tasks:
            self._session.add(
                TaskExecutionModel(
                    id=uuid.uuid4(),
                    execution_id=execution.id,
                    workflow_task_id=task.id,
                    status="READY" if not task.dependencies else "BLOCKED",
                    attempt_count=0,
                    fencing_token=0,
                )
            )
        self._session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=execution.id,
                event_type="EXECUTION_CREATED",
                payload={"workflow_version_id": str(workflow_version.id), "version": version},
            )
        )
        await self._session.flush()
        return self._record(execution, version)

    async def get(self, workspace_id: uuid.UUID, execution_id: uuid.UUID) -> ExecutionRecord:
        row = (
            await self._session.execute(
                select(ExecutionModel, WorkflowVersionModel.version)
                .join(WorkflowVersionModel)
                .where(
                    ExecutionModel.id == execution_id,
                    ExecutionModel.workspace_id == workspace_id,
                )
            )
        ).first()
        if row is None:
            raise ExecutionNotFoundError()
        execution, version = row
        return self._record(execution, version)

    async def list_tasks(
        self, workspace_id: uuid.UUID, execution_id: uuid.UUID
    ) -> list[TaskExecutionRecord]:
        await self.get(workspace_id, execution_id)
        rows = await self._session.execute(
            select(TaskExecutionModel, WorkflowTaskModel)
            .join(WorkflowTaskModel)
            .where(TaskExecutionModel.execution_id == execution_id)
            .order_by(WorkflowTaskModel.task_key)
        )
        return [
            TaskExecutionRecord(
                id=task_execution.id,
                task_key=task.task_key,
                handler_name=task.handler_name,
                status=task_execution.status,
                attempt_count=task_execution.attempt_count,
                dependencies=tuple(task.dependencies),
            )
            for task_execution, task in rows
        ]

    async def list_events(
        self,
        workspace_id: uuid.UUID,
        execution_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ExecutionEventRecord]:
        await self.get(workspace_id, execution_id)
        events = await self._session.scalars(
            select(ExecutionEventModel)
            .where(ExecutionEventModel.execution_id == execution_id)
            .order_by(ExecutionEventModel.created_at, ExecutionEventModel.id)
            .limit(limit)
            .offset(offset)
        )
        return [
            ExecutionEventRecord(event.id, event.event_type, event.payload, event.created_at)
            for event in events
        ]

    async def _find_idempotent(self, workspace_id: uuid.UUID, key: str) -> ExecutionModel | None:
        return await self._session.scalar(
            select(ExecutionModel).where(
                ExecutionModel.workspace_id == workspace_id,
                ExecutionModel.idempotency_key == key,
            )
        )

    async def _version_number(self, version_id: uuid.UUID) -> int:
        version = await self._session.scalar(
            select(WorkflowVersionModel.version).where(WorkflowVersionModel.id == version_id)
        )
        if version is None:
            raise WorkflowVersionNotFoundError()
        return version

    @staticmethod
    def _record(execution: ExecutionModel, version: int) -> ExecutionRecord:
        return ExecutionRecord(
            id=execution.id,
            workspace_id=execution.workspace_id,
            workflow_id=execution.workflow_id,
            workflow_version_id=execution.workflow_version_id,
            version=version,
            status=execution.status,
            input=execution.input,
            idempotency_key=execution.idempotency_key,
            created_at=execution.created_at,
        )
