"""Worker lifecycle HTTP adapter."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from apps.api.dependencies import WorkerServiceDependency
from forge.application.worker_service import WorkerRecord

router = APIRouter(prefix="/api/v1/workers", tags=["workers"])


class RegisterWorkerRequest(BaseModel):
    worker_id: uuid.UUID
    hostname: str = Field(min_length=1, max_length=255)
    capabilities: dict[str, Any] = Field(default_factory=dict)


class HeartbeatRequest(BaseModel):
    worker_id: uuid.UUID


class WorkerResponse(BaseModel):
    id: uuid.UUID
    hostname: str
    status: str
    capabilities: dict[str, Any]
    last_heartbeat_at: datetime

    @classmethod
    def from_record(cls, record: WorkerRecord) -> "WorkerResponse":
        return cls(**{field: getattr(record, field) for field in cls.model_fields})


@router.get("", response_model=list[WorkerResponse])
async def list_workers(
    service: WorkerServiceDependency,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[WorkerResponse]:
    return [WorkerResponse.from_record(record) for record in await service.list(limit, offset)]


@router.post("/register", response_model=WorkerResponse)
async def register_worker(
    request: RegisterWorkerRequest, service: WorkerServiceDependency
) -> WorkerResponse:
    record = await service.register(request.worker_id, request.hostname, request.capabilities)
    return WorkerResponse.from_record(record)


@router.post("/heartbeat", response_model=WorkerResponse)
async def heartbeat(request: HeartbeatRequest, service: WorkerServiceDependency) -> WorkerResponse:
    return WorkerResponse.from_record(await service.heartbeat(request.worker_id))


@router.post("/{worker_id}/drain", response_model=WorkerResponse)
async def drain(worker_id: uuid.UUID, service: WorkerServiceDependency) -> WorkerResponse:
    return WorkerResponse.from_record(await service.drain(worker_id))
