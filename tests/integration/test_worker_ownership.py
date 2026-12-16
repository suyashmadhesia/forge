import asyncio
import uuid

import pytest
from sqlalchemy import select

from forge.application.scheduler_service import ClaimedTask
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.core.errors import ErrorCode, ForgeError
from forge.infrastructure.database.models import (
    TaskAttemptModel,
    TaskExecutionModel,
    WorkerModel,
    WorkspaceModel,
)
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.scheduler import SqlAlchemySchedulerRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database

pytestmark = pytest.mark.integration


async def setup_execution(database: Database) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    workspace_id = uuid.uuid4()
    worker_a = uuid.uuid4()
    worker_b = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="ownership"))
        session.add(WorkerModel(id=worker_a, hostname="a", status="ACTIVE", capabilities={}))
        session.add(WorkerModel(id=worker_b, hostname="b", status="ACTIVE", capabilities={}))
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "ownership",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "root", "handler": "root"}]}
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )
    return execution.id, worker_a, worker_b


async def claim(database: Database, worker_id: uuid.UUID) -> ClaimedTask | None:
    async with database.transaction() as session:
        return await SqlAlchemySchedulerRepository(session).claim_next(worker_id)


async def test_concurrent_workers_have_one_current_owner_and_attempt(database: Database) -> None:
    execution_id, worker_a, worker_b = await setup_execution(database)

    claims = await asyncio.gather(claim(database, worker_a), claim(database, worker_b))
    successful = [claimed for claimed in claims if claimed is not None]

    assert len(successful) == 1
    assert successful[0].fencing_token == 1
    async with database.session() as session:
        attempts = list(
            await session.scalars(
                select(TaskAttemptModel)
                .join(TaskExecutionModel)
                .where(TaskExecutionModel.execution_id == execution_id)
            )
        )
    assert len(attempts) == 1
    assert attempts[0].attempt_number == 1


async def test_stale_worker_cannot_commit_or_renew_after_reclaim(database: Database) -> None:
    _execution_id, worker_a, worker_b = await setup_execution(database)
    first = await claim(database, worker_a)
    assert first is not None

    async with database.transaction() as session:
        task = await session.scalar(
            select(TaskExecutionModel).where(TaskExecutionModel.id == first.id)
        )
        assert task is not None
        task.status = "READY"
        task.lease_owner = None
        task.lease_expires_at = None
        first_attempt = await session.get(TaskAttemptModel, first.attempt_id)
        assert first_attempt is not None
        first_attempt.status = "INTERRUPTED"

    second = await claim(database, worker_b)
    assert second is not None
    assert second.fencing_token == first.fencing_token + 1

    async with database.transaction() as session:
        repository = SqlAlchemySchedulerRepository(session)
        assert not await repository.renew_lease(first.id, worker_a, first.fencing_token)
        with pytest.raises(ForgeError) as error:
            await repository.complete(first.id, worker_a, first.fencing_token, "stale", None)
    assert error.value.code == ErrorCode.STALE_WORKER
