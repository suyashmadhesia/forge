"""Worker registration, heartbeat, polling, and graceful drain."""

import asyncio
import socket
import uuid

import structlog

from forge.application.scheduler_service import HandlerRegistry, SchedulerService
from forge.application.worker_service import WorkerService
from forge.infrastructure.database.repositories.workers import SqlAlchemyWorkerRepository
from forge.infrastructure.database.session import Database
from forge.runtime.process import wait_or_sleep
from forge.runtime.scheduler import DurableSchedulerRunner
from forge.settings import Settings

logger = structlog.get_logger(__name__)


class WorkerProcess:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        handlers: HandlerRegistry,
        worker_id: uuid.UUID | None = None,
    ) -> None:
        self._database = database
        self._settings = settings
        self._worker_id = worker_id or uuid.uuid4()
        self._runner = DurableSchedulerRunner(
            database,
            SchedulerService(handlers),
            self._worker_id,
            max_concurrency=settings.worker_max_concurrency,
            lease_seconds=settings.worker_lease_seconds,
            lease_renewal_interval_seconds=settings.worker_lease_renewal_interval_seconds,
        )

    @property
    def worker_id(self) -> uuid.UUID:
        return self._worker_id

    async def run(self, stop: asyncio.Event) -> None:
        async with self._database.transaction() as session:
            await WorkerService(SqlAlchemyWorkerRepository(session)).register(
                self._worker_id, socket.gethostname(), {}
            )
        logger.info("worker_started", worker_id=str(self._worker_id))
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(self._heartbeat(stop))
                group.create_task(self._poll(stop))
                await stop.wait()
        finally:
            async with self._database.transaction() as session:
                await WorkerService(SqlAlchemyWorkerRepository(session)).drain(self._worker_id)
            logger.info("worker_drained", worker_id=str(self._worker_id))

    async def _poll(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            claimed = await self._runner.run_once()
            if stop.is_set():
                return
            self._database.record_pool_metrics()
            if not claimed:
                await wait_or_sleep(stop, self._settings.worker_poll_interval_seconds)

    async def _heartbeat(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await wait_or_sleep(stop, self._settings.worker_heartbeat_interval_seconds)
            if stop.is_set():
                return
            async with self._database.transaction() as session:
                await WorkerService(SqlAlchemyWorkerRepository(session)).heartbeat(self._worker_id)
