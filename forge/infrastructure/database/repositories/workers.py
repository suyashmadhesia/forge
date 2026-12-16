"""SQLAlchemy worker lifecycle repository."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.application.worker_service import WorkerDrainingError, WorkerNotFoundError, WorkerRecord
from forge.infrastructure.database.models import WorkerModel


class SqlAlchemyWorkerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register(
        self, worker_id: uuid.UUID, hostname: str, capabilities: dict[str, Any]
    ) -> WorkerRecord:
        worker = await self._session.get(WorkerModel, worker_id)
        if worker is None:
            worker = WorkerModel(
                id=worker_id,
                hostname=hostname,
                status="ACTIVE",
                capabilities=capabilities,
            )
            self._session.add(worker)
        else:
            worker.hostname = hostname
            worker.capabilities = capabilities
            worker.status = "ACTIVE"
            worker.last_heartbeat_at = func.now()
        await self._session.flush()
        return self._record(worker)

    async def heartbeat(self, worker_id: uuid.UUID) -> WorkerRecord:
        worker = await self._session.get(WorkerModel, worker_id)
        if worker is None:
            raise WorkerNotFoundError()
        if worker.status == "DRAINING":
            raise WorkerDrainingError()
        worker.last_heartbeat_at = func.now()
        await self._session.flush()
        await self._session.refresh(worker)
        return self._record(worker)

    async def drain(self, worker_id: uuid.UUID) -> WorkerRecord:
        worker = await self._session.get(WorkerModel, worker_id)
        if worker is None:
            raise WorkerNotFoundError()
        worker.status = "DRAINING"
        await self._session.flush()
        return self._record(worker)

    async def list(self, limit: int = 100, offset: int = 0) -> list[WorkerRecord]:
        workers = await self._session.scalars(
            select(WorkerModel)
            .order_by(WorkerModel.last_heartbeat_at.desc(), WorkerModel.id)
            .limit(limit)
            .offset(offset)
        )
        return [self._record(worker) for worker in workers]

    @staticmethod
    def _record(worker: WorkerModel) -> WorkerRecord:
        return WorkerRecord(
            id=worker.id,
            hostname=worker.hostname,
            status=worker.status,
            capabilities=worker.capabilities,
            last_heartbeat_at=worker.last_heartbeat_at,
        )
