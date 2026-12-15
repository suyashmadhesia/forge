"""FastAPI dependency wiring and explicit development workspace context."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Header, Request

from forge.application.cancellation_service import CancellationService
from forge.application.execution_service import ExecutionService
from forge.application.worker_service import WorkerService
from forge.application.workflow_service import WorkflowService
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.workers import SqlAlchemyWorkerRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database


def get_database(request: Request) -> Database:
    return cast("Database", request.app.state.registry_database)


async def get_workspace_id(
    x_workspace_id: Annotated[str, Header(alias="X-Workspace-ID")],
) -> uuid.UUID:
    return uuid.UUID(x_workspace_id)


async def get_workflow_service(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[WorkflowService]:
    async with database.transaction() as session:
        yield WorkflowService(SqlAlchemyWorkflowRepository(session))


async def get_execution_service(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[ExecutionService]:
    async with database.transaction() as session:
        yield ExecutionService(SqlAlchemyExecutionRepository(session))


async def get_worker_service(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[WorkerService]:
    async with database.transaction() as session:
        yield WorkerService(SqlAlchemyWorkerRepository(session))


async def get_cancellation_service(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[CancellationService]:
    async with database.transaction() as session:
        yield CancellationService(session)


WorkspaceId = Annotated[uuid.UUID, Depends(get_workspace_id)]
WorkflowServiceDependency = Annotated[WorkflowService, Depends(get_workflow_service)]
ExecutionServiceDependency = Annotated[ExecutionService, Depends(get_execution_service)]
WorkerServiceDependency = Annotated[WorkerService, Depends(get_worker_service)]
CancellationServiceDependency = Annotated[CancellationService, Depends(get_cancellation_service)]
