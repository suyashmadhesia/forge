import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from forge.application.cancellation_service import CancellationService
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.infrastructure.database.models import (
    ExecutionModel,
    TaskExecutionModel,
    WorkerModel,
    WorkspaceModel,
)
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.scheduler import SqlAlchemySchedulerRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database
from forge.recovery.checkpoint_manager import CheckpointManager

pytestmark = pytest.mark.integration


async def setup_execution(database: Database) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    workspace_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="cancellation"))
        session.add(WorkerModel(id=worker_id, hostname="worker", status="ACTIVE", capabilities={}))
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "cancellation",
            None,
            WorkflowDefinitionSchema.model_validate(
                {
                    "tasks": [
                        {"key": "root", "handler": "root"},
                        {"key": "child", "handler": "child", "dependencies": ["root"]},
                    ]
                }
            ),
        )
        execution = await SqlAlchemyExecutionRepository(session).start(
            workspace_id, workflow.id, 1, {}, None
        )
    return workspace_id, execution.id, worker_id


async def test_cancellation_cancels_nonrunning_tasks_without_erasing_history(
    database: Database,
) -> None:
    workspace_id, execution_id, _ = await setup_execution(database)

    async with database.transaction() as session:
        await CancellationService(session).request(workspace_id, execution_id)

    async with database.session() as session:
        execution = await session.get(ExecutionModel, execution_id)
        statuses = list(
            await session.scalars(
                select(TaskExecutionModel.status).where(
                    TaskExecutionModel.execution_id == execution_id
                )
            )
        )
    assert execution is not None
    assert execution.status == "CANCELLED"
    assert set(statuses) == {"CANCELLED"}


async def test_checkpoint_requires_current_worker_and_token(database: Database) -> None:
    _, _, worker_id = await setup_execution(database)
    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
        await CheckpointManager(session).save(
            claimed.id,
            claimed.attempt_id,
            worker_id,
            claimed.fencing_token,
            1,
            {"offset": 100},
        )
        with pytest.raises(PermissionError):
            await CheckpointManager(session).save(
                claimed.id,
                claimed.attempt_id,
                worker_id,
                claimed.fencing_token + 1,
                2,
                {"offset": 200},
            )


async def test_checkpoint_requires_current_attempt_and_valid_lease(database: Database) -> None:
    _, _, worker_id = await setup_execution(database)
    async with database.transaction() as session:
        claimed = await SqlAlchemySchedulerRepository(session).claim_next(worker_id)
        assert claimed is not None
        with pytest.raises(PermissionError):
            await CheckpointManager(session).save(
                claimed.id,
                uuid.uuid4(),
                worker_id,
                claimed.fencing_token,
                1,
                {"offset": 100},
            )

    async with database.transaction() as session:
        task = await session.get(TaskExecutionModel, claimed.id)
        assert task is not None
        task.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with pytest.raises(PermissionError):
            await CheckpointManager(session).save(
                claimed.id,
                claimed.attempt_id,
                worker_id,
                claimed.fencing_token,
                1,
                {"offset": 100},
            )
