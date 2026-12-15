"""Workspace-scoped SQLAlchemy workflow repository."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.application.workflow_schemas import WorkflowDefinitionSchema, canonical_definition
from forge.application.workflow_service import WorkflowNotFoundError, WorkflowRecord
from forge.infrastructure.database.models import (
    WorkflowModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)


class SqlAlchemyWorkflowRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_workflow(
        self,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None,
        definition: WorkflowDefinitionSchema,
        definition_hash: str,
    ) -> WorkflowRecord:
        workflow = WorkflowModel(
            id=uuid.uuid4(), workspace_id=workspace_id, name=name, description=description
        )
        self._session.add(workflow)
        await self._session.flush()
        return await self._insert_version(workflow, 1, definition, definition_hash)

    async def publish_version(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        definition: WorkflowDefinitionSchema,
        definition_hash: str,
    ) -> WorkflowRecord:
        statement = (
            select(WorkflowModel)
            .where(WorkflowModel.id == workflow_id, WorkflowModel.workspace_id == workspace_id)
            .with_for_update()
        )
        workflow = await self._session.scalar(statement)
        if workflow is None:
            raise WorkflowNotFoundError()
        version = await self._session.scalar(
            select(func.max(WorkflowVersionModel.version)).where(
                WorkflowVersionModel.workflow_id == workflow_id
            )
        )
        return await self._insert_version(workflow, (version or 0) + 1, definition, definition_hash)

    async def get_workflow(self, workspace_id: uuid.UUID, workflow_id: uuid.UUID) -> WorkflowRecord:
        statement = (
            select(WorkflowModel, WorkflowVersionModel)
            .join(WorkflowVersionModel)
            .where(WorkflowModel.id == workflow_id, WorkflowModel.workspace_id == workspace_id)
            .order_by(WorkflowVersionModel.version.desc())
            .limit(1)
        )
        row = (await self._session.execute(statement)).first()
        if row is None:
            raise WorkflowNotFoundError()
        workflow, version = row
        return self._record(workflow, version)

    async def _insert_version(
        self,
        workflow: WorkflowModel,
        version_number: int,
        definition: WorkflowDefinitionSchema,
        definition_hash: str,
    ) -> WorkflowRecord:
        version = WorkflowVersionModel(
            id=uuid.uuid4(),
            workflow_id=workflow.id,
            version=version_number,
            definition=canonical_definition(definition),
            definition_hash=definition_hash,
        )
        self._session.add(version)
        await self._session.flush()
        for task in definition.tasks:
            self._session.add(
                WorkflowTaskModel(
                    id=uuid.uuid4(),
                    workflow_version_id=version.id,
                    task_key=task.key,
                    handler_name=task.handler,
                    configuration=task.configuration,
                    dependencies=task.dependencies,
                    timeout_seconds=task.timeout_seconds,
                    max_attempts=task.max_attempts,
                )
            )
        await self._session.flush()
        return self._record(workflow, version)

    @staticmethod
    def _record(workflow: WorkflowModel, version: WorkflowVersionModel) -> WorkflowRecord:
        return WorkflowRecord(
            id=workflow.id,
            workspace_id=workflow.workspace_id,
            name=workflow.name,
            description=workflow.description,
            version=version.version,
            version_id=version.id,
            definition_hash=version.definition_hash,
        )
