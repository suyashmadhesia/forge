import uuid
from typing import cast

import pytest

from forge.application.scheduler_service import HandlerRegistry, SchedulerService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.core.task.context import TaskContext
from forge.infrastructure.database.models import WorkerModel, WorkspaceModel
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database
from forge.runtime.scheduler import DurableSchedulerRunner

pytestmark = pytest.mark.integration


async def create_execution(
    database: Database,
    handlers: HandlerRegistry,
    fail_right: bool = False,
) -> uuid.UUID:
    workspace_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="scheduler"))
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "scheduled",
            None,
            WorkflowDefinitionSchema.model_validate(
                {
                    "tasks": [
                        {"key": "root", "handler": "root"},
                        {"key": "left", "handler": "left", "dependencies": ["root"]},
                        {"key": "right", "handler": "right", "dependencies": ["root"]},
                        {"key": "join", "handler": "join", "dependencies": ["left", "right"]},
                    ]
                }
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {"value": 3}, None
        )
    return execution.id


async def run_until_idle(database: Database, service: SchedulerService, limit: int = 20) -> None:
    worker_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(
            WorkerModel(id=worker_id, hostname="test-worker", status="ACTIVE", capabilities={})
        )
    runner = DurableSchedulerRunner(database, service, worker_id, max_concurrency=2)
    for _ in range(limit):
        if not await runner.run_once():
            return
    raise AssertionError("scheduler did not become idle")


async def test_durable_scheduler_runs_join_and_completes_execution(database: Database) -> None:
    handlers = HandlerRegistry()

    async def root(context: TaskContext) -> int:
        return 3

    async def left(context: TaskContext) -> int:
        return cast("int", context.dependency_outputs["root"]) + 1

    async def right(context: TaskContext) -> int:
        return cast("int", context.dependency_outputs["root"]) + 2

    async def join(context: TaskContext) -> int:
        return cast("int", context.dependency_outputs["left"]) + cast(
            "int", context.dependency_outputs["right"]
        )

    for name, handler in (("root", root), ("left", left), ("right", right), ("join", join)):
        handlers.register(name, handler)
    execution_id = await create_execution(database, handlers)

    await run_until_idle(database, SchedulerService(handlers))

    async with database.session() as session:
        from sqlalchemy import select

        from forge.infrastructure.database.models import ExecutionModel

        execution = await session.scalar(
            select(ExecutionModel).where(ExecutionModel.id == execution_id)
        )
        assert execution is not None
        assert execution.status == "COMPLETED"
        assert execution.output == {"join": 9}


async def test_failure_blocks_join_but_independent_branch_succeeds(database: Database) -> None:
    handlers = HandlerRegistry()

    async def root(context: TaskContext) -> int:
        return 3

    async def left(context: TaskContext) -> int:
        return 4

    async def right(context: TaskContext) -> int:
        raise TimeoutError("right branch failed")

    async def join(context: TaskContext) -> int:
        raise AssertionError("join must not run after right fails")

    for name, handler in (("root", root), ("left", left), ("right", right), ("join", join)):
        handlers.register(name, handler)
    execution_id = await create_execution(database, handlers, fail_right=True)

    await run_until_idle(database, SchedulerService(handlers))

    async with database.session() as session:
        from sqlalchemy import select

        from forge.infrastructure.database.models import (
            ExecutionModel,
            TaskExecutionModel,
            WorkflowTaskModel,
        )

        execution = await session.scalar(
            select(ExecutionModel).where(ExecutionModel.id == execution_id)
        )
        rows = await session.execute(
            select(WorkflowTaskModel.task_key, TaskExecutionModel.status)
            .join(TaskExecutionModel)
            .where(TaskExecutionModel.execution_id == execution_id)
        )
        statuses = {key: status for key, status in rows}

    assert execution is not None
    assert execution.status == "TIMED_OUT"
    assert statuses == {
        "root": "SUCCEEDED",
        "left": "SUCCEEDED",
        "right": "TIMED_OUT",
        "join": "BLOCKED",
    }
