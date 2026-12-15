import asyncio
import uuid

import pytest
from sqlalchemy import select

from forge.application.scheduler_service import HandlerRegistry, SchedulerService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.core.task.context import TaskContext
from forge.infrastructure.database.models import (
    ExecutionModel,
    OutboxEventModel,
    TaskExecutionModel,
    WorkerModel,
    WorkspaceModel,
)
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.outbox import (
    IdempotentConsumer,
    SqlAlchemyOutboxRepository,
)
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database
from forge.runtime.scheduler import DurableSchedulerRunner

pytestmark = pytest.mark.integration


async def test_task_timeout_marks_execution_timed_out_and_publishes_outbox(
    database: Database,
) -> None:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    handlers = HandlerRegistry()

    async def slow(context: TaskContext) -> None:
        await asyncio.sleep(1)

    handlers.register("slow", slow)
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="timeout"))
        session.add(
            WorkerModel(id=worker_id, hostname="timeout-worker", status="ACTIVE", capabilities={})
        )
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "timeout",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "slow", "handler": "slow", "timeout_seconds": 1}]}
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )

    runner = DurableSchedulerRunner(
        database, SchedulerService(handlers), worker_id, max_concurrency=1
    )
    # Use a short lease-independent timeout through the persisted one-second policy.
    assert await runner.run_once()

    async with database.session() as session:
        execution_row = await session.get(ExecutionModel, execution.id)
        task = await session.scalar(
            select(TaskExecutionModel).where(TaskExecutionModel.execution_id == execution.id)
        )
        outbox = list(await session.scalars(select(OutboxEventModel)))
        assert execution_row is not None
        assert execution_row.status == "TIMED_OUT"
        assert task is not None
        assert task.status == "TIMED_OUT"
        assert any(event.event_type == "TASK_TIMED_OUT" for event in outbox)

    consumer = IdempotentConsumer()
    event_id = outbox[0].id
    assert consumer.accept(event_id)
    assert not consumer.accept(event_id)

    published = False

    async def publisher(event: OutboxEventModel) -> None:
        nonlocal published
        published = True

    async with database.transaction() as session:
        assert await SqlAlchemyOutboxRepository(session).publish_next(publisher)
    assert published
