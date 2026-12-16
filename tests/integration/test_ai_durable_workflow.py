import uuid

import pytest
from sqlalchemy import select

from forge.ai.durable import response_output
from forge.ai.models import ModelResponse, TokenUsage
from forge.ai.service import AIService, FakeModelProvider
from forge.application.recovery_service import RecoveryService
from forge.application.scheduler_service import HandlerRegistry, SchedulerService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.core.task.context import TaskContext
from forge.infrastructure.database.models import (
    ExecutionEventModel,
    ExecutionModel,
    TaskExecutionModel,
    WorkerModel,
    WorkspaceModel,
)
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.scheduler import SqlAlchemySchedulerRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database
from forge.runtime.scheduler import DurableSchedulerRunner

pytestmark = pytest.mark.integration


async def test_ai_workflow_recovers_interrupted_attempt_and_aggregates_usage(
    database: Database,
) -> None:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    handlers = HandlerRegistry()
    provider = FakeModelProvider(
        ModelResponse(
            content="Durable summary",
            structured_output=None,
            usage=TokenUsage(10, 5, 15, 0.001),
            provider="openai",
            model="fake",
        )
    )
    service = AIService(provider)

    async def summarize(context: TaskContext) -> dict[str, object]:
        from forge.ai.models import ModelRequest

        return response_output(await service.generate(ModelRequest(prompt="Summarize")))

    handlers.register("summarize", summarize)
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="ai-durable"))
        session.add(
            WorkerModel(id=worker_id, hostname="ai-worker", status="ACTIVE", capabilities={})
        )
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "ai-durable",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "summarize", "handler": "summarize", "max_attempts": 2}]}
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )

    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
        task = await session.get(TaskExecutionModel, claimed.id)
        assert task is not None
        from sqlalchemy import func

        task.lease_expires_at = func.now() - func.make_interval(0, 0, 0, 0, 0, 0, 1)

    assert await RecoveryService(database).recover_once() == 1
    async with database.transaction() as session:
        task = await session.get(TaskExecutionModel, claimed.id)
        assert task is not None
        task.available_at = func.now()

    runner = DurableSchedulerRunner(database, SchedulerService(handlers), worker_id)
    assert await runner.run_once()

    async with database.session() as session:
        execution_row = await session.get(ExecutionModel, execution.id)
        task = await session.get(TaskExecutionModel, claimed.id)
        events = list(
            await session.scalars(
                select(ExecutionEventModel).where(
                    ExecutionEventModel.execution_id == execution.id,
                    ExecutionEventModel.event_type.in_(
                        ("AI_USAGE_RECORDED", "AI_USAGE_AGGREGATED")
                    ),
                )
            )
        )
        assert execution_row is not None
        assert execution_row.status == "COMPLETED"
        assert task is not None
        assert task.attempt_count == 2
        assert task.fencing_token == 2
        assert {event.event_type for event in events} == {
            "AI_USAGE_RECORDED",
            "AI_USAGE_AGGREGATED",
        }
        aggregate = next(event for event in events if event.event_type == "AI_USAGE_AGGREGATED")
        assert aggregate.payload["usage"]["total_tokens"] == 15
        assert aggregate.payload["usage"]["cost_complete"] is True
