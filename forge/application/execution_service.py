"""Durable execution creation and inspection use cases."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from forge.core.errors import ErrorCode, ForgeError


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    id: uuid.UUID
    workspace_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    version: int
    status: str
    input: dict[str, Any]
    idempotency_key: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TaskExecutionRecord:
    id: uuid.UUID
    task_key: str
    handler_name: str
    status: str
    attempt_count: int
    dependencies: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExecutionEventRecord:
    id: uuid.UUID
    event_type: str
    payload: dict[str, Any]
    created_at: datetime


class ExecutionRepository(Protocol):
    async def start(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        version: int,
        input: dict[str, Any],
        idempotency_key: str | None,
    ) -> ExecutionRecord: ...

    async def get(self, workspace_id: uuid.UUID, execution_id: uuid.UUID) -> ExecutionRecord: ...

    async def list_tasks(
        self, workspace_id: uuid.UUID, execution_id: uuid.UUID
    ) -> list[TaskExecutionRecord]: ...

    async def list_events(
        self,
        workspace_id: uuid.UUID,
        execution_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ExecutionEventRecord]: ...


class ExecutionService:
    def __init__(self, repository: ExecutionRepository) -> None:
        self._repository = repository

    async def start_execution(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        version: int,
        input: dict[str, Any],
        idempotency_key: str | None,
    ) -> ExecutionRecord:
        return await self._repository.start(
            workspace_id, workflow_id, version, input, idempotency_key
        )

    async def get_execution(
        self, workspace_id: uuid.UUID, execution_id: uuid.UUID
    ) -> ExecutionRecord:
        return await self._repository.get(workspace_id, execution_id)

    async def list_tasks(
        self, workspace_id: uuid.UUID, execution_id: uuid.UUID
    ) -> list[TaskExecutionRecord]:
        return await self._repository.list_tasks(workspace_id, execution_id)

    async def list_events(
        self,
        workspace_id: uuid.UUID,
        execution_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ExecutionEventRecord]:
        return await self._repository.list_events(workspace_id, execution_id, limit, offset)


class ExecutionNotFoundError(ForgeError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.EXECUTION_NOT_FOUND, "Execution was not found in this workspace")


class WorkflowVersionNotFoundError(ForgeError):
    def __init__(self) -> None:
        super().__init__(
            ErrorCode.WORKFLOW_NOT_FOUND, "Workflow version was not found in this workspace"
        )


class IdempotencyConflictError(ForgeError):
    def __init__(self) -> None:
        super().__init__(
            ErrorCode.IDEMPOTENCY_CONFLICT,
            "Idempotency key was already used with different content",
        )
