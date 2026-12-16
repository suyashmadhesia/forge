import uuid

import pytest
from sqlalchemy import select

from forge.application.cancellation_service import CancellationService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.infrastructure.database.models import (
    ExecutionModel,
    OutboxEventModel,
    TaskAttemptModel,
    WorkerModel,
    WorkspaceModel,
)
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.outbox import SqlAlchemyOutboxRepository
from forge.infrastructure.database.repositories.scheduler import SqlAlchemySchedulerRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database

pytestmark = pytest.mark.integration


async def setup_execution(database: Database) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="failure-matrix"))
        session.add(WorkerModel(id=worker_id, hostname="matrix", status="ACTIVE", capabilities={}))
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "matrix",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "root", "handler": "root", "max_attempts": 2}]}
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )
    return workspace_id, execution.id, worker_id


async def test_claim_rolls_back_when_execution_is_not_active(database: Database) -> None:
    workspace_id, execution_id, worker_id = await setup_execution(database)
    async with database.transaction() as session:
        await CancellationService(session).request(workspace_id, execution_id)

    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is None

    async with database.session() as session:
        attempts = list(await session.scalars(select(TaskAttemptModel)))
        assert attempts == []


async def test_outbox_failed_publication_remains_unpublished_and_retries(
    database: Database,
) -> None:
    _, _, worker_id = await setup_execution(database)
    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
    async with database.transaction() as session:
        await SqlAlchemySchedulerRepository(session).complete(
            claimed.id, worker_id, claimed.fencing_token, {"ok": True}, None
        )

    async def fail_publish(event: OutboxEventModel) -> None:
        raise ConnectionError("publisher unavailable")

    async with database.transaction() as session:
        with pytest.raises(ConnectionError):
            await SqlAlchemyOutboxRepository(session).publish_next(fail_publish)

    async with database.session() as session:
        event = await session.scalar(
            select(OutboxEventModel)
            .where(OutboxEventModel.published_at.is_(None))
            .order_by(OutboxEventModel.created_at)
            .limit(1)
        )
        assert event is not None
        event_id = event.id
        assert event.published_at is None

    selected_event_id = None

    async def succeed_publish(event: OutboxEventModel) -> None:
        nonlocal selected_event_id
        selected_event_id = event.id

    async with database.transaction() as session:
        assert await SqlAlchemyOutboxRepository(session).publish_next(succeed_publish)
    assert selected_event_id == event_id
    async with database.session() as session:
        event = await session.get(OutboxEventModel, event_id)
        assert event is not None
        assert event.published_at is not None
        assert event.publish_attempts == 2


async def test_active_cancellation_finishes_after_running_attempt_settles(
    database: Database,
) -> None:
    workspace_id, execution_id, worker_id = await setup_execution(database)
    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
    async with database.transaction() as session:
        await CancellationService(session).request(workspace_id, execution_id)
    async with database.session() as session:
        execution = await session.get(ExecutionModel, execution_id)
        assert execution is not None
        assert execution.status == "CANCELLING"

    async with database.transaction() as session:
        await SqlAlchemySchedulerRepository(session).complete(
            claimed.id, worker_id, claimed.fencing_token, {"finished": True}, None
        )
    async with database.session() as session:
        execution = await session.get(ExecutionModel, execution_id)
        assert execution is not None
        assert execution.status == "CANCELLED"
