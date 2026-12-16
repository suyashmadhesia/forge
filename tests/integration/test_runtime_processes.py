import asyncio
import uuid

import pytest

from forge.application.scheduler_service import HandlerRegistry
from forge.core.task.context import TaskContext
from forge.infrastructure.database.models import ExecutionModel, WorkerModel
from forge.infrastructure.database.session import Database
from forge.runtime.worker import WorkerProcess
from forge.settings import Settings
from tests.integration.test_durable_scheduler import create_execution

pytestmark = pytest.mark.integration


async def test_worker_process_executes_and_drains(database: Database) -> None:
    handlers = HandlerRegistry()

    async def root(context: TaskContext) -> int:
        return 3

    async def left(context: TaskContext) -> int:
        return 4

    async def right(context: TaskContext) -> int:
        return 5

    async def join(context: TaskContext) -> int:
        return 9

    for name, handler in (("root", root), ("left", left), ("right", right), ("join", join)):
        handlers.register(name, handler)
    execution_id = await create_execution(database, handlers)
    settings = Settings(
        worker_poll_interval_seconds=0.01,
        worker_heartbeat_interval_seconds=0.01,
    )
    worker_id = uuid.uuid4()
    process = WorkerProcess(database, settings, handlers, worker_id)
    stop = asyncio.Event()

    async with asyncio.TaskGroup() as group:
        group.create_task(process.run(stop))
        async with asyncio.timeout(5):
            while True:
                async with database.session() as session:
                    execution = await session.get(ExecutionModel, execution_id)
                    assert execution is not None
                    if execution.status == "COMPLETED":
                        break
                await asyncio.sleep(0.01)
        stop.set()

    async with database.session() as session:
        worker = await session.get(WorkerModel, worker_id)
        execution = await session.get(ExecutionModel, execution_id)
        assert worker is not None
        assert worker.status == "DRAINING"
        assert execution is not None
        assert execution.output == {"join": 9}
