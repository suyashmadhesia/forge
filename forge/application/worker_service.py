"""Worker registration, heartbeat, and drain use cases."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from forge.core.errors import ErrorCode, ForgeError


@dataclass(frozen=True, slots=True)
class WorkerRecord:
    id: uuid.UUID
    hostname: str
    status: str
    capabilities: dict[str, Any]
    last_heartbeat_at: datetime


class WorkerRepository(Protocol):
    async def register(
        self, worker_id: uuid.UUID, hostname: str, capabilities: dict[str, Any]
    ) -> WorkerRecord: ...

    async def heartbeat(self, worker_id: uuid.UUID) -> WorkerRecord: ...

    async def drain(self, worker_id: uuid.UUID) -> WorkerRecord: ...

    async def list(self, limit: int = 100, offset: int = 0) -> list[WorkerRecord]: ...


class WorkerService:
    def __init__(self, repository: WorkerRepository) -> None:
        self._repository = repository

    async def register(
        self, worker_id: uuid.UUID, hostname: str, capabilities: dict[str, Any]
    ) -> WorkerRecord:
        return await self._repository.register(worker_id, hostname, capabilities)

    async def heartbeat(self, worker_id: uuid.UUID) -> WorkerRecord:
        return await self._repository.heartbeat(worker_id)

    async def drain(self, worker_id: uuid.UUID) -> WorkerRecord:
        return await self._repository.drain(worker_id)

    async def list(self, limit: int = 100, offset: int = 0) -> list[WorkerRecord]:
        return await self._repository.list(limit, offset)


class WorkerNotFoundError(ForgeError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.WORKER_NOT_FOUND, "Worker was not found")


class WorkerDrainingError(ForgeError):
    def __init__(self) -> None:
        super().__init__(
            ErrorCode.WORKER_DRAINING, "Worker is draining and cannot accept new tasks"
        )
