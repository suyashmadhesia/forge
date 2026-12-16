"""Bounded scheduler recovery process."""

import asyncio

import structlog

from forge.application.recovery_service import RecoveryService
from forge.infrastructure.database.session import Database
from forge.infrastructure.telemetry.metrics import RECOVERED_TASKS
from forge.infrastructure.telemetry.runtime import record_operational_metrics
from forge.runtime.process import wait_or_sleep
from forge.settings import Settings

logger = structlog.get_logger(__name__)


class SchedulerProcess:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._database = database
        self._settings = settings
        self._recovery = RecoveryService(database)

    async def run(self, stop: asyncio.Event) -> None:
        logger.info("scheduler_started")
        while not stop.is_set():
            recovered = await self._recovery.recover_once(
                self._settings.scheduler_recovery_batch_size
            )
            if recovered:
                RECOVERED_TASKS.labels(outcome="recovered").inc(recovered)
                logger.info("expired_leases_recovered", count=recovered)
            async with self._database.session() as session:
                await record_operational_metrics(session)
            self._database.record_pool_metrics()
            await wait_or_sleep(stop, self._settings.scheduler_poll_interval_seconds)
        logger.info("scheduler_stopped")
