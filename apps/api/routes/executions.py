"""Durable execution HTTP adapter."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, Field

from apps.api.dependencies import ExecutionServiceDependency, WorkspaceId
from forge.application.execution_service import (
    ExecutionEventRecord,
    ExecutionRecord,
    TaskExecutionRecord,
)

router = APIRouter(prefix="/api/v1/executions", tags=["executions"])


class StartExecutionRequest(BaseModel):
    workflow_id: uuid.UUID
    version: int = Field(ge=1)
    input: dict[str, Any]


class ExecutionResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    version: int
    status: str
    input: dict[str, Any]
    idempotency_key: str | None
    created_at: datetime

    @classmethod
    def from_record(cls, record: ExecutionRecord) -> "ExecutionResponse":
        return cls(**{field: getattr(record, field) for field in cls.model_fields})


class TaskExecutionResponse(BaseModel):
    id: uuid.UUID
    task_key: str
    handler_name: str
    status: str
    attempt_count: int
    dependencies: tuple[str, ...]

    @classmethod
    def from_record(cls, record: TaskExecutionRecord) -> "TaskExecutionResponse":
        return cls(**{field: getattr(record, field) for field in cls.model_fields})


class ExecutionEventResponse(BaseModel):
    id: uuid.UUID
    event_type: str
    payload: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_record(cls, record: ExecutionEventRecord) -> "ExecutionEventResponse":
        return cls(**{field: getattr(record, field) for field in cls.model_fields})


@router.post("", response_model=ExecutionResponse, status_code=status.HTTP_201_CREATED)
async def start_execution(
    request: StartExecutionRequest,
    workspace_id: WorkspaceId,
    service: ExecutionServiceDependency,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=255)] = None,
) -> ExecutionResponse:
    record = await service.start_execution(
        workspace_id, request.workflow_id, request.version, request.input, idempotency_key
    )
    return ExecutionResponse.from_record(record)


@router.get("/{execution_id}", response_model=ExecutionResponse)
async def get_execution(
    execution_id: uuid.UUID,
    workspace_id: WorkspaceId,
    service: ExecutionServiceDependency,
) -> ExecutionResponse:
    return ExecutionResponse.from_record(await service.get_execution(workspace_id, execution_id))


@router.get("/{execution_id}/tasks", response_model=list[TaskExecutionResponse])
async def list_tasks(
    execution_id: uuid.UUID,
    workspace_id: WorkspaceId,
    service: ExecutionServiceDependency,
) -> list[TaskExecutionResponse]:
    records = await service.list_tasks(workspace_id, execution_id)
    return [TaskExecutionResponse.from_record(record) for record in records]


@router.get("/{execution_id}/events", response_model=list[ExecutionEventResponse])
async def list_events(
    execution_id: uuid.UUID,
    workspace_id: WorkspaceId,
    service: ExecutionServiceDependency,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ExecutionEventResponse]:
    records = await service.list_events(workspace_id, execution_id, limit, offset)
    return [ExecutionEventResponse.from_record(record) for record in records]
