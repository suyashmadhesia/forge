"""FastAPI dependency wiring and explicit development workspace context."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Header, Request

from forge.application.workflow_service import WorkflowService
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


WorkspaceId = Annotated[uuid.UUID, Depends(get_workspace_id)]
WorkflowServiceDependency = Annotated[WorkflowService, Depends(get_workflow_service)]
