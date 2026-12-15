import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from forge.application.recovery_service import RecoveryService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.infrastructure.database.models import (
    ExecutionModel,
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


async def setup_claimed_task(
    database: Database, max_attempts: int = 2
) -> tuple[uuid.UUID, uuid.UUID]:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="recovery"))
        session.add(
            WorkerModel(id=worker_id, hostname="recovery-worker", status="ACTIVE", capabilities={})
        )
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "recovery",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "root", "handler": "root", "max_attempts": max_attempts}]}
            ),
        )
        await SqlAlchemyExecutionRepository(session).start(workspace_id, workflow.id, 1, {}, None)
    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
        task = await session.get(TaskExecutionModel, claimed.id)
        assert task is not None
        task.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    return claimed.id, worker_id


async def test_expired_lease_is_interrupted_and_retried_with_new_fencing_token(
    database: Database,
) -> None:
    task_id, worker_id = await setup_claimed_task(database)

    recovered = await RecoveryService(database).recover_once()
    assert recovered == 1

    async with database.session() as session:
        task = await session.get(TaskExecutionModel, task_id)
        attempt = await session.scalar(
            select(TaskAttemptModel).where(TaskAttemptModel.task_execution_id == task_id)
        )
        assert task is not None
        assert task.status == "RETRY_WAIT"
        assert attempt is not None
        assert attempt.status == "INTERRUPTED"

    async with database.transaction() as session:
        task = await session.get(TaskExecutionModel, task_id)
        assert task is not None
        task.available_at = datetime.now(UTC) - timedelta(seconds=1)
        reclaimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
    assert reclaimed is not None
    assert reclaimed.fencing_token == 2
    assert reclaimed.attempt_id != attempt.id


async def test_recovery_exhausts_attempts_and_fails_execution(database: Database) -> None:
    task_id, _ = await setup_claimed_task(database, max_attempts=1)

    assert await RecoveryService(database).recover_once() == 1

    async with database.session() as session:
        task = await session.get(TaskExecutionModel, task_id)
        execution = await session.scalar(
            select(ExecutionModel).join(TaskExecutionModel).where(TaskExecutionModel.id == task_id)
        )
        assert task is not None
        assert task.status == "FAILED"
        assert execution is not None
        assert execution.status == "FAILED"
