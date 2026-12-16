import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from forge.application.cancellation_service import CancellationService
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
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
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
    return claimed.id, worker_id, workspace_id


async def test_expired_lease_is_interrupted_and_retried_with_new_fencing_token(
    database: Database,
) -> None:
    task_id, worker_id, _ = await setup_claimed_task(database)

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
    task_id, _, _ = await setup_claimed_task(database, max_attempts=1)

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


async def test_recovery_waits_for_independent_retry_before_failing_execution(
    database: Database,
) -> None:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="recovery-branches"))
        session.add(
            WorkerModel(id=worker_id, hostname="recovery-worker", status="ACTIVE", capabilities={})
        )
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "recovery-branches",
            None,
            WorkflowDefinitionSchema.model_validate(
                {
                    "tasks": [
                        {"key": "exhausted", "handler": "root", "max_attempts": 1},
                        {"key": "retrying", "handler": "root", "max_attempts": 2},
                    ]
                }
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )
    async with database.transaction() as session:
        repository = SqlAlchemySchedulerRepository(session)
        first = await repository.claim_next(worker_id)
        second = await repository.claim_next(worker_id)
        assert first is not None
        assert second is not None
        tasks = list(
            await session.scalars(
                select(TaskExecutionModel).where(TaskExecutionModel.id.in_((first.id, second.id)))
            )
        )
        for task in tasks:
            task.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)

    assert await RecoveryService(database).recover_once() == 2

    async with database.session() as session:
        execution_row = await session.get(ExecutionModel, execution.id)
        statuses = set(
            await session.scalars(
                select(TaskExecutionModel.status).where(
                    TaskExecutionModel.execution_id == execution.id
                )
            )
        )
        assert execution_row is not None
        assert execution_row.status == "RUNNING"
        assert execution_row.completed_at is None
        assert statuses == {"FAILED", "RETRY_WAIT"}


async def test_expired_lease_completes_active_cancellation(database: Database) -> None:
    task_id, _, workspace_id = await setup_claimed_task(database)
    async with database.session() as session:
        task = await session.get(TaskExecutionModel, task_id)
        assert task is not None
        execution_id = task.execution_id
    async with database.transaction() as session:
        await CancellationService(session).request(workspace_id, execution_id)

    assert await RecoveryService(database).recover_once() == 1

    async with database.session() as session:
        task = await session.get(TaskExecutionModel, task_id)
        execution = await session.get(ExecutionModel, execution_id)
        attempt = await session.scalar(
            select(TaskAttemptModel).where(TaskAttemptModel.task_execution_id == task_id)
        )
        assert task is not None
        assert task.status == "CANCELLED"
        assert task.lease_owner is None
        assert execution is not None
        assert execution.status == "CANCELLED"
        assert attempt is not None
        assert attempt.status == "INTERRUPTED"
