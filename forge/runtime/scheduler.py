"""Bounded single-node durable scheduler loop."""

import asyncio
import time
import uuid

from forge.application.scheduler_service import SchedulerService
from forge.infrastructure.database.repositories.scheduler import SqlAlchemySchedulerRepository
from forge.infrastructure.database.session import Database
from forge.infrastructure.telemetry.logging import bind_correlation
from forge.infrastructure.telemetry.metrics import TASK_DURATION, TASKS_COMPLETED
from forge.infrastructure.telemetry.tracing import get_tracer


class DurableSchedulerRunner:
    def __init__(
        self,
        database: Database,
        service: SchedulerService,
        worker_id: uuid.UUID,
        max_concurrency: int = 10,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self._database = database
        self._service = service
        self._worker_id = worker_id
        self._max_concurrency = max_concurrency

    async def run_once(self) -> bool:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(self._run_one()) for _ in range(self._max_concurrency)]
        return any(task.result() for task in tasks)

    async def _run_one(self) -> bool:
        async with self._database.transaction() as session:
            claimed = await SqlAlchemySchedulerRepository(session).claim_next(self._worker_id)
        if claimed is None:
            return False
        bind_correlation(str(claimed.execution_id))
        tracer = get_tracer()
        started = time.monotonic()
        with tracer.start_as_current_span("forge.task.execute") as span:
            span.set_attribute("forge.execution_id", str(claimed.execution_id))
            span.set_attribute("forge.task_key", claimed.task_key)
            span.set_attribute("forge.attempt_id", str(claimed.attempt_id))
            span.set_attribute("forge.worker_id", str(claimed.worker_id))
            async with asyncio.TaskGroup() as group:
                execution_task = group.create_task(self._execute_with_timeout(claimed))
                heartbeat_task = group.create_task(self._renew_while_running(claimed))
                output, error = await execution_task
                heartbeat_task.cancel()
            async with self._database.transaction() as session:
                await SqlAlchemySchedulerRepository(session).complete(
                    claimed.id, claimed.worker_id, claimed.fencing_token, output, error
                )
            outcome = "succeeded" if error is None else "failed"
            TASKS_COMPLETED.labels(outcome=outcome).inc()
            TASK_DURATION.observe(time.monotonic() - started)
        return True

    async def _execute_with_timeout(
        self, claimed: object
    ) -> tuple[object, dict[str, object] | None]:
        from forge.application.scheduler_service import ClaimedTask

        if not isinstance(claimed, ClaimedTask):
            raise TypeError("claimed task required")
        try:
            if claimed.timeout_seconds is None:
                return await self._service.execute(claimed)
            async with asyncio.timeout(claimed.timeout_seconds):
                return await self._service.execute(claimed)
        except TimeoutError:
            return None, {"type": "TimeoutError", "message": "Task execution deadline exceeded"}

    async def _renew_while_running(self, claimed: object) -> None:
        from forge.application.scheduler_service import ClaimedTask

        task = claimed
        if not isinstance(task, ClaimedTask):
            raise TypeError("claimed task required")
        while True:
            await asyncio.sleep(10)
            async with self._database.transaction() as session:
                renewed = await SqlAlchemySchedulerRepository(session).renew_lease(
                    task.id, task.worker_id, task.fencing_token
                )
            if not renewed:
                return
